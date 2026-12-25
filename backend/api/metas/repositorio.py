"""SQL de las metas. Toda lectura y escritura filtra por cliente_id."""

from datetime import date
from typing import Any

import asyncpg

# Alcanzar un número alto en estas métricas no es una meta: menos es mejor.
MENOS_ES_MEJOR = [
    "seguidores_perdidos",
    "oportunidades_perdidas",
    "desinstalaciones",
    "fallos_app",
    "anr_app",
]
DIAS_CON_DATOS = 60


class RepositorioMetas:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def listar(self, cliente_id: int, plataforma: str | None = None) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT m.id, m.plataforma, m.metrica_codigo AS metrica, d.nombre_es AS nombre,
                   d.unidad, d.agregacion, m.valor::float8 AS valor
            FROM   metas m JOIN dim_metrica d ON d.codigo = m.metrica_codigo
            WHERE  m.cliente_id = $1 AND ($2::text IS NULL OR m.plataforma = $2)
            ORDER  BY m.plataforma, m.id
            """,
            cliente_id,
            plataforma,
        )
        return [dict(f) for f in filas]

    async def redes_con_meta(self, cliente_id: int) -> set[str]:
        filas = await self._pool.fetch(
            "SELECT DISTINCT plataforma FROM metas WHERE cliente_id = $1", cliente_id
        )
        return {str(f["plataforma"]) for f in filas}

    async def valor(self, cliente_id: int, plataforma: str, metrica: str) -> float | None:
        v = await self._pool.fetchval(
            "SELECT valor FROM metas "
            "WHERE cliente_id = $1 AND plataforma = $2 AND metrica_codigo = $3",
            cliente_id,
            plataforma,
            metrica,
        )
        return None if v is None else float(v)

    async def clientes_con_metas(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            "SELECT c.id, c.nombre FROM clientes c "
            "WHERE c.activo AND EXISTS (SELECT 1 FROM metas m WHERE m.cliente_id = c.id) "
            "ORDER BY c.nombre"
        )
        return [dict(f) for f in filas]

    async def existe_cliente(self, cliente_id: int) -> bool:
        return bool(
            await self._pool.fetchval("SELECT TRUE FROM clientes WHERE id = $1", cliente_id)
        )

    async def opciones(self, cliente_id: int, hoy: date) -> list[dict[str, Any]]:
        """Métricas con datos recientes a las que se les puede poner una meta mensual."""
        filas = await self._pool.fetch(
            """
            SELECT DISTINCT c.plataforma, d.codigo AS metrica, d.nombre_es AS nombre, d.unidad
            FROM   cuentas_conectadas c
            JOIN   fct_metrica_diaria f ON f.cuenta_id = c.id AND f.fecha >= $2::date - $3::int
            JOIN   dim_metrica d ON d.codigo = f.metrica_codigo
            WHERE  c.cliente_id = $1 AND c.activo AND d.proyectable
              AND  d.agregacion IN ('suma', 'ultimo') AND d.unidad IN ('conteo', 'moneda')
              AND  d.codigo <> ALL($4::text[])
            ORDER  BY c.plataforma, d.nombre_es
            """,
            cliente_id,
            hoy,
            DIAS_CON_DATOS,
            MENOS_ES_MEJOR,
        )
        return [dict(f) for f in filas]

    async def crear(self, cliente_id: int, plataforma: str, metrica: str, valor: float) -> int:
        v = await self._pool.fetchval(
            "INSERT INTO metas (cliente_id, plataforma, metrica_codigo, valor) "
            "VALUES ($1, $2, $3, $4) RETURNING id",
            cliente_id,
            plataforma,
            metrica,
            valor,
        )
        return int(v)

    async def cambiar(self, cliente_id: int, meta_id: int, valor: float) -> bool:
        r = await self._pool.execute(
            "UPDATE metas SET valor = $3, actualizado_en = NOW() WHERE id = $2 AND cliente_id = $1",
            cliente_id,
            meta_id,
            valor,
        )
        return r.endswith(" 1")

    async def eliminar(self, cliente_id: int, meta_id: int) -> bool:
        r = await self._pool.execute(
            "DELETE FROM metas WHERE id = $2 AND cliente_id = $1", cliente_id, meta_id
        )
        return r.endswith(" 1")

    # ---- avisos ---------------------------------------------------------------------

    async def ya_avisada(self, clave: str) -> bool:
        """También cuenta las resueltas: resolver un aviso no hace que se repita."""
        return bool(
            await self._pool.fetchval(
                "SELECT TRUE FROM alertas WHERE tipo = 'meta' AND detalle->>'clave' = $1 LIMIT 1",
                clave,
            )
        )

    async def cerrar_avisos(self, vigentes: list[str]) -> int:
        r = await self._pool.execute(
            "UPDATE alertas SET resuelta = TRUE WHERE tipo = 'meta' AND NOT resuelta "
            "AND detalle->>'clave' <> ALL($1::text[])",
            vigentes,
        )
        return int(r.split()[-1])
