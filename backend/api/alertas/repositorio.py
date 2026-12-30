"""SQL de alertas (PT-14). Lectura de series, detección de condiciones operativas y persistencia."""

import json
from datetime import date, datetime, timedelta
from typing import Any

import asyncpg

from api.etl.radar_estado import MAX_FALLOS, MOTIVOS_SERVICIO, REDES_SIN_RADAR

METRICAS_VIGILADAS: dict[str, list[str]] = {
    "meta_ig": ["alcance", "impresiones", "interacciones", "seguidores"],
    "meta_fb": ["interacciones", "visualizaciones_pagina", "seguidores"],
    "linkedin": ["impresiones", "interacciones", "seguidores"],
    "tiktok": ["impresiones", "interacciones", "seguidores"],
    "youtube": ["impresiones", "seguidores"],
    "ga4": ["sesiones", "conversiones_web"],
    "gsc": ["clics_busqueda", "impresiones_busqueda"],
    "meta_ads": ["inversion", "impresiones_pauta", "clics_pauta"],
}
REDES_CON_PUBLICACIONES = ("meta_ig", "meta_fb", "linkedin", "tiktok")


class RepositorioAlertas:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def cuentas_vigiladas(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT c.id, c.cliente_id, cl.nombre AS cliente, cl.slug, c.plataforma,
                   c.nombre_cuenta, c.token_expira_en, c.creado_en
            FROM   cuentas_conectadas c JOIN clientes cl ON cl.id = c.cliente_id
            WHERE  c.activo AND cl.activo
            ORDER  BY cl.nombre, c.plataforma
            """
        )
        return [dict(f) for f in filas]

    async def series(
        self, cuenta_id: int, codigos: list[str], desde: date, hasta: date
    ) -> dict[str, dict[date, float]]:
        filas = await self._pool.fetch(
            """
            SELECT metrica_codigo, fecha, valor FROM v_metrica_actual
            WHERE  cuenta_id = $1 AND metrica_codigo = ANY($2::text[])
              AND  fecha BETWEEN $3 AND $4 AND estado = 'consolidado'
            """,
            cuenta_id,
            codigos,
            desde,
            hasta,
        )
        salida: dict[str, dict[date, float]] = {}
        for f in filas:
            salida.setdefault(str(f["metrica_codigo"]), {})[f["fecha"]] = float(f["valor"])
        return salida

    async def agregaciones(self, codigos: list[str]) -> dict[str, str]:
        filas = await self._pool.fetch(
            "SELECT codigo, agregacion FROM dim_metrica WHERE codigo = ANY($1::text[])", codigos
        )
        return {str(f["codigo"]): str(f["agregacion"]) for f in filas}

    async def jobs_con_error(self, desde: datetime) -> list[dict[str, Any]]:
        """Último job fallido por cuenta y conector desde `desde`."""
        filas = await self._pool.fetch(
            """
            SELECT DISTINCT ON (cuenta_id, conector) cuenta_id, conector, error_detalle, iniciado_en
            FROM   jobs_ejecucion
            WHERE  estado = 'error' AND cuenta_id IS NOT NULL AND iniciado_en >= $1
            ORDER  BY cuenta_id, conector, iniciado_en DESC
            """,
            desde,
        )
        return [dict(f) for f in filas]

    async def ultima_publicacion(self, cuenta_id: int) -> datetime | None:
        v = await self._pool.fetchval(
            "SELECT max(publicado_en) FROM dim_publicacion WHERE cuenta_id = $1", cuenta_id
        )
        return v  # type: ignore[no-any-return]

    async def existe_abierta(self, cuenta_id: int | None, tipo: str, clave: str, dias: int) -> bool:
        v = await self._pool.fetchval(
            """
            SELECT 1 FROM alertas
            WHERE  cuenta_id IS NOT DISTINCT FROM $1 AND tipo = $2 AND detalle->>'clave' = $3
              AND  NOT resuelta AND creada_en >= now() - ($4::int || ' days')::interval
            LIMIT  1
            """,
            cuenta_id,
            tipo,
            clave,
            dias,
        )
        return v is not None

    async def crear(
        self, cuenta_id: int | None, tipo: str, severidad: str, titulo: str, detalle: dict[str, Any]
    ) -> int:
        v = await self._pool.fetchval(
            "INSERT INTO alertas (cuenta_id, tipo, severidad, titulo, detalle) "
            "VALUES ($1, $2, $3, $4, $5::jsonb) RETURNING id",
            cuenta_id,
            tipo,
            severidad,
            titulo,
            json.dumps(detalle, default=str),
        )
        return int(v)

    async def listar(self, solo_abiertas: bool = True, limite: int = 100) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT a.id, a.cuenta_id, a.tipo, a.severidad, a.titulo, a.detalle, a.resuelta,
                   a.creada_en, c.plataforma, c.nombre_cuenta, cl.nombre AS cliente,
                   cl.id AS cliente_id
            FROM   alertas a
            LEFT   JOIN cuentas_conectadas c ON c.id = a.cuenta_id
            LEFT   JOIN clientes cl ON cl.id = COALESCE(c.cliente_id, a.cliente_id)
            WHERE  ($1::bool IS FALSE OR NOT a.resuelta)
            ORDER  BY a.resuelta,
                     CASE a.severidad WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END,
                     a.creada_en DESC
            LIMIT  $2
            """,
            solo_abiertas,
            limite,
        )
        salida = []
        for f in filas:
            d = dict(f)
            if isinstance(d["detalle"], str):
                d["detalle"] = json.loads(d["detalle"])
            salida.append(d)
        return salida

    async def listar_de_cliente(
        self, cliente_id: int, incluir_resueltas: bool, limite: int, antes_de: int | None
    ) -> list[dict[str, Any]]:
        """Alertas de un cliente o de sus cuentas, sin el detalle técnico."""
        filas = await self._pool.fetch(
            """
            SELECT a.id, a.tipo, a.severidad, a.titulo, c.plataforma AS red, a.creada_en,
                   a.resuelta
            FROM   alertas a LEFT JOIN cuentas_conectadas c ON c.id = a.cuenta_id
            WHERE  COALESCE(c.cliente_id, a.cliente_id) = $1 AND ($2 OR NOT a.resuelta)
              AND  ($4::bigint IS NULL OR a.id < $4)
            ORDER  BY a.id DESC
            LIMIT  $3
            """,
            cliente_id,
            incluir_resueltas,
            limite,
            antes_de,
        )
        return [dict(f) for f in filas]

    async def existe_abierta_cualquiera(self, cuenta_id: int | None, tipo: str, clave: str) -> bool:
        v = await self._pool.fetchval(
            "SELECT 1 FROM alertas WHERE cuenta_id IS NOT DISTINCT FROM $1 AND tipo = $2 "
            "AND detalle->>'clave' = $3 AND NOT resuelta LIMIT 1",
            cuenta_id,
            tipo,
            clave,
        )
        return v is not None

    async def cerrar_operativas_no_vigentes(self, vigentes: set[tuple[int | None, str]]) -> int:
        """Resuelve las alertas operativas abiertas cuya condición ya no se cumple hoy."""
        filas = await self._pool.fetch(
            "SELECT id, cuenta_id, detalle->>'clave' AS clave FROM alertas "
            "WHERE tipo = 'operativa' AND NOT resuelta"
        )
        cerrar = [int(f["id"]) for f in filas if (f["cuenta_id"], f["clave"]) not in vigentes]
        if cerrar:
            await self._pool.execute(
                "UPDATE alertas SET resuelta = TRUE WHERE id = ANY($1::bigint[])", cerrar
            )
        return len(cerrar)

    async def cerrar_anomalias_normalizadas(
        self, normalizadas: set[tuple[int, str]], dias: int
    ) -> int:
        """Resuelve anomalías y oportunidades con N días o más cuya métrica ya es normal."""
        if not normalizadas:
            return 0
        pares = sorted(normalizadas)
        estado = await self._pool.execute(
            "UPDATE alertas a SET resuelta = TRUE "
            "FROM unnest($1::bigint[], $2::text[]) AS n(cuenta_id, clave) "
            "WHERE NOT a.resuelta AND a.tipo IN ('anomalia', 'oportunidad') "
            "AND a.cuenta_id = n.cuenta_id AND a.detalle->>'clave' = n.clave "
            "AND a.creada_en <= now() - make_interval(days => $3)",
            [c for c, _ in pares],
            [k for _, k in pares],
            dias,
        )
        return int(estado.split()[-1])

    async def cerrar_anomalias_vencidas(self, dias: int) -> int:
        """Resuelve anomalías y oportunidades abiertas creadas hace más de N días."""
        estado = await self._pool.execute(
            "UPDATE alertas SET resuelta = TRUE "
            "WHERE NOT resuelta AND tipo IN ('anomalia', 'oportunidad') "
            "AND creada_en < now() - make_interval(days => $1)",
            dias,
        )
        return int(estado.split()[-1])

    async def cuentas_sin_datos_recientes(self, dias: int) -> list[dict[str, Any]]:
        """Cuentas activas cuya última fila es de hace más de N días, o que nunca trajeron datos
        pese a llevar más de N días conectadas."""
        filas = await self._pool.fetch(
            """
            SELECT c.id, c.cliente_id, cl.nombre AS cliente, cl.slug, c.plataforma,
                   c.nombre_cuenta, c.token_expira_en, c.creado_en, x.ultima
            FROM   cuentas_conectadas c
            JOIN   clientes cl ON cl.id = c.cliente_id
            LEFT   JOIN LATERAL (SELECT max(fecha) AS ultima FROM fct_metrica_diaria f
                                 WHERE f.cuenta_id = c.id) x ON TRUE
            WHERE  c.activo AND cl.activo
              AND  (x.ultima < current_date - $1::int
                    OR (x.ultima IS NULL AND c.creado_en < now() - ($1::int || ' days')::interval))
            ORDER  BY cl.nombre, c.plataforma
            """,
            dias,
        )
        return [dict(f) for f in filas]

    async def registrar_visita(
        self, instancia_id: int, usuario_email: str | None, pagina_slug: str | None
    ) -> None:
        await self._pool.execute(
            "INSERT INTO reporte_visitas (instancia_id, usuario_email, pagina_slug) "
            "VALUES ($1, $2, $3)",
            instancia_id,
            usuario_email,
            pagina_slug,
        )

    async def resolver(self, alerta_id: int, resuelta: bool = True) -> bool:
        r = await self._pool.execute(
            "UPDATE alertas SET resuelta = $2 WHERE id = $1", alerta_id, resuelta
        )
        return r.endswith("1")

    async def radar_atrasado(self, dias: int) -> list[dict[str, Any]]:
        """Clientes activos con competidores cuyo último snapshot del radar tiene más de N días
        (o nunca se capturó). El radar es semanal: más de 10 días es que no está corriendo."""
        filas = await self._pool.fetch(
            """
            SELECT c.id AS cliente_id, c.nombre AS cliente, count(DISTINCT k.id) AS competidores,
                   max(s.fecha_snapshot) AS ultimo
            FROM   clientes c
            JOIN   cliente_competidores k ON k.cliente_id = c.id
            LEFT   JOIN fct_competidor_snapshot s ON s.competidor_id = k.id
            WHERE  c.activo AND k.fallos < $2 AND NOT (k.plataforma = ANY($3::text[]))
            GROUP  BY c.id
            HAVING max(s.fecha_snapshot) IS NULL
                OR max(s.fecha_snapshot) < current_date - $1::int
            """,
            dias,
            MAX_FALLOS,
            list(REDES_SIN_RADAR),
        )
        return [dict(f) for f in filas]

    async def radar_perfiles_pausados(self) -> list[dict[str, Any]]:
        """Perfiles de la competencia que el radar dejó de consultar: hay que corregirlos."""
        filas = await self._pool.fetch(
            """
            SELECT k.id, k.cliente_id, c.nombre AS cliente, k.plataforma, k.nombre, k.handle,
                   k.fallo_motivo AS motivo
            FROM   cliente_competidores k JOIN clientes c ON c.id = k.cliente_id
            WHERE  c.activo AND k.fallos >= $1
            ORDER  BY k.cliente_id, k.id
            """,
            MAX_FALLOS,
        )
        return [dict(f) for f in filas]

    async def radar_sin_servicio(self) -> list[dict[str, Any]]:
        """Clientes cuya última captura falló por Apify, no por el perfil."""
        filas = await self._pool.fetch(
            """
            SELECT k.cliente_id, c.nombre AS cliente, count(*) AS competidores,
                   bool_or(k.fallo_motivo = 'sin_credito') AS sin_credito
            FROM   cliente_competidores k JOIN clientes c ON c.id = k.cliente_id
            WHERE  c.activo AND k.fallos < $1 AND k.fallo_motivo = ANY($2::text[])
            GROUP  BY k.cliente_id, c.nombre ORDER BY k.cliente_id
            """,
            MAX_FALLOS,
            list(MOTIVOS_SERVICIO),
        )
        return [dict(f) for f in filas]

    async def correos_equipo(self) -> list[str]:
        filas = await self._pool.fetch(
            "SELECT email FROM usuarios WHERE rol = 'equipo' AND activo ORDER BY email"
        )
        return [str(f["email"]) for f in filas]

    def ayer(self, hoy: date) -> date:
        return hoy - timedelta(days=1)
