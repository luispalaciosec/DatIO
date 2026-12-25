"""Corrida del ETL desde línea de comandos (Railway Cron 06:00 Ecuador).

    python -m api.etl.cli [--plataforma ga4] [--hasta 2026-09-04] [--live]

--live (PT-12): captura hasta hoy, marca hoy y ayer como provisionales, sin radar ni
publicaciones. Pensado para un cron intradía (p. ej. cada 3 horas) sobre Meta.

Sale con código 1 si alguna cuenta falló, para que Railway marque la corrida en rojo.
"""

import argparse
import asyncio
import logging
import sys
from datetime import date

from api.alertas.correo import enviar_resumen
from api.alertas.repositorio import RepositorioAlertas
from api.alertas.servicio import ResumenAlertas, correr_alertas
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


async def ejecutar(
    plataforma: str | None,
    hasta: date | None,
    radar: bool = True,
    forzar_radar: bool = False,
    live: bool = False,
    alertas: bool = True,
    forzar_riesgo: bool = False,
) -> tuple[ResumenCorrida, ResumenRadar | None, ResumenAlertas | None, ResumenPuente | None]:
    config = obtener_config()
    pool = await crear_pool(config.database_url)
    try:
        repo = RepositorioETL(pool)
        resumen = await correr_todos(repo, config, plataforma, hasta, live=live)
        radar_resumen = None
        if radar and plataforma is None and not live:
            radar_resumen = await correr_radar(
                repo, config, forzar=forzar_radar, dias_minimos=config.radar_dias_minimos
            )
        alertas_resumen = None
        if alertas and plataforma is None and not live:
            hoy = hoy_en(config.zona_horaria)
            repo_alertas = RepositorioAlertas(pool)
            alertas_resumen = await correr_alertas(repo_alertas, hoy)
            # Aislado: un fallo en las metas no debe dejar al equipo sin las demás alertas.
            try:
                alertas_resumen.nuevas += await correr_metas(pool, hoy)
            except Exception:
                logging.getLogger(__name__).exception("avisos de metas falló")
            # Antes del correo: los negativos de ayer salen en el resumen de hoy.
            try:
                await correr_comentarios(pool, config, hoy)
                alertas_resumen.nuevas += await correr_avisos(pool, hoy, config.zona_horaria)
            except Exception:
                logging.getLogger(__name__).exception("comentarios falló")
            destinatarios = await repo_alertas.correos_equipo()
            destinatarios += [
                d for d in config.alertas_destinatarios_extra if d not in destinatarios
            ]
            await enviar_resumen(config, destinatarios, alertas_resumen.nuevas, hoy.isoformat())
            if hoy.weekday() == 0 or forzar_riesgo:  # lunes: ranking interno de riesgo
                # Aislado: un fallo del ranking no debe saltarse el puente ni los mensuales.
                try:
                    ranking = await correr_riesgo(RepositorioRiesgo(pool), hoy)
                    for ev in ranking:
                        logging.getLogger(__name__).info(
                            "riesgo: %s %s %s", ev.nivel, ev.puntaje, ev.cliente
                        )
                    await enviar_riesgo(config, destinatarios, ranking, lunes_de(hoy).isoformat())
                except Exception:
                    logging.getLogger(__name__).exception("ranking de riesgo falló")
        puente_resumen = None
        if alertas and plataforma is None and not live:
            hoy = hoy_en(config.zona_horaria)
            puente_resumen = await correr_puente(RepositorioPuente(pool), config, hoy)
            evaluadas = await evaluar_proyecciones(pool, hoy)
            if evaluadas:
                logging.getLogger(__name__).info("proyecciones evaluadas: %s", evaluadas)
            # Antes de los mensuales: el PDF del día 1 ya debe llevar el informe nuevo.
            for g in await correr_genoma(pool, config, hoy):
                logging.getLogger(__name__).info("genoma: %s", g)
            for envio in await enviar_mensuales(pool, config, hoy):
                logging.getLogger(__name__).info(
                    "reporte mensual %s: %s %s", envio.cliente, envio.estado, envio.error or ""
                )
            if hoy.weekday() == 6:  # domingo: compactar snapshots y caducar conexiones
                m = await mantenimiento(pool)
                logging.getLogger(__name__).info("mantenimiento: %s", m)
        if radar and plataforma is None and not live:
            # Aislado: no saber cuánto costó Apify no debe marcar la captura como caída.
            try:
                costos = await sincronizar_apify(pool, config)
                logging.getLogger(__name__).info("gastos de Apify: %s", costos)
            except Exception:
                logging.getLogger(__name__).exception("gastos de Apify falló")
        return resumen, radar_resumen, alertas_resumen, puente_resumen
    finally:
        await pool.close()


async def avisar_caida(config: Configuracion, error: Exception) -> None:
    """El cron se cayó antes de terminar: sin esto, ese día tampoco llegarían las alertas."""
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
    await avisador.avisar("la captura diaria", "cron", error)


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
        resumen, radar, alertas, puente = asyncio.run(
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
    return 1 if resumen.errores else 0


if __name__ == "__main__":
    sys.exit(main())
