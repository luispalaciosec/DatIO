"""SQL del Genoma. Todo filtra por cliente_id; las redes del piloto están en REDES."""

import json
from datetime import date
from typing import Any

import asyncpg

from api.genoma.atributos import ATRIBUTOS_IA, Etiquetas
from api.genoma.calculo import Hallazgo

REDES = ["meta_ig", "tiktok"]  # Facebook y LinkedIn quedan fuera del piloto (ver diseño)
DIAS_HISTORIA = 180
MIN_REVISADAS = 30


def _json(valor: Any) -> Any:
    return json.loads(valor) if isinstance(valor, str) else valor


class RepositorioGenoma:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ---- marcas ---------------------------------------------------------------------

    async def marcas_activas(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            "SELECT c.id, c.nombre FROM genoma_marcas g JOIN clientes c ON c.id = g.cliente_id "
            "WHERE g.activo AND c.activo ORDER BY c.nombre"
        )
        return [dict(f) for f in filas]

    async def existe_cliente(self, cliente_id: int) -> bool:
        return bool(
            await self._pool.fetchval("SELECT TRUE FROM clientes WHERE id = $1", cliente_id)
        )

    async def configurar(
        self, cliente_id: int, activo: bool | None = None, visible_cliente: bool | None = None
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO genoma_marcas (cliente_id, activo, visible_cliente)
            VALUES ($1, COALESCE($2, TRUE), COALESCE($3, FALSE))
            ON CONFLICT (cliente_id) DO UPDATE SET
                activo          = COALESCE($2, genoma_marcas.activo),
                visible_cliente = COALESCE($3, genoma_marcas.visible_cliente)
            """,
            cliente_id,
            activo,
            visible_cliente,
        )

    async def puede_ver(self, cliente_id: int, es_equipo: bool) -> bool:
        """El equipo ve toda marca activa. El cliente (y el PDF, que es lo que recibe) solo si
        está marcada como visible y hay un informe calculado con la revisión completa."""
        return bool(
            await self._pool.fetchval(
                """
                SELECT TRUE FROM genoma_marcas g
                WHERE  g.cliente_id = $1 AND g.activo
                  AND  ($2 OR (g.visible_cliente AND EXISTS (
                           SELECT 1 FROM genoma_informes i
                           WHERE i.cliente_id = $1 AND i.con_revision)))
                """,
                cliente_id,
                es_equipo,
            )
        )

    async def resumen(self) -> list[dict[str, Any]]:
        """Una fila por marca con cuentas de las redes del piloto, para el admin."""
        filas = await self._pool.fetch(
            """
            SELECT c.id, c.nombre, COALESCE(g.activo, FALSE) AS activo,
                   COALESCE(g.visible_cliente, FALSE) AS visible_cliente,
                   count(p.id) AS publicaciones, count(a.publicacion_id) AS clasificadas,
                   count(a.revisado_en) AS revisadas,
                   (SELECT max(i.generado_en) FROM genoma_informes i
                     WHERE i.cliente_id = c.id) AS informe_en
            FROM   clientes c
            JOIN   cuentas_conectadas cu ON cu.cliente_id = c.id AND cu.activo
                                        AND cu.plataforma = ANY($1::text[])
            LEFT   JOIN genoma_marcas g ON g.cliente_id = c.id
            LEFT   JOIN dim_publicacion p ON p.cuenta_id = cu.id
                    AND p.publicado_en >= now() - make_interval(days => $2)
            LEFT   JOIN publicacion_atributos a ON a.publicacion_id = p.id
            WHERE  c.activo
            GROUP  BY c.id, c.nombre, g.activo, g.visible_cliente
            ORDER  BY COALESCE(g.activo, FALSE) DESC, c.nombre
            """,
            REDES,
            DIAS_HISTORIA,
        )
        return [dict(f) for f in filas]

    # ---- clasificación --------------------------------------------------------------

    async def pendientes(self, cliente_id: int, hoy: date, limite: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT p.id, p.id_externo, p.caption, p.thumbnail_url, c.id AS cuenta_id,
                   c.plataforma, c.id_externo AS cuenta_externo, c.nombre_cuenta
            FROM   dim_publicacion p
            JOIN   cuentas_conectadas c ON c.id = p.cuenta_id
            LEFT   JOIN publicacion_atributos a ON a.publicacion_id = p.id
            WHERE  c.cliente_id = $1 AND c.activo AND c.plataforma = ANY($2::text[])
              AND  p.publicado_en >= $3::date - $4::int AND a.publicacion_id IS NULL
            ORDER  BY p.publicado_en DESC
            LIMIT  $5
            """,
            cliente_id,
            REDES,
            hoy,
            DIAS_HISTORIA,
            limite,
        )
        return [dict(f) for f in filas]

    async def actualizar_miniatura(self, publicacion_id: int, url: str) -> None:
        await self._pool.execute(
            "UPDATE dim_publicacion SET thumbnail_url = $2 WHERE id = $1", publicacion_id, url
        )

    async def guardar_etiquetas(
        self, publicacion_id: int, e: Etiquetas, largo_copy: int, modelo: str
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO publicacion_atributos
                   (publicacion_id, tema, tono, tiene_rostro, tiene_texto_img, tipo_cta,
                    largo_copy, modelo_version, etiqueta_ia)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
            ON CONFLICT (publicacion_id) DO NOTHING
            """,
            publicacion_id,
            e.tema,
            e.tono,
            e.tiene_rostro,
            e.tiene_texto_img,
            e.tipo_cta,
            largo_copy,
            modelo,
            e.model_dump_json(),
        )

    # ---- revisión a mano ------------------------------------------------------------

    async def siguiente_por_revisar(self, cliente_id: int) -> dict[str, Any] | None:
        """Orden pseudoaleatorio estable: la muestra no se carga hacia lo más reciente."""
        f = await self._pool.fetchrow(
            """
            SELECT p.id, p.id_externo, p.caption, p.thumbnail_url, p.permalink, p.tipo,
                   p.publicado_en, c.id AS cuenta_id, c.plataforma,
                   c.id_externo AS cuenta_externo, c.nombre_cuenta
            FROM   publicacion_atributos a
            JOIN   dim_publicacion p ON p.id = a.publicacion_id
            JOIN   cuentas_conectadas c ON c.id = p.cuenta_id
            WHERE  c.cliente_id = $1 AND c.activo AND a.etiqueta_ia IS NOT NULL
              AND  a.revisado_en IS NULL
            ORDER  BY md5(p.id::text) LIMIT 1
            """,
            cliente_id,
        )
        return dict(f) if f else None

    async def guardar_revision(
        self, cliente_id: int, publicacion_id: int, e: Etiquetas, email: str
    ) -> dict[str, Any] | None:
        """Guarda la etiqueta a mano y devuelve la de la IA. None si no es de esa marca."""
        f = await self._pool.fetchrow(
            """
            UPDATE publicacion_atributos a
            SET    tema = $3, tono = $4, tiene_rostro = $5, tiene_texto_img = $6, tipo_cta = $7,
                   revisado_por = $8, revisado_en = now()
            FROM   dim_publicacion p JOIN cuentas_conectadas c ON c.id = p.cuenta_id
            WHERE  a.publicacion_id = $2 AND p.id = a.publicacion_id AND c.cliente_id = $1
            RETURNING a.etiqueta_ia
            """,
            cliente_id,
            publicacion_id,
            e.tema,
            e.tono,
            e.tiene_rostro,
            e.tiene_texto_img,
            e.tipo_cta,
            email,
        )
        return {"ia": _json(f["etiqueta_ia"])} if f else None

    async def acuerdos(self, cliente_id: int) -> tuple[int, dict[str, float]]:
        """(revisadas, proporción de acuerdo entre la IA y la persona por atributo)."""
        filas = await self._pool.fetch(
            """
            SELECT a.tema, a.tono, a.tiene_rostro, a.tiene_texto_img, a.tipo_cta, a.etiqueta_ia
            FROM   publicacion_atributos a
            JOIN   dim_publicacion p ON p.id = a.publicacion_id
            JOIN   cuentas_conectadas c ON c.id = p.cuenta_id
            WHERE  c.cliente_id = $1 AND a.revisado_en IS NOT NULL AND a.etiqueta_ia IS NOT NULL
            """,
            cliente_id,
        )
        if not filas:
            return 0, {}
        ia = [_json(f["etiqueta_ia"]) for f in filas]
        return len(filas), {
            k: sum(f[k] == e.get(k) for f, e in zip(filas, ia, strict=True)) / len(filas)
            for k in ATRIBUTOS_IA
        }

    # ---- cálculo e informe ----------------------------------------------------------

    async def publicaciones(self, cliente_id: int, hoy: date) -> list[dict[str, Any]]:
        """Publicaciones de la ventana con sus interacciones más recientes y su etiqueta."""
        filas = await self._pool.fetch(
            """
            SELECT p.id, c.plataforma, COALESCE(p.tipo, 'otro') AS formato, p.publicado_en,
                   p.caption, u.valor AS interacciones, a.publicacion_id IS NOT NULL AS clasificada,
                   a.tema, a.tono, a.tiene_rostro, a.tiene_texto_img, a.tipo_cta
            FROM   dim_publicacion p
            JOIN   cuentas_conectadas c ON c.id = p.cuenta_id
            JOIN   LATERAL (SELECT f.valor FROM fct_publicacion_diaria f
                            WHERE f.publicacion_id = p.id AND f.metrica_codigo = 'interacciones'
                            ORDER BY f.fecha_snapshot DESC LIMIT 1) u ON TRUE
            LEFT   JOIN publicacion_atributos a ON a.publicacion_id = p.id
            WHERE  c.cliente_id = $1 AND c.activo AND c.plataforma = ANY($2::text[])
              AND  p.publicado_en >= $3::date - $4::int AND p.publicado_en < $3::date + 1
            """,
            cliente_id,
            REDES,
            hoy,
            DIAS_HISTORIA,
        )
        return [dict(f) for f in filas]

    async def claves_mes(self, cliente_id: int, mes: date) -> set[tuple[str, str, str, str]]:
        filas = await self._pool.fetch(
            "SELECT plataforma, atributo, valor, direccion FROM genoma_hallazgos "
            "WHERE cliente_id = $1 AND mes = $2",
            cliente_id,
            mes,
        )
        return {(f["plataforma"], f["atributo"], f["valor"], f["direccion"]) for f in filas}

    async def tiene_informe(self, cliente_id: int, mes: date) -> bool:
        return bool(
            await self._pool.fetchval(
                "SELECT TRUE FROM genoma_informes WHERE cliente_id = $1 AND mes = $2",
                cliente_id,
                mes,
            )
        )

    async def guardar_informe(
        self,
        cliente_id: int,
        mes: date,
        hallazgos: list[tuple[Hallazgo, str, int | None, str | None]],
        ideas: list[str],
        fuente: str,
        con_revision: bool,
        analizadas: int,
    ) -> None:
        """Reemplaza el informe del mes. hallazgos: (hallazgo, estado, orden, texto)."""
        async with self._pool.acquire() as con, con.transaction():
            await con.execute(
                "DELETE FROM genoma_informes WHERE cliente_id = $1 AND mes = $2", cliente_id, mes
            )
            await con.execute(
                "INSERT INTO genoma_informes (cliente_id, mes, ideas, fuente, con_revision, "
                "analizadas) VALUES ($1, $2, $3::jsonb, $4, $5, $6)",
                cliente_id,
                mes,
                json.dumps(ideas),
                fuente,
                con_revision,
                analizadas,
            )
            await con.executemany(
                """
                INSERT INTO genoma_hallazgos
                       (cliente_id, mes, plataforma, atributo, valor, direccion, veces, ic_inf,
                        ic_sup, n_con, n_sin, estado, publicaciones, orden, texto)
                VALUES ($1, $2, $3, $4, $5, $6, $7::float8, $8::float8, $9::float8, $10, $11,
                        $12, $13, $14, $15)
                """,
                [
                    (
                        cliente_id,
                        mes,
                        h.plataforma,
                        h.atributo,
                        h.valor,
                        h.direccion,
                        h.veces,
                        h.ic_inf,
                        h.ic_sup,
                        h.n_con,
                        h.n_sin,
                        estado,
                        list(h.publicaciones),
                        orden,
                        texto,
                    )
                    for h, estado, orden, texto in hallazgos
                ],
            )

    async def informe(
        self, cliente_id: int, hasta_mes: date, solo_revisado: bool = False
    ) -> dict[str, Any] | None:
        """El informe más reciente hasta ese mes, con las publicaciones de cada hallazgo."""
        f = await self._pool.fetchrow(
            "SELECT mes, ideas, fuente, con_revision, analizadas, generado_en "
            "FROM genoma_informes WHERE cliente_id = $1 AND mes <= $2 "
            "AND (con_revision OR NOT $3) ORDER BY mes DESC LIMIT 1",
            cliente_id,
            hasta_mes,
            solo_revisado,
        )
        if f is None:
            return None
        filas = await self._pool.fetch(
            """
            SELECT h.plataforma, h.direccion, h.estado, h.texto,
                   COALESCE(jsonb_agg(jsonb_build_object(
                       'id', p.id, 'permalink', p.permalink, 'tipo', p.tipo,
                       'publicado_en', p.publicado_en,
                       'caption', CASE WHEN length(p.caption) > 90
                           THEN regexp_replace(left(p.caption, 90),
                                               '[[:space:]]+[^[:space:]]*$', '') || '…'
                           ELSE p.caption END,
                       'interacciones', u.valor) ORDER BY x.n)
                       FILTER (WHERE p.id IS NOT NULL), '[]'::jsonb) AS publicaciones
            FROM   genoma_hallazgos h
            CROSS  JOIN LATERAL unnest(h.publicaciones) WITH ORDINALITY AS x(id, n)
            LEFT   JOIN dim_publicacion p ON p.id = x.id
            LEFT   JOIN LATERAL (SELECT f.valor FROM fct_publicacion_diaria f
                            WHERE f.publicacion_id = p.id AND f.metrica_codigo = 'interacciones'
                            ORDER BY f.fecha_snapshot DESC LIMIT 1) u ON TRUE
            WHERE  h.cliente_id = $1 AND h.mes = $2 AND h.texto IS NOT NULL
            GROUP  BY h.plataforma, h.atributo, h.valor, h.direccion, h.estado, h.texto, h.orden
            ORDER  BY h.orden
            """,
            cliente_id,
            f["mes"],
        )
        return {
            **dict(f),
            "ideas": _json(f["ideas"]),
            "hallazgos": [{**dict(h), "publicaciones": _json(h["publicaciones"])} for h in filas],
        }
