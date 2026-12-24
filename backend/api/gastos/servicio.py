"""Trae de Apify el costo real de cada corrida del radar y lo reparte entre clientes."""

import asyncio
import logging
from datetime import datetime
from decimal import Decimal
from typing import Any

import asyncpg
import httpx

from api.config import Configuracion
from api.etl.radar import API
from api.gastos.repositorio import RepositorioGastos

log = logging.getLogger(__name__)
EN_PARALELO = 5


async def consultar_corrida(http: httpx.AsyncClient, run_id: str) -> tuple[datetime, Decimal]:
    """(inicio, costo en USD) según Apify. usageTotalUsd es lo que se paga por la corrida."""
    r = await http.get(f"{API}/actor-runs/{run_id}")
    r.raise_for_status()
    run = r.json()["data"]
    if run.get("usageTotalUsd") is None:
        raise LookupError(f"Apify no informa el costo de {run_id}")
    inicio = datetime.fromisoformat(str(run["startedAt"]).replace("Z", "+00:00"))
    return inicio, Decimal(str(run["usageTotalUsd"]))


async def sincronizar_apify(
    pool: asyncpg.Pool, config: Configuracion, limite: int = 300
) -> dict[str, int]:
    """Idempotente. Una corrida que Apify no encuentra se cuenta y no frena a las demás."""
    if not config.apify_token:
        return {"leidas": 0, "fallidas": 0}
    repo = RepositorioGastos(pool)
    pendientes = await repo.corridas_pendientes(limite)
    turno = asyncio.Semaphore(EN_PARALELO)

    async def una(http: httpx.AsyncClient, corrida: dict[str, Any]) -> bool:
        async with turno:
            try:
                inicio, costo = await consultar_corrida(http, corrida["run_id"])
            except (httpx.HTTPError, LookupError, ValueError) as e:
                log.warning("gastos: corrida %s sin costo (%s)", corrida["run_id"], e)
                return False
            await repo.guardar_corrida(corrida["run_id"], corrida["actor"], inicio, costo)
            return True

    cabeceras = {"Authorization": f"Bearer {config.apify_token}"}
    async with httpx.AsyncClient(timeout=30, headers=cabeceras) as http:
        resultados = await asyncio.gather(*(una(http, c) for c in pendientes))
    return {"leidas": sum(resultados), "fallidas": len(resultados) - sum(resultados)}
