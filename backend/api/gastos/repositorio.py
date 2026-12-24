"""SQL de gastos. Tres fuentes: llm_uso (IA), gasto_apify (radar) y servicios_fijos."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import asyncpg

# Cada competidor consultado en una corrida del radar, con el cliente al que pertenece.
# «runs» lo escribe el radar de perfiles ({actor: run_id}); «run_id», el de pauta.
_PERFILES_POR_CORRIDA = """
    SELECT r.run_id, r.actor, p.competidor_id, k.cliente_id, p.capturado_en
    FROM   raw_payloads p
    JOIN   cliente_competidores k ON k.id = p.competidor_id
    CROSS  JOIN LATERAL (
        SELECT key AS actor, value AS run_id
        FROM   jsonb_each_text(CASE WHEN jsonb_typeof(p.params->'runs') = 'object'
                                    THEN p.params->'runs' ELSE '{}'::jsonb END)
        UNION ALL
        SELECT p.endpoint, p.params->>'run_id' WHERE p.params ? 'run_id'
    ) r
"""


class RepositorioGastos:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ---- Apify --------------------------------------------------------------

    async def corridas_pendientes(self, limite: int) -> list[dict[str, Any]]:
        """Corridas sin costo guardado, o leídas tan pronto que Apify aún podía ajustarlo.

        Solo las recientes: Apify borra las corridas a los pocos días y las viejas ya no
        tienen costo que consultar."""
        filas = await self._pool.fetch(
            f"""
            SELECT c.run_id, min(c.actor) AS actor
            FROM   ({_PERFILES_POR_CORRIDA}) c
            WHERE  c.capturado_en >= now() - interval '14 days' AND NOT EXISTS (
                SELECT 1 FROM gasto_apify g
                WHERE  g.run_id = c.run_id
                AND    g.actualizado_en >= g.iniciada_en + interval '12 hours')
            GROUP  BY c.run_id
            ORDER  BY max(c.capturado_en) DESC
            LIMIT  $1
            """,
            limite,
        )
        return [dict(f) for f in filas]

    async def guardar_corrida(
        self, run_id: str, actor: str, iniciada_en: datetime, costo: Decimal
    ) -> None:
        """Reparte el costo entre los clientes según cuántos perfiles suyos se consultaron."""
        async with self._pool.acquire() as con, con.transaction():
            await con.execute("DELETE FROM gasto_apify WHERE run_id = $1", run_id)
            await con.execute(
                f"""
                INSERT INTO gasto_apify (run_id, cliente_id, actor, iniciada_en, costo_usd)
                SELECT $1, c.cliente_id, $2, $3,
                       $4::numeric * count(DISTINCT c.competidor_id)
                       / sum(count(DISTINCT c.competidor_id)) OVER ()
                FROM   ({_PERFILES_POR_CORRIDA}) c
                WHERE  c.run_id = $1
                GROUP  BY c.cliente_id
                """,
                run_id,
                actor,
                iniciada_en,
                costo,
            )

    # ---- servicios fijos ----------------------------------------------------

    async def crear_servicio(self, nombre: str, costo: Decimal, desde: date) -> int:
        return int(
            await self._pool.fetchval(
                "INSERT INTO servicios_fijos (nombre, costo_mensual_usd, desde) "
                "VALUES ($1, $2, $3) RETURNING id",
                nombre,
                costo,
                desde.replace(day=1),
            )
        )

    async def dar_de_baja(self, servicio_id: int, ultimo_mes: date) -> bool:
        """El servicio se deja de cobrar después de ese mes; los meses pasados no cambian."""
        estado = await self._pool.execute(
            "UPDATE servicios_fijos SET hasta = $2 WHERE id = $1 AND hasta IS NULL AND desde <= $2",
            servicio_id,
            ultimo_mes.replace(day=1),
        )
        return bool(estado.endswith(" 1"))

    async def eliminar_servicio(self, servicio_id: int) -> bool:
        estado = await self._pool.execute("DELETE FROM servicios_fijos WHERE id = $1", servicio_id)
        return bool(estado.endswith(" 1"))

    # ---- resumen ------------------------------------------------------------

    async def resumen(self, mes: date, zona: str) -> dict[str, Any]:
        """Gasto del mes por cliente. La tarifa fija se divide por igual entre marcas activas."""
        filas = await self._pool.fetch(
            """
            WITH limites AS (
                SELECT $1::date::timestamp AT TIME ZONE $2 AS desde,
                       ($1::date + interval '1 month') AT TIME ZONE $2 AS hasta
            ), ia AS (
                SELECT cliente_id, sum(costo_usd) AS costo,
                       count(*) FILTER (WHERE exito) AS llamadas,
                       count(*) FILTER (WHERE exito AND costo_usd IS NULL) AS sin_costo
                FROM   llm_uso, limites
                WHERE  creado_en >= desde AND creado_en < hasta
                GROUP  BY cliente_id
            ), apify AS (
                SELECT cliente_id, sum(costo_usd) AS costo
                FROM   gasto_apify, limites
                WHERE  iniciada_en >= desde AND iniciada_en < hasta
                GROUP  BY cliente_id
            ), todos AS (
                SELECT id, nombre, activo FROM clientes
                UNION ALL SELECT NULL, 'Sin cliente asignado', FALSE
            )
            SELECT t.id, t.nombre, t.activo,
                   coalesce(ia.costo, 0) AS ia, coalesce(ia.llamadas, 0) AS llamadas_ia,
                   coalesce(ia.sin_costo, 0) AS ia_sin_costo, coalesce(apify.costo, 0) AS apify
            FROM   todos t
            LEFT   JOIN ia    ON ia.cliente_id IS NOT DISTINCT FROM t.id
            LEFT   JOIN apify ON apify.cliente_id IS NOT DISTINCT FROM t.id
            WHERE  t.activo OR ia.cliente_id IS NOT NULL OR apify.cliente_id IS NOT NULL
                   OR ia.llamadas IS NOT NULL OR apify.costo IS NOT NULL
            """,
            mes,
            zona,
        )
        servicios = [
            {**dict(f), "costo_mensual_usd": float(f["costo_mensual_usd"])}
            for f in await self._pool.fetch(
                "SELECT id, nombre, costo_mensual_usd, desde, hasta FROM servicios_fijos "
                "WHERE desde <= $1 AND (hasta IS NULL OR hasta >= $1) ORDER BY nombre, id",
                mes,
            )
        ]
        fijos = sum(s["costo_mensual_usd"] for s in servicios)
        activos = sum(1 for f in filas if f["activo"])
        clientes = []
        for f in filas:
            c = dict(f) | {"ia": float(f["ia"]), "apify": float(f["apify"])}
            c["fijos"] = fijos / activos if f["activo"] else 0.0
            c["total"] = c["ia"] + c["apify"] + c["fijos"]
            clientes.append(c)
        clientes.sort(key=lambda c: (-c["total"], c["nombre"]))
        ia = sum(c["ia"] for c in clientes)
        apify = sum(c["apify"] for c in clientes)
        return {
            "clientes": clientes,
            "servicios": servicios,
            "totales": {"ia": ia, "apify": apify, "fijos": fijos, "total": ia + apify + fijos},
        }

    async def ia_por_tarea(self, mes: date, zona: str) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT tarea, modelo, count(*) AS llamadas, sum(tokens_entrada) AS tokens_entrada,
                   sum(tokens_salida) AS tokens_salida, sum(costo_usd)::float8 AS costo
            FROM   llm_uso
            WHERE  exito AND creado_en >= $1::date::timestamp AT TIME ZONE $2
            AND    creado_en < ($1::date + interval '1 month') AT TIME ZONE $2
            GROUP  BY tarea, modelo ORDER BY costo DESC NULLS LAST, tarea
            """,
            mes,
            zona,
        )
        return [dict(f) for f in filas]
