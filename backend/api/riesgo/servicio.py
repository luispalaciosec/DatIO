"""Cuentas en riesgo (B): ranking semanal interno de marcas, versión ligera de PT-19 sin CRM.

Reglas puras sobre cifras ya calculadas (sin LLM). Interno: nunca se expone al cliente.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from api.riesgo.repositorio import RepositorioRiesgo, Totales

log = logging.getLogger(__name__)

VENTANA_DIAS = 28
DIAS_MINIMOS_CON_DATO = 20
CAIDA_ORGANICA = 0.20
CAIDA_PAUTA = 0.30
DIAS_SIN_PUBLICAR = 10
DIAS_SIN_VISITAS = 30
MINIMO_INTERACCIONES = (
    300.0  # volumen previo mínimo en la ventana (~10/día) para no alarmar por ruido
)
MINIMO_IMPRESIONES = 3000.0  # ~100/día
MINIMO_INVERSION = 20.0
UMBRAL_ROJO = 5
UMBRAL_AMARILLO = 2
PESOS = {
    "interacciones_baja": 3,
    "visibilidad_baja": 2,
    "sin_publicar": 3,
    "pauta_rinde_menos": 2,
    "datos_rotos": 2,
    "reporte_sin_uso": 3,
}


@dataclass
class DatosMarca:
    cliente_id: int
    cliente: str
    actual: Totales
    previa: Totales
    ultima_publicacion: datetime | None
    alertas_operativas: int
    usuarios_cliente: int
    ultima_visita_cliente: datetime | None


@dataclass
class Senal:
    codigo: str
    peso: int
    texto: str


@dataclass
class EvaluacionRiesgo:
    cliente_id: int
    cliente: str
    puntaje: int
    nivel: str
    senales: list[Senal] = field(default_factory=list)
    tendencia: str = "nuevo"  # nuevo | empeoró | mejoró | igual
    puntaje_anterior: int | None = None


def _num(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _promedio(t: Totales, codigo: str) -> float | None:
    """Promedio diario de la métrica si la ventana tiene suficientes días con dato."""
    suma, dias = t.get(codigo, (0.0, 0))
    if dias < DIAS_MINIMOS_CON_DATO:
        return None
    return suma / dias


def _caida(
    actual: Totales, previa: Totales, codigo: str, minimo: float
) -> tuple[float, float, float] | None:
    """(caída relativa, promedio actual, promedio previo) o None si no se puede evaluar."""
    a, p = _promedio(actual, codigo), _promedio(previa, codigo)
    if a is None or p is None or p * VENTANA_DIAS < minimo:
        return None
    return (p - a) / p, a, p


def nivel_de(puntaje: int) -> str:
    if puntaje >= UMBRAL_ROJO:
        return "rojo"
    if puntaje >= UMBRAL_AMARILLO:
        return "amarillo"
    return "verde"


def evaluar(d: DatosMarca, ahora: datetime) -> EvaluacionRiesgo:
    senales: list[Senal] = []

    def agregar(codigo: str, texto: str) -> None:
        senales.append(Senal(codigo, PESOS[codigo], texto))

    c = _caida(d.actual, d.previa, "interacciones", MINIMO_INTERACCIONES)
    if c and c[0] >= CAIDA_ORGANICA:
        agregar(
            "interacciones_baja",
            f"Interacciones −{c[0] * 100:.0f} % frente a las 4 semanas anteriores "
            f"({_num(c[1])}/día vs {_num(c[2])}/día)",
        )

    vis = "impresiones" if "impresiones" in d.previa else "alcance"
    c = _caida(d.actual, d.previa, vis, MINIMO_IMPRESIONES)
    if c and c[0] >= CAIDA_ORGANICA:
        agregar(
            "visibilidad_baja",
            f"{vis.capitalize()} −{c[0] * 100:.0f} % frente a las 4 semanas anteriores "
            f"({_num(c[1])}/día vs {_num(c[2])}/día)",
        )

    if d.ultima_publicacion is not None:
        dias = (ahora - d.ultima_publicacion).days
        if dias >= DIAS_SIN_PUBLICAR:
            agregar("sin_publicar", f"{dias} días sin publicar en ninguna red")

    inv_a, inv_p = _promedio(d.actual, "inversion"), _promedio(d.previa, "inversion")
    cli_a, cli_p = _promedio(d.actual, "clics_pauta"), _promedio(d.previa, "clics_pauta")
    if (
        inv_a
        and inv_p
        and cli_a is not None
        and cli_p is not None
        and inv_p * VENTANA_DIAS >= MINIMO_INVERSION
    ):
        efic_a, efic_p = cli_a / inv_a, cli_p / inv_p
        if efic_p > 0 and (efic_p - efic_a) / efic_p >= CAIDA_PAUTA:
            agregar(
                "pauta_rinde_menos",
                f"Meta Ads rinde menos: {efic_a:.1f} clics por dólar vs {efic_p:.1f} "
                f"(−{(efic_p - efic_a) / efic_p * 100:.0f} %)",
            )

    if d.alertas_operativas:
        agregar(
            "datos_rotos",
            f"{d.alertas_operativas} alerta(s) operativa(s) abierta(s): captura o acceso "
            "con problemas",
        )

    if d.usuarios_cliente == 0:
        agregar("reporte_sin_uso", "Nadie del cliente tiene acceso al reporte (sin invitados)")
    elif d.ultima_visita_cliente is None:
        agregar("reporte_sin_uso", "Nadie del cliente ha abierto el reporte todavía")
    elif (ahora - d.ultima_visita_cliente).days >= DIAS_SIN_VISITAS:
        dias = (ahora - d.ultima_visita_cliente).days
        agregar("reporte_sin_uso", f"Nadie del cliente abre el reporte desde hace {dias} días")

    puntaje = sum(s.peso for s in senales)
    return EvaluacionRiesgo(d.cliente_id, d.cliente, puntaje, nivel_de(puntaje), senales)


def lunes_de(hoy: date) -> date:
    return hoy - timedelta(days=hoy.weekday())


def tendencia(puntaje: int, anterior: int | None) -> str:
    if anterior is None:
        return "nuevo"
    if puntaje > anterior:
        return "empeoró"
    if puntaje < anterior:
        return "mejoró"
    return "igual"


async def correr_riesgo(repo: RepositorioRiesgo, hoy: date) -> list[EvaluacionRiesgo]:
    """Evalúa todas las marcas activas, guarda la foto de la semana y devuelve el ranking."""
    semana = lunes_de(hoy)
    hasta = hoy - timedelta(days=1)
    desde_actual = hasta - timedelta(days=VENTANA_DIAS - 1)
    desde_previa = desde_actual - timedelta(days=VENTANA_DIAS)
    ahora = datetime.combine(hoy, datetime.min.time(), tzinfo=UTC)
    anteriores = await repo.puntajes_de_semana(semana - timedelta(days=7))
    salida: list[EvaluacionRiesgo] = []
    for m in await repo.marcas():
        cid = int(m["id"])
        datos = DatosMarca(
            cliente_id=cid,
            cliente=str(m["nombre"]).strip(),
            actual=await repo.totales(cid, desde_actual, hasta),
            previa=await repo.totales(cid, desde_previa, desde_actual - timedelta(days=1)),
            ultima_publicacion=await repo.ultima_publicacion(cid),
            alertas_operativas=await repo.alertas_operativas_abiertas(cid),
            usuarios_cliente=await repo.usuarios_cliente(cid),
            ultima_visita_cliente=await repo.ultima_visita_cliente(cid),
        )
        ev = evaluar(datos, ahora)
        ev.puntaje_anterior = anteriores.get(cid)
        ev.tendencia = tendencia(ev.puntaje, ev.puntaje_anterior)
        await repo.guardar(cid, semana, ev.puntaje, ev.nivel, [s.__dict__ for s in ev.senales])
        salida.append(ev)
    salida.sort(key=lambda e: (-e.puntaje, e.cliente))
    log.info("riesgo: %d marcas evaluadas para la semana del %s", len(salida), semana)
    return salida
