"""SQL de las notas internas y del registro de cambios hechos por agentes."""

from textwrap import shorten
from typing import Any

import asyncpg


class RepositorioNotas:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def listar(self, cliente_id: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            "SELECT id, mes, plataforma, texto, origen, creada_por, creada_en FROM notas_cliente "
            "WHERE cliente_id = $1 ORDER BY id DESC LIMIT 200",
            cliente_id,
        )
        return [dict(f) for f in filas]

    async def borrar(self, cliente_id: int, nota_id: int) -> bool:
        estado = await self._pool.execute(
            "DELETE FROM notas_cliente WHERE id = $2 AND cliente_id = $1", cliente_id, nota_id
        )
        return str(estado) == "DELETE 1"

    async def cambios(self, cliente_id: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT a.id, a.creada_en, a.accion, a.persona, l.nombre AS llave,
                   COALESCE(a.despues->>'titulo',
                            a.despues->>'nombre' || ' en ' || p.nombre,
                            a.despues->>'texto',
                            'Reporte de ' || (a.despues->>'mes')) AS resumen
            FROM   auditoria a
            LEFT   JOIN api_llaves l ON l.id = a.llave_id
            LEFT   JOIN plataformas p ON p.codigo = a.despues->>'red'
            WHERE  a.cliente_id = $1 ORDER BY a.id DESC LIMIT 20
            """,
            cliente_id,
        )
        return [{**f, "resumen": shorten(f["resumen"], 140, placeholder="…")} for f in filas]
