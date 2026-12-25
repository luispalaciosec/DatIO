"""SQL del asistente: qué datos hay y registro de preguntas con límite diario."""

import json
from typing import Any

import asyncpg

LIMITE_DIARIO = 20  # preguntas por cliente y día, equipo incluido
_HOY = "creado_en >= date_trunc('day', now() AT TIME ZONE $2) AT TIME ZONE $2"


class RepositorioAsistente:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def puede_ver(self, cliente_id: int, es_equipo: bool) -> bool:
        return es_equipo or bool(
            await self._pool.fetchval(
                "SELECT asistente_visible FROM clientes WHERE id = $1", cliente_id
            )
        )

    async def cobertura(self, cuentas: list[int], codigos: list[str]) -> list[dict[str, Any]]:
        """Métricas con datos de unas cuentas y entre qué fechas los hay."""
        filas = await self._pool.fetch(
            """
            SELECT d.codigo, d.nombre_es AS nombre, d.unidad, d.agregacion,
                   min(f.fecha) AS desde, max(f.fecha) AS hasta
            FROM   fct_metrica_diaria f JOIN dim_metrica d ON d.codigo = f.metrica_codigo
            WHERE  f.cuenta_id = ANY($1::bigint[]) AND f.metrica_codigo = ANY($2::text[])
            GROUP  BY d.codigo ORDER BY d.codigo
            """,
            cuentas,
            codigos,
        )
        return [dict(f) for f in filas]

    async def tipos_publicacion(self, cuentas: list[int]) -> list[str]:
        filas = await self._pool.fetch(
            "SELECT DISTINCT tipo FROM dim_publicacion "
            "WHERE cuenta_id = ANY($1::bigint[]) AND tipo IS NOT NULL ORDER BY tipo",
            cuentas,
        )
        return [str(f["tipo"]) for f in filas]

    async def usadas_hoy(self, cliente_id: int, zona: str) -> int:
        return int(
            await self._pool.fetchval(
                "SELECT count(*) FROM asistente_preguntas "
                f"WHERE cliente_id = $1 AND estado <> 'error' AND {_HOY}",
                cliente_id,
                zona,
            )
        )

    async def reservar(self, cliente_id: int, email: str, pregunta: str, zona: str) -> int | None:
        """Id de la pregunta, o None si el cliente ya usó las del día. El candado por cliente
        evita que dos preguntas simultáneas pasen las dos con un solo cupo libre."""
        async with self._pool.acquire() as con, con.transaction():
            await con.execute(
                "SELECT pg_advisory_xact_lock(hashtext('asistente'), $1::int)", cliente_id
            )
            v = await con.fetchval(
                f"""
                INSERT INTO asistente_preguntas (cliente_id, usuario_email, pregunta)
                SELECT $1, $3, $4
                WHERE  (SELECT count(*) FROM asistente_preguntas
                        WHERE cliente_id = $1 AND estado <> 'error' AND {_HOY}) < $5
                RETURNING id
                """,
                cliente_id,
                zona,
                email,
                pregunta,
                LIMITE_DIARIO,
            )
        return None if v is None else int(v)

    async def cerrar(
        self, pregunta_id: int, estado: str, consultas: list[dict[str, Any]] | None = None
    ) -> None:
        await self._pool.execute(
            "UPDATE asistente_preguntas SET estado = $2, consultas = $3::jsonb WHERE id = $1",
            pregunta_id,
            estado,
            None if consultas is None else json.dumps(consultas),
        )
