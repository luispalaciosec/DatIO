"""Avance de las metas de un cliente en un mes. Lo usan el reporte, la ficha y los avisos."""

from datetime import date, timedelta
from typing import Any

import asyncpg

from api.consulta.repositorio import RepositorioConsulta
from api.etl.conector_base import hoy_en
from api.metas.calculo import estado_meta
from api.metas.repositorio import RepositorioMetas
from api.prediccion.pacing import SEMANAS_REFERENCIA, calcular_pacing, limites_mes

__all__ = ["avance_metas", "hoy_en"]


async def avance_metas(
    pool: asyncpg.Pool, cliente_id: int, mes: date, hoy: date, plataforma: str | None = None
) -> list[dict[str, Any]]:
    metas = await RepositorioMetas(pool).listar(cliente_id, plataforma)
    datos = RepositorioConsulta(pool)
    inicio, fin = limites_mes(mes)
    desde = inicio - timedelta(days=7 * SEMANAS_REFERENCIA)
    series: dict[tuple[str, str], dict[date, float]] = {}
    for red in {str(m["plataforma"]) for m in metas}:
        cuentas = await datos.cuentas_de_pagina(cliente_id, red)
        codigos = [str(m["metrica"]) for m in metas if m["plataforma"] == red]
        for f in await datos.serie_metricas(cuentas, codigos, desde, min(fin, hoy), "dia"):
            if f["valor"] is not None:
                serie = series.setdefault((red, str(f["metrica_codigo"])), {})
                serie[f["periodo"]] = float(f["valor"])
    salida = []
    for m in metas:
        serie = series.get((m["plataforma"], m["metrica"]), {})
        p = calcular_pacing(serie, hoy, str(m["agregacion"]), mes=inicio)
        salida.append(
            {
                **m,
                "acumulado": p.acumulado,
                "avance": p.acumulado / m["valor"] * 100,
                "proyeccion": p.proyeccion_p50,
                "corte": p.corte.isoformat() if p.dias_transcurridos else None,
                "estado": estado_meta(p, m["valor"], cerrado=fin < hoy),
            }
        )
    return salida
