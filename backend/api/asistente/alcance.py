"""Qué puede responder el asistente en un reporte: solo lo que ese reporte muestra."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import asyncpg

from api.asistente.repositorio import RepositorioAsistente
from api.consulta.repositorio import Instancia, RepositorioConsulta
from api.metas.repositorio import RepositorioMetas
from api.narrativa.servicio import NOMBRE_RED

_DE_PUBLICACIONES = {"tabla_publicaciones", "top_publicaciones", "rendimiento_formato"}
_SIN_METRICAS = {"genoma", "comentarios", "metas"}  # tienen su propio permiso


@dataclass(frozen=True)
class MetricaDisponible:
    nombre: str
    unidad: str
    agregacion: str
    desde: date
    hasta: date


@dataclass
class Red:
    codigo: str
    nombre: str
    cuentas: list[int]
    metricas: dict[str, MetricaDisponible] = field(default_factory=dict)
    publicaciones: bool = False
    tipos: list[str] = field(default_factory=list)
    metas: bool = False
    competencia: dict[str, Any] | None = None  # config del bloque comparativo


def _textos(valor: Any) -> Iterator[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict | list):
        for v in valor.values() if isinstance(valor, dict) else valor:
            yield from _textos(v)


async def construir_alcance(pool: asyncpg.Pool, instancia: Instancia) -> dict[str, Red]:
    consulta, repo = RepositorioConsulta(pool), RepositorioAsistente(pool)
    con_meta = await RepositorioMetas(pool).redes_con_meta(instancia.cliente_id)
    redes: dict[str, Red] = {}
    codigos: dict[str, set[str]] = {}
    for pagina in await consulta.paginas(instancia.plantilla_id):
        red = pagina["plataforma"]
        if red is None:
            continue
        if red not in redes:
            cuentas = await consulta.cuentas_de_pagina(instancia.cliente_id, red)
            redes[red] = Red(red, NOMBRE_RED.get(red, red), cuentas)
        r = redes[red]
        for b in await consulta.bloques_de_pagina(instancia.id, pagina["id"]):
            if b.oculto or not r.cuentas:
                continue
            if b.tipo == "metas":
                r.metas = red in con_meta
            elif b.tipo.startswith("benchmark"):
                propia = b.config if b.tipo == "benchmark_tabla" else (r.competencia or {})
                r.competencia = {**propia, "plataforma": red}
            elif b.tipo not in _SIN_METRICAS:
                r.publicaciones |= b.tipo in _DE_PUBLICACIONES
                # Los códigos de métrica están en sitios distintos según el bloque; lo que no
                # sea un código de dim_metrica lo descarta la consulta de cobertura.
                codigos.setdefault(red, set()).update(_textos(b.config))
    for red, r in redes.items():
        for m in await repo.cobertura(r.cuentas, sorted(codigos.get(red, set()))):
            codigo = m.pop("codigo")
            r.metricas[codigo] = MetricaDisponible(**m)
        if r.publicaciones:
            r.tipos = await repo.tipos_publicacion(r.cuentas)
    return {
        c: r for c, r in redes.items() if r.metricas or r.publicaciones or r.metas or r.competencia
    }
