"""SQL de cuentas en riesgo (B). Solo lecturas agregadas por marca y la foto semanal."""

import json
from datetime import date, datetime
from typing import Any

import asyncpg

REDES_ORGANICAS = ["meta_ig", "meta_fb", "linkedin", "tiktok", "youtube"]
METRICAS_ORGANICAS = ["interacciones", "impresiones", "alcance"]
METRICAS_PAUTA = ["inversion", "clics_pauta"]

# métrica -> (suma en la ventana, días distintos con dato)
Totales = dict[str, tuple[float, int]]


class RepositorioRiesgo:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def marcas(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT cl.id, cl.nombre FROM clientes cl
            WHERE  cl.activo AND EXISTS (SELECT 1 FROM cuentas_conectadas c
                                         WHERE c.cliente_id = cl.id AND c.activo)
            ORDER  BY cl.nombre
            """
        )
        return [dict(f) for f in filas]

    async def totales(self, cliente_id: int, desde: date, hasta: date) -> Totales:
        filas = await self._pool.fetch(
            """
            SELECT v.metrica_codigo, sum(v.valor) AS suma, count(DISTINCT v.fecha) AS dias
            FROM   v_metrica_actual v
            JOIN   cuentas_conectadas c ON c.id = v.cuenta_id
            WHERE  c.cliente_id = $1 AND c.activo AND v.fecha BETWEEN $2 AND $3
              AND  ((c.plataforma = ANY($4::text[]) AND v.metrica_codigo = ANY($5::text[]))
                    OR (c.plataforma = 'meta_ads' AND v.metrica_codigo = ANY($6::text[])))
            GROUP  BY v.metrica_codigo
            """,
            cliente_id,
            desde,
            hasta,
            REDES_ORGANICAS,
            METRICAS_ORGANICAS,
            METRICAS_PAUTA,
        )
        return {str(f["metrica_codigo"]): (float(f["suma"]), int(f["dias"])) for f in filas}

    async def ultima_publicacion(self, cliente_id: int) -> datetime | None:
        v = await self._pool.fetchval(
            "SELECT max(p.publicado_en) FROM dim_publicacion p "
            "JOIN cuentas_conectadas c ON c.id = p.cuenta_id WHERE c.cliente_id = $1 AND c.activo",
            cliente_id,
        )
        return v  # type: ignore[no-any-return]

    async def alertas_operativas_abiertas(self, cliente_id: int) -> int:
        v = await self._pool.fetchval(
            """
            SELECT count(*) FROM alertas a
            LEFT   JOIN cuentas_conectadas c ON c.id = a.cuenta_id
            WHERE  a.tipo = 'operativa' AND NOT a.resuelta
              AND  (c.cliente_id = $1 OR (a.cuenta_id IS NULL
                                          AND a.detalle->>'cliente_id' = $1::text))
            """,
            cliente_id,
        )
        return int(v)

    async def usuarios_cliente(self, cliente_id: int) -> int:
        v = await self._pool.fetchval(
            "SELECT count(*) FROM usuarios WHERE cliente_id = $1 AND rol = 'cliente' AND activo",
            cliente_id,
        )
        return int(v)

    async def ultima_visita_cliente(self, cliente_id: int) -> datetime | None:
        """Última visita al reporte que no sea de alguien del equipo de Geeks."""
        v = await self._pool.fetchval(
            """
            SELECT max(v.visto_en) FROM reporte_visitas v
            JOIN   reporte_instancias i ON i.id = v.instancia_id
            WHERE  i.cliente_id = $1
              AND  NOT EXISTS (SELECT 1 FROM usuarios u
                               WHERE u.email = v.usuario_email AND u.rol = 'equipo')
            """,
            cliente_id,
        )
        return v  # type: ignore[no-any-return]

    async def puntajes_de_semana(self, semana: date) -> dict[int, int]:
        filas = await self._pool.fetch(
            "SELECT cliente_id, puntaje FROM riesgo_semanal WHERE semana = $1", semana
        )
        return {int(f["cliente_id"]): int(f["puntaje"]) for f in filas}

    async def guardar(
        self, cliente_id: int, semana: date, puntaje: int, nivel: str, senales: list[dict[str, Any]]
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO riesgo_semanal (cliente_id, semana, puntaje, nivel, senales)
            VALUES ($1, $2, $3, $4, $5::jsonb)
            ON CONFLICT (cliente_id, semana) DO UPDATE
               SET puntaje = EXCLUDED.puntaje, nivel = EXCLUDED.nivel,
                   senales = EXCLUDED.senales, creado_en = NOW()
            """,
            cliente_id,
            semana,
            puntaje,
            nivel,
            json.dumps(senales),
        )
