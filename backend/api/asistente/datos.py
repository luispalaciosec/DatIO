"""Ejecuta las consultas del plan. Todas las cifras y sus formatos salen de aquí."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg

from api.asistente.alcance import MetricaDisponible, Red
from api.asistente.plan import Competencia, Consulta, Evolucion, Metas, Publicaciones, Resumen
from api.consulta.repositorio import RepositorioConsulta
from api.metas.servicio import avance_metas
from api.narrativa.hechos import MESES, num
from api.prediccion.pacing import limites_mes
from api.resolvedores import REGISTRO, Contexto, delta_porcentual, periodo_anterior

MAX_POSTS = 500
SIN_VALOR = "—"
ESTADO_META = {
    "cumplida": "Cumplida",
    "no_cumplida": "No cumplida",
    "en_camino": "En camino",
    "en_riesgo": "En riesgo",
    "pronto": "Aún es pronto para saberlo",
    "sin_proyeccion": "Sin proyección",
}


@dataclass
class Tabla:
    """Sin filas = no hay datos, y la nota explica por qué."""

    titulo: str
    columnas: list[str] = field(default_factory=list)
    filas: list[list[str]] = field(default_factory=list)
    nota: str = ""
    detalles: list[dict[str, str | None]] | None = None  # texto y enlace de cada publicación


@dataclass(frozen=True)
class Entorno:
    pool: asyncpg.Pool
    cliente_id: int
    zona: str
    hoy: date


def fecha(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def rango(desde: date, hasta: date) -> str:
    return fecha(desde) if desde == hasta else f"del {fecha(desde)} al {fecha(hasta)}"


def cifra(v: Any, unidad: str) -> str:
    if v is None:
        return SIN_VALOR
    if unidad == "segundos":
        return f"{num(float(v))} s"
    return num(float(v), unidad if unidad in ("porcentaje", "moneda") else "entero")


def _cambio(actual: Any, anterior: Any) -> str:
    d = delta_porcentual(actual, anterior)
    if d is None:
        return SIN_VALOR
    if abs(d) < 0.05:
        return "sin cambio"
    return f"{'subió' if d > 0 else 'bajó'} {num(abs(d), 'porcentaje')}"


def _sin_datos(red: Red, m: MetricaDisponible, desde: date, hasta: date) -> Tabla:
    return Tabla(
        red.nombre,
        nota=f"No hay datos de {m.nombre} en {red.nombre} {rango(desde, hasta)}. "
        f"Los que hay van {rango(m.desde, m.hasta)}.",
    )


async def _resumen(e: Entorno, red: Red, c: Resumen) -> list[Tabla]:
    repo = RepositorioConsulta(e.pool)
    tablas: list[Tabla] = []
    # Cada métrica puede tener datos entre fechas distintas: se agrupan las que coinciden.
    grupos: dict[tuple[date, date], list[str]] = {}
    for codigo in c.metricas:
        m = red.metricas[codigo]
        d, h = max(c.desde, m.desde), min(c.hasta, m.hasta)
        if d > h:
            tablas.append(_sin_datos(red, m, c.desde, c.hasta))
        else:
            grupos.setdefault((d, h), []).append(codigo)
    for (d, h), codigos in grupos.items():
        d0, h0 = periodo_anterior(d, h)
        if c.comparar_desde and c.comparar_hasta and c.comparar_desde <= c.comparar_hasta:
            d0, h0 = c.comparar_desde, c.comparar_hasta
            if (d, h) != (c.desde, c.hasta):  # recortado: se comparan los mismos días
                h0 = min(h0, d0 + (h - d))
        actual = await repo.agregar_metricas(red.cuentas, codigos, d, h)
        anterior = await repo.agregar_metricas(red.cuentas, codigos, d0, h0)
        t = Tabla(
            f"{red.nombre}, {rango(d, h)}", ["Métrica", "En el período", "Comparación", "Cambio"]
        )
        comparada = False
        for codigo in codigos:
            m = red.metricas[codigo]
            a, b = actual.get(codigo), anterior.get(codigo)
            va = a.valor if a else None
            # Contra días sin datos la comparación engaña: no se hace.
            vb = b.valor if b and m.desde <= d0 and h0 <= m.hasta else None
            comparada |= vb is not None
            t.filas.append([m.nombre, cifra(va, m.unidad), cifra(vb, m.unidad), _cambio(va, vb)])
        notas = [
            f"Comparado con el período {rango(d0, h0)}."
            if comparada
            else "Sin datos completos de un período anterior para comparar."
        ]
        if any(a.provisional for a in actual.values()):
            notas.append("Incluye datos provisionales, que aún pueden cambiar.")
        t.nota = " ".join(notas)
        tablas.append(t)
    return tablas


def _fin_periodo(inicio: date, granularidad: str) -> date:
    if granularidad == "mes":
        return limites_mes(inicio)[1]
    return inicio + timedelta(days=6 if granularidad == "semana" else 0)


async def _evolucion(e: Entorno, red: Red, c: Evolucion) -> list[Tabla]:
    m = red.metricas[c.metrica]
    d, h = max(c.desde, m.desde), min(c.hasta, m.hasta)
    if d > h:
        return [_sin_datos(red, m, c.desde, c.hasta)]
    gran = c.granularidad
    if gran == "dia" and (h - d).days > 45:
        gran = "semana"
    if gran == "semana" and (h - d).days > 190:
        gran = "mes"
    serie = await RepositorioConsulta(e.pool).serie_metricas(red.cuentas, [c.metrica], d, h, gran)
    t = Tabla(f"{m.nombre} en {red.nombre}, {rango(d, h)}", ["Período", m.nombre])
    completos: list[tuple[float, str]] = []
    for p in serie:
        inicio: date = p["periodo"]
        etiqueta = {
            "dia": fecha(inicio),
            "semana": f"semana del {fecha(inicio)}",
            "mes": f"{MESES[inicio.month - 1]} de {inicio.year}",
        }[gran]
        if inicio < d or _fin_periodo(inicio, gran) > h:
            etiqueta += " (parcial)"
        elif p["valor"] is not None:
            completos.append((float(p["valor"]), etiqueta))
        t.filas.append([etiqueta, cifra(p["valor"], m.unidad)])
    if len(completos) > 1:
        alto, bajo = max(completos), min(completos)
        t.nota = (
            f"Valor más alto: {cifra(alto[0], m.unidad)} ({alto[1]}). "
            f"Más bajo: {cifra(bajo[0], m.unidad)} ({bajo[1]})."
        )
    return [t]


async def _publicaciones(e: Entorno, red: Red, c: Publicaciones) -> list[Tabla]:
    repo = RepositorioConsulta(e.pool)
    info = (await repo.metricas_info([c.metrica]))[c.metrica]
    posts = [
        p
        for p in await repo.publicaciones(red.cuentas, c.desde, c.hasta, c.metrica, MAX_POSTS)
        if (c.formato is None or p["tipo"] == c.formato)
        and p["metricas"].get(c.metrica) is not None
    ]
    que = f"publicaciones de tipo {c.formato}" if c.formato else "publicaciones"
    if not posts:
        return [
            Tabla(
                red.nombre,
                nota=f"No hay {que} con {info['nombre_es']} en {red.nombre} "
                f"{rango(c.desde, c.hasta)}.",
            )
        ]
    if c.orden == "peores":
        posts.reverse()
    elegidas = posts[: c.cuantas]
    zona = ZoneInfo(e.zona)
    return [
        Tabla(
            f"{red.nombre}: {que} con {'más' if c.orden == 'mejores' else 'menos'} "
            f"{info['nombre_es'].lower()}, {rango(c.desde, c.hasta)}",
            ["Publicación", info["nombre_es"]],
            [
                [
                    f"{(p['tipo'] or 'publicación').capitalize()} del "
                    f"{fecha(p['publicado_en'].astimezone(zona).date())}",
                    cifra(p["metricas"][c.metrica], info["unidad"]),
                ]
                for p in elegidas
            ],
            f"Se muestran {len(elegidas)} de {len(posts)}.",
            [
                {"texto": (p["caption"] or "")[:140] or None, "enlace": p["permalink"]}
                for p in elegidas
            ],
        )
    ]


async def _metas(e: Entorno, red: Red, c: Metas) -> list[Tabla]:
    mes = date.fromisoformat(f"{c.mes}-01")
    nombre = f"{MESES[mes.month - 1]} de {mes.year}"
    metas = await avance_metas(e.pool, e.cliente_id, mes, e.hoy, red.codigo)
    con_datos = [m for m in metas if m["corte"]]
    if not con_datos:
        return [Tabla(red.nombre, nota=f"No hay datos de metas de {red.nombre} en {nombre}.")]
    corte = max(date.fromisoformat(m["corte"]) for m in con_datos)
    return [
        Tabla(
            f"Metas de {red.nombre}, {nombre}",
            ["Meta", "Objetivo", "Acumulado", "Avance", "Cierre proyectado", "Estado"],
            [
                [
                    m["nombre"],
                    cifra(m["valor"], m["unidad"]),
                    cifra(m["acumulado"], m["unidad"]),
                    cifra(m["avance"], "porcentaje"),
                    cifra(m["proyeccion"], m["unidad"]),
                    ESTADO_META.get(m["estado"], m["estado"]),
                ]
                for m in con_datos
            ],
            f"Datos hasta el {fecha(corte)}. Se usa la meta mensual vigente hoy.",
        )
    ]


async def _competencia(e: Entorno, red: Red, _: Competencia) -> list[Tabla]:
    hasta = e.hoy - timedelta(days=1)
    r = await REGISTRO["benchmark_tabla"](
        Contexto(
            RepositorioConsulta(e.pool),
            red.cuentas,
            e.cliente_id,
            dict(red.competencia or {}),
            hasta - timedelta(days=27),
            hasta,
            None,
        )
    )
    if r.meta["sin_competidores"]:
        return [Tabla(red.nombre, nota=f"No hay competidores cargados en {red.nombre}.")]
    columnas = r.meta["columnas"]
    unidades = [(c["metrica"], c["formato"]) for c in columnas]
    propia = next(f for f in r.datos if f["propio"])
    puestos = [
        f"{c['etiqueta']}: puesto {propia['posicion'][c['metrica']]}"
        for c in columnas
        if c["metrica"] in propia["posicion"]
    ]
    nota = f"Promedios de las últimas {r.meta['ultimas_publicaciones']} publicaciones."
    if r.meta["snapshot"]:
        captura = date.fromisoformat(r.meta["snapshot"])
        nota += f" Competencia capturada hasta el {fecha(captura)}."
    if puestos:
        nota += f" {propia['nombre']} entre {len(r.datos)} marcas: {'; '.join(puestos)}."
    return [
        Tabla(
            f"Comparación con la competencia en {red.nombre}",
            ["Marca", *(c["etiqueta"] for c in columnas)],
            [
                [
                    f["nombre"],
                    *(cifra(f["valores"].get(m), u) for m, u in unidades),
                ]
                for f in r.datos
            ],
            nota,
        )
    ]


async def ejecutar(e: Entorno, red: Red, c: Consulta) -> list[Tabla]:
    if isinstance(c, Resumen):
        return await _resumen(e, red, c)
    if isinstance(c, Evolucion):
        return await _evolucion(e, red, c)
    if isinstance(c, Publicaciones):
        return await _publicaciones(e, red, c)
    if isinstance(c, Metas):
        return await _metas(e, red, c)
    return await _competencia(e, red, c)
