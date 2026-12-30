"""Corrida del ETL desde línea de comandos (Railway Cron 06:00 Ecuador).

    python -m api.etl.cli [--plataforma ga4] [--hasta 2026-09-04] [--live]

--live (PT-12): captura hasta hoy, marca hoy y ayer como provisionales, sin radar ni
publicaciones. Pensado para un cron intradía (p. ej. cada 3 horas) sobre Meta.

Cada paso después de la captura va aislado: si uno falla, los demás corren igual y el equipo recibe
un correo con los que fallaron. Sale con código 1 (Railway en rojo) si falló un paso o si no se pudo
capturar ninguna cuenta. Una cuenta suelta que falla no es una caída: ya sale en Alertas.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date

import asyncpg

from api.alertas.correo import enviar_resumen
from api.alertas.repositorio import RepositorioAlertas
from api.alertas.servicio import AlertaNueva, ResumenAlertas, correr_alertas
from api.avisos_fallo import AvisadorFallos
from api.comentarios.servicio import correr_avisos, correr_comentarios
from api.config import Configuracion, obtener_config
from api.db import crear_pool
from api.etl.conector_base import hoy_en
from api.etl.mantenimiento import mantenimiento
from api.etl.radar import ResumenRadar, correr_radar
from api.etl.repositorio import RepositorioETL
from api.etl.runner import ResumenCorrida, correr_todos
from api.gastos.servicio import sincronizar_apify
from api.genoma.servicio import correr_genoma
from api.metas.avisos import correr_metas
from api.observabilidad import iniciar_sentry
from api.prediccion.evaluacion import evaluar_proyecciones
from api.puente.disparadores import ResumenPuente, correr_puente
from api.puente.repositorio import RepositorioPuente
from api.reportes.envio import enviar_mensuales
from api.riesgo.correo import enviar_riesgo
from api.riesgo.repositorio import RepositorioRiesgo
from api.riesgo.servicio import correr_riesgo, lunes_de

log = logging.getLogger(__name__)


@dataclass
class Corrida:
    captura: ResumenCorrida
    radar: ResumenRadar | None = None
    alertas: ResumenAlertas | None = None
    puente: ResumenPuente | None = None
    fallidos: dict[str, Exception] = field(default_factory=dict)  # paso → error

    async def paso[T](self, nombre: str, tarea: Callable[[], Awaitable[T]]) -> T | None:
        """Corre un paso aislado: su error se anota y la corrida sigue."""
        try:
            return await tarea()
        except Exception as e:
            log.exception("el paso «%s» falló", nombre)
            self.fallidos[nombre] = e
            return None

    @property
    def sin_captura(self) -> bool:
        return bool(self.captura.errores) and not self.captura.resultados


async def ejecutar(
    plataforma: str | None,
    hasta: date | None,
    radar: bool = True,
    forzar_radar: bool = False,
    live: bool = False,
    alertas: bool = True,
    forzar_riesgo: bool = False,
) -> Corrida:
    config = obtener_config()
    pool = await crear_pool(config.database_url)
    try:
        repo = RepositorioETL(pool)
        # Si esto lanza, falló la base entera y no una cuenta: lo avisa avisar_caida.
        corrida = Corrida(await correr_todos(repo, config, plataforma, hasta, live=live))
        if plataforma is not None or live:
            return corrida
        hoy = hoy_en(config.zona_horaria)
        if radar:
            corrida.radar = await corrida.paso(
                "radar",
                lambda: correr_radar(
                    repo, config, forzar=forzar_radar, dias_minimos=config.radar_dias_minimos
                ),
            )
        if alertas:
            await _alertas(corrida, pool, config, hoy, forzar_riesgo)
            await _cierre(corrida, pool, config, hoy)
        if radar:
            costos = await corrida.paso("gastos de Apify", lambda: sincronizar_apify(pool, config))
            log.info("gastos de Apify: %s", costos)
        return corrida
    finally:
        await pool.close()


async def _alertas(
    corrida: Corrida, pool: asyncpg.Pool, config: Configuracion, hoy: date, forzar_riesgo: bool
) -> None:
    repo = RepositorioAlertas(pool)
    corrida.alertas = await corrida.paso("alertas", lambda: correr_alertas(repo, hoy))
    nuevas = list(corrida.alertas.nuevas) if corrida.alertas else []
    nuevas += await corrida.paso("avisos de metas", lambda: correr_metas(pool, hoy)) or []

    async def comentarios() -> list[AlertaNueva]:
        await correr_comentarios(pool, config, hoy)
        return await correr_avisos(pool, hoy, config.zona_horaria)

    # Antes del correo: los negativos de ayer salen en el resumen de hoy.
    nuevas += await corrida.paso("comentarios", comentarios) or []
    if corrida.alertas is not None:
        corrida.alertas.nuevas = nuevas

    async def destinatarios() -> list[str]:
        equipo = await repo.correos_equipo()
        return equipo + [d for d in config.alertas_destinatarios_extra if d not in equipo]

    async def correo() -> None:
        await enviar_resumen(config, await destinatarios(), nuevas, hoy.isoformat())

    await corrida.paso("correo de alertas", correo)

    async def riesgo() -> None:
        ranking = await correr_riesgo(RepositorioRiesgo(pool), hoy)
        for ev in ranking:
            log.info("riesgo: %s %s %s", ev.nivel, ev.puntaje, ev.cliente)
        await enviar_riesgo(config, await destinatarios(), ranking, lunes_de(hoy).isoformat())

    if hoy.weekday() == 0 or forzar_riesgo:  # lunes: ranking interno de riesgo
        await corrida.paso("ranking de riesgo", riesgo)


async def _cierre(corrida: Corrida, pool: asyncpg.Pool, config: Configuracion, hoy: date) -> None:
    corrida.puente = await corrida.paso(
        "puente CRM", lambda: correr_puente(RepositorioPuente(pool), config, hoy)
    )
    if corrida.puente is not None and corrida.puente.fallos:
        corrida.fallidos["puente CRM"] = RuntimeError("; ".join(corrida.puente.fallos))
    evaluadas = await corrida.paso("proyecciones", lambda: evaluar_proyecciones(pool, hoy))
    if evaluadas:
        log.info("proyecciones evaluadas: %s", evaluadas)
    # Antes de los mensuales: el PDF del día 1 ya debe llevar el informe nuevo.
    for g in await corrida.paso("genoma", lambda: correr_genoma(pool, config, hoy)) or []:
        log.info("genoma: %s", g)
    envios = await corrida.paso("reportes mensuales", lambda: enviar_mensuales(pool, config, hoy))
    for envio in envios or []:
        log.info("reporte mensual %s: %s %s", envio.cliente, envio.estado, envio.error or "")
    if hoy.weekday() == 6:  # domingo: compactar snapshots y caducar conexiones
        m = await corrida.paso("mantenimiento", lambda: mantenimiento(pool))
        log.info("mantenimiento: %s", m)


def describir_fallidos(fallidos: dict[str, Exception]) -> tuple[str, Exception]:
    """Un solo aviso por corrida, aunque hayan fallado varios pasos."""
    if len(fallidos) == 1:
        ((paso, error),) = fallidos.items()
        return f"el cron en el paso «{paso}»", error
    detalle = " · ".join(f"{p}: {type(e).__name__}: {str(e)[:80]}" for p, e in fallidos.items())
    return f"el cron en {len(fallidos)} pasos: {', '.join(fallidos)}", RuntimeError(detalle)


async def avisar_caida(
    config: Configuracion, error: Exception, componente: str = "la captura diaria"
) -> None:
    """El cron se cayó, o terminó con pasos fallidos: que el equipo lo sepa el mismo día."""
    avisador = AvisadorFallos(config)
    try:
        pool = await crear_pool(config.database_url)
    except Exception:
        logging.getLogger(__name__).warning("sin base para leer destinatarios del aviso")
    else:
        try:
            await avisador.cargar_destinatarios(pool)
        finally:
            await pool.close()
    await avisador.avisar(componente, "cron", error)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    iniciar_sentry(obtener_config(), "cron")
    parser = argparse.ArgumentParser(description="Captura diaria de DatIO")
    parser.add_argument("--plataforma", default=None, help="solo esta plataforma (ej. meta_ig)")
    parser.add_argument("--hasta", type=date.fromisoformat, default=None, help="último día")
    parser.add_argument("--sin-radar", action="store_true", help="no correr el radar competitivo")
    parser.add_argument("--forzar-radar", action="store_true", help="radar aunque no toque")
    parser.add_argument("--live", action="store_true", help="captura intradía provisional")
    parser.add_argument("--sin-alertas", action="store_true", help="no detectar ni avisar alertas")
    parser.add_argument(
        "--forzar-riesgo", action="store_true", help="ranking de riesgo aunque no sea lunes"
    )
    args = parser.parse_args(argv)

    try:
        corrida = asyncio.run(
            ejecutar(
                args.plataforma,
                args.hasta,
                not args.sin_radar,
                args.forzar_radar,
                args.live,
                not args.sin_alertas,
                args.forzar_riesgo,
            )
        )
    except Exception as e:
        asyncio.run(avisar_caida(obtener_config(), e))
        raise
    if corrida.fallidos:
        componente, fallo = describir_fallidos(corrida.fallidos)
        asyncio.run(avisar_caida(obtener_config(), fallo, componente))
    resumen, radar, alertas, puente = (
        corrida.captura,
        corrida.radar,
        corrida.alertas,
        corrida.puente,
    )
    for r in resumen.resultados:
        print(
            f"{r.conector:10s} cuenta={r.cuenta_id} {r.desde}→{r.hasta} "
            f"filas={r.filas_escritas} estado={r.estado}"
        )
    for cuenta_id, error in resumen.errores.items():
        print(f"ERROR cuenta={cuenta_id}: {error}", file=sys.stderr)
    if resumen.sin_conector:
        print(f"Sin conector todavía: cuentas {resumen.sin_conector}")
    print(f"Total filas escritas: {resumen.filas_escritas}")
    if radar is not None:
        print(
            f"radar: {radar.competidores} competidores, {radar.snapshots} valores, "
            f"USD {radar.costo_usd:.4f}, errores={radar.errores}, omitidos={radar.omitidos}"
        )
    if puente is not None:
        for d in puente.disparos:
            estado = f"error={d.error}" if d.error else f"ref={d.objeto_ref}"
            print(f"puente: {d.cliente} · {d.accion.codigo} → {estado}")
        print(
            f"puente: {puente.clientes_evaluados} clientes con CRM, "
            f"{len(puente.disparos)} disparos, omitidos={puente.omitidos}"
        )
    if alertas is not None:
        print(
            f"alertas: {len(alertas.nuevas)} nueva(s) sobre {alertas.cuentas_revisadas} cuentas "
            f"y {alertas.metricas_evaluadas} métricas"
        )
        for a in alertas.nuevas:
            print(f"  [{a.severidad}] {a.titulo}")
    for nombre in corrida.fallidos:
        print(f"PASO FALLIDO {nombre}: {type(corrida.fallidos[nombre]).__name__}", file=sys.stderr)
    return 1 if corrida.fallidos or corrida.sin_captura else 0


if __name__ == "__main__":
    sys.exit(main())
