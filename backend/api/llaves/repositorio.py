"""SQL de las llaves de API. De cada llave solo se guarda el hash."""

from typing import Any

import asyncpg

from api.llm.router import SECTORES_REGULADOS

LIMITE_MINUTO = 120

# Un cliente admite llaves si se autorizó a mano o si tiene un sector y no es financiero.
_ADMITE = """(c.llaves_autorizadas OR (TRIM(COALESCE(c.sector, '')) <> ''
              AND LOWER(TRIM(c.sector)) <> ALL($2::text[])))"""
# Quien la creó sigue en el equipo, el cliente sigue activo y sigue admitiendo llaves.
_VIGENTE = f"""(c.activo AND {_ADMITE} AND EXISTS (
              SELECT 1 FROM usuarios u
              WHERE u.email = l.creada_por AND u.rol = 'equipo' AND u.activo))"""


class RepositorioLlaves:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def cliente(self, cliente_id: int) -> dict[str, Any] | None:
        fila = await self._pool.fetchrow(
            f"SELECT c.activo, {_ADMITE} AS admite FROM clientes c WHERE c.id = $1",
            cliente_id,
            list(SECTORES_REGULADOS),
        )
        return dict(fila) if fila else None

    async def listar(self, cliente_id: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            f"""
            SELECT l.id, l.nombre, l.prefijo, l.permisos, l.creada_por, l.creada_en, l.vence_en,
                   l.ultimo_uso, l.revocada_por, l.revocada_en,
                   CASE WHEN l.revocada_en IS NOT NULL THEN 'revocada'
                        WHEN l.vence_en <= NOW() THEN 'vencida'
                        WHEN NOT {_VIGENTE} THEN 'suspendida'
                        ELSE 'activa' END AS estado
            FROM   api_llaves l JOIN clientes c ON c.id = l.cliente_id
            WHERE  l.cliente_id = $1
            ORDER  BY l.revocada_en IS NOT NULL, l.vence_en <= NOW(), l.id DESC
            """,
            cliente_id,
            list(SECTORES_REGULADOS),
        )
        return [dict(f) for f in filas]

    async def crear(
        self,
        cliente_id: int,
        nombre: str,
        permisos: list[str],
        creada_por: str,
        prefijo: str,
        hash_llave: str,
    ) -> dict[str, Any]:
        fila = await self._pool.fetchrow(
            """
            INSERT INTO api_llaves (cliente_id, nombre, permisos, creada_por, prefijo, hash,
                                    vence_en)
            VALUES ($1, $2, $3, $4, $5, $6, NOW() + INTERVAL '12 months')
            RETURNING id, vence_en
            """,
            cliente_id,
            nombre,
            permisos,
            creada_por,
            prefijo,
            hash_llave,
        )
        return dict(fila) if fila else {}

    async def revocar(self, cliente_id: int, llave_id: int, revocada_por: str) -> bool:
        """Revoca la llave y cancela los envíos que propuso y nadie ha aprobado."""
        async with self._pool.acquire() as con, con.transaction():
            estado = await con.execute(
                "UPDATE api_llaves SET revocada_en = NOW(), revocada_por = $3 "
                "WHERE id = $2 AND cliente_id = $1 AND revocada_en IS NULL",
                cliente_id,
                llave_id,
                revocada_por,
            )
            if str(estado) != "UPDATE 1":
                return False
            await con.execute(
                "UPDATE propuestas_envio SET estado = 'cancelada', decidida_por = $2, "
                "decidida_en = NOW() WHERE llave_id = $1 AND estado = 'pendiente'",
                llave_id,
                revocada_por,
            )
            return True

    async def usar(self, hash_llave: str) -> dict[str, Any] | None:
        """Valida la llave y cuenta el uso en una sola sentencia: la cuenta vale aunque haya
        varios procesos de la API. `espera` son los segundos que faltan si pasó el límite."""
        fila = await self._pool.fetchrow(
            f"""
            UPDATE api_llaves l
            SET    usos = CASE WHEN NOW() < l.ventana + INTERVAL '1 minute'
                               THEN l.usos + 1 ELSE 1 END,
                   ventana = CASE WHEN NOW() < l.ventana + INTERVAL '1 minute'
                                  THEN l.ventana ELSE NOW() END,
                   ultimo_uso = NOW()
            FROM   clientes c
            WHERE  l.hash = $1 AND c.id = l.cliente_id
              AND  l.revocada_en IS NULL AND l.vence_en > NOW() AND {_VIGENTE}
            RETURNING l.id, l.nombre, l.creada_por, l.permisos, l.vence_en, l.usos, l.cliente_id,
                      c.nombre AS cliente_nombre, c.slug AS cliente_slug,
                      CEIL(EXTRACT(EPOCH FROM l.ventana + INTERVAL '1 minute' - NOW()))::int
                          AS espera
            """,
            hash_llave,
            list(SECTORES_REGULADOS),
        )
        return dict(fila) if fila else None
