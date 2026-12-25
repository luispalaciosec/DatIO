"""SQL de comentarios. Lo que ve una persona siempre filtra por cliente_id."""

import json
from datetime import date, datetime
from typing import Any

import asyncpg

from api.comentarios.etiquetas import CAMPOS, SENTIMIENTOS, Etiquetas

REDES = ["meta_ig", "meta_fb"]
DIAS_LECTURA = 180
DIAS_PENDIENTES = 30
MIN_REVISADOS = 50
ACUERDO_MINIMO = 0.8
MIN_COMENTARIOS = 20

_DESDE = """
    FROM   comentarios m
    JOIN   dim_publicacion p ON p.id = m.publicacion_id
    JOIN   cuentas_conectadas c ON c.id = p.cuenta_id
"""
_FICHA = """
    m.id, m.texto, m.publicado_en, c.plataforma, p.permalink, left(p.caption, 160) AS publicacion
"""
_PENDIENTE = """
    c.cliente_id = $1 AND c.activo AND m.requiere_respuesta AND m.tema <> 'spam'
    AND NOT m.respondido AND m.atendido_en IS NULL
    AND m.publicado_en >= now() - make_interval(days => $2)
"""


def _json(valor: Any) -> Any:
    return json.loads(valor) if isinstance(valor, str) else valor


class RepositorioComentarios:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ---- marcas ---------------------------------------------------------------------

    async def marcas_activas(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            "SELECT c.id, c.nombre FROM comentarios_marcas g JOIN clientes c ON c.id=g.cliente_id "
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
            INSERT INTO comentarios_marcas (cliente_id, activo, visible_cliente)
            VALUES ($1, COALESCE($2, TRUE), COALESCE($3, FALSE))
            ON CONFLICT (cliente_id) DO UPDATE SET
                activo          = COALESCE($2, comentarios_marcas.activo),
                visible_cliente = COALESCE($3, comentarios_marcas.visible_cliente)
            """,
            cliente_id,
            activo,
            visible_cliente,
        )

    async def puede_ver(self, cliente_id: int, es_equipo: bool) -> bool:
        return bool(
            await self._pool.fetchval(
                "SELECT TRUE FROM comentarios_marcas "
                "WHERE cliente_id = $1 AND activo AND ($2 OR visible_cliente)",
                cliente_id,
                es_equipo,
            )
        )

    async def resumen(self) -> list[dict[str, Any]]:
        """Una fila por marca con Facebook o Instagram, para el admin."""
        filas = await self._pool.fetch(
            """
            SELECT cl.id, cl.nombre, COALESCE(g.activo, FALSE) AS activo,
                   COALESCE(g.visible_cliente, FALSE) AS visible_cliente,
                   count(m.id) AS comentarios, count(m.sentimiento) AS clasificados,
                   count(*) FILTER (WHERE m.revision_ciega) AS revisados,
                   count(*) FILTER (WHERE m.requiere_respuesta AND m.tema <> 'spam'
                       AND NOT m.respondido AND m.atendido_en IS NULL
                       AND m.publicado_en >= now() - make_interval(days => $2)) AS pendientes
            FROM   clientes cl
            JOIN   cuentas_conectadas c ON c.cliente_id = cl.id AND c.activo
                                       AND c.plataforma = ANY($1::text[])
            LEFT   JOIN comentarios_marcas g ON g.cliente_id = cl.id
            LEFT   JOIN dim_publicacion p ON p.cuenta_id = c.id
            LEFT   JOIN comentarios m ON m.publicacion_id = p.id
            WHERE  cl.activo
            GROUP  BY cl.id, cl.nombre, g.activo, g.visible_cliente
            ORDER  BY COALESCE(g.activo, FALSE) DESC, cl.nombre
            """,
            REDES,
            DIAS_PENDIENTES,
        )
        return [dict(f) for f in filas]

    # ---- captura --------------------------------------------------------------------

    async def publicaciones_por_leer(self, cuenta_id: int, hoy: date) -> list[dict[str, Any]]:
        """Las que tienen comentarios en la red o guardados: estas últimas se releen para
        borrar lo que ya no exista."""
        filas = await self._pool.fetch(
            """
            SELECT p.id, p.id_externo
            FROM   dim_publicacion p
            LEFT   JOIN LATERAL (SELECT f.valor FROM fct_publicacion_diaria f
                                 WHERE f.publicacion_id = p.id AND f.metrica_codigo = 'comentarios'
                                 ORDER BY f.fecha_snapshot DESC LIMIT 1) u ON TRUE
            WHERE  p.cuenta_id = $1 AND p.publicado_en >= $2::date - $3::int
              AND  (u.valor > 0 OR EXISTS (SELECT 1 FROM comentarios m
                                           WHERE m.publicacion_id = p.id))
            ORDER  BY p.publicado_en DESC
            """,
            cuenta_id,
            hoy,
            DIAS_LECTURA,
        )
        return [dict(f) for f in filas]

    async def reemplazar(
        self, publicacion_id: int, comentarios: list[tuple[str, datetime, str, bool]]
    ) -> None:
        """Deja los comentarios de la publicación como están en la red. Uno editado se vuelve a
        clasificar, salvo que lo haya etiquetado una persona."""
        async with self._pool.acquire() as con, con.transaction():
            await con.execute(
                "DELETE FROM comentarios WHERE publicacion_id = $1 "
                "AND id_externo <> ALL($2::text[])",
                publicacion_id,
                [c[0] for c in comentarios],
            )
            await con.executemany(
                """
                INSERT INTO comentarios
                       (publicacion_id, id_externo, publicado_en, texto, respondido)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (publicacion_id, id_externo) DO UPDATE SET
                    texto = EXCLUDED.texto,
                    respondido = EXCLUDED.respondido,
                    sentimiento = CASE WHEN comentarios.texto = EXCLUDED.texto
                                         OR comentarios.revisado_en IS NOT NULL
                                       THEN comentarios.sentimiento END
                """,
                [(publicacion_id, *c) for c in comentarios],
            )

    # ---- clasificación --------------------------------------------------------------

    async def sin_clasificar(self, cliente_id: int, limite: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            f"SELECT m.id, m.texto, p.caption {_DESDE} "
            "WHERE c.cliente_id = $1 AND c.activo AND m.sentimiento IS NULL "
            "ORDER BY m.publicado_en DESC LIMIT $2",
            cliente_id,
            limite,
        )
        return [dict(f) for f in filas]

    async def guardar_etiquetas(self, comentario_id: int, e: Etiquetas, modelo: str) -> None:
        await self._pool.execute(
            "UPDATE comentarios SET sentimiento = $2, tema = $3, requiere_respuesta = $4, "
            "etiqueta_ia = $5::jsonb, modelo_version = $6 "
            "WHERE id = $1 AND sentimiento IS NULL",
            comentario_id,
            e.sentimiento,
            e.tema,
            e.requiere_respuesta,
            e.model_dump_json(),
            modelo,
        )

    # ---- avisos ---------------------------------------------------------------------

    async def dias_con_negativos(
        self, desde: date, hasta: date, zona: str, minimo: int
    ) -> list[dict[str, Any]]:
        """Días con `minimo` negativos o más por marca. La cuenta es la que más acumuló."""
        filas = await self._pool.fetch(
            f"""
            SELECT cl.id AS cliente_id, cl.nombre, (m.publicado_en AT TIME ZONE $3)::date AS dia,
                   count(*) AS n, mode() WITHIN GROUP (ORDER BY c.id) AS cuenta_id
            {_DESDE}
            JOIN   clientes cl ON cl.id = c.cliente_id AND cl.activo
            JOIN   comentarios_marcas g ON g.cliente_id = cl.id AND g.activo
            WHERE  c.activo AND m.sentimiento = 'negativo' AND m.tema <> 'spam'
              AND  (m.publicado_en AT TIME ZONE $3)::date BETWEEN $1 AND $2
            GROUP  BY cl.id, cl.nombre, dia HAVING count(*) >= $4
            ORDER  BY cl.nombre, dia
            """,
            desde,
            hasta,
            zona,
            minimo,
        )
        return [dict(f) for f in filas]

    async def ya_avisado(self, clave: str) -> bool:
        """También cuenta los resueltos: cerrar un aviso no hace que se repita."""
        return bool(
            await self._pool.fetchval(
                "SELECT TRUE FROM alertas WHERE tipo = 'comentarios' "
                "AND detalle->>'clave' = $1 LIMIT 1",
                clave,
            )
        )

    # ---- trabajo del equipo ---------------------------------------------------------

    async def pendientes(self, cliente_id: int, limite: int = 100) -> tuple[int, list[Any]]:
        total = await self._pool.fetchval(
            f"SELECT count(*) {_DESDE} WHERE {_PENDIENTE}", cliente_id, DIAS_PENDIENTES
        )
        filas = await self._pool.fetch(
            f"SELECT {_FICHA}, m.sentimiento, m.tema, m.requiere_respuesta {_DESDE} "
            f"WHERE {_PENDIENTE} "
            "ORDER BY (m.sentimiento = 'negativo') DESC, m.publicado_en DESC LIMIT $3",
            cliente_id,
            DIAS_PENDIENTES,
            limite,
        )
        return int(total), [dict(f) for f in filas]

    async def atender(
        self, cliente_id: int, comentario_id: int, atendido: bool, email: str
    ) -> bool:
        r = await self._pool.execute(
            """
            UPDATE comentarios m
            SET    atendido_por = CASE WHEN $3 THEN $4 END,
                   atendido_en  = CASE WHEN $3 THEN now() END
            FROM   dim_publicacion p JOIN cuentas_conectadas c ON c.id = p.cuenta_id
            WHERE  m.id = $2 AND p.id = m.publicacion_id AND c.cliente_id = $1
            """,
            cliente_id,
            comentario_id,
            atendido,
            email,
        )
        return r != "UPDATE 0"

    async def siguiente_por_revisar(self, cliente_id: int) -> dict[str, Any] | None:
        """Orden pseudoaleatorio estable, sin la respuesta de la IA."""
        f = await self._pool.fetchrow(
            f"SELECT {_FICHA} {_DESDE} WHERE c.cliente_id = $1 AND c.activo "
            "AND m.etiqueta_ia IS NOT NULL AND m.sentimiento IS NOT NULL "
            "AND NOT m.revision_ciega ORDER BY md5(m.id::text) LIMIT 1",
            cliente_id,
        )
        return dict(f) if f else None

    async def guardar_revision(
        self, cliente_id: int, comentario_id: int, e: Etiquetas, email: str, ciega: bool
    ) -> dict[str, Any] | None:
        """Guarda la etiqueta a mano y devuelve la de la IA. None si no es de esa marca."""
        f = await self._pool.fetchrow(
            """
            UPDATE comentarios m
            SET    sentimiento = $3, tema = $4, requiere_respuesta = $5, revisado_por = $6,
                   revisado_en = now(),
                   revision_ciega = m.revision_ciega OR $7
            FROM   dim_publicacion p JOIN cuentas_conectadas c ON c.id = p.cuenta_id
            WHERE  m.id = $2 AND p.id = m.publicacion_id AND c.cliente_id = $1
            RETURNING m.etiqueta_ia
            """,
            cliente_id,
            comentario_id,
            e.sentimiento,
            e.tema,
            e.requiere_respuesta,
            email,
            ciega,
        )
        return {"ia": _json(f["etiqueta_ia"])} if f else None

    async def acuerdos(self, cliente_id: int) -> tuple[int, dict[str, float]]:
        """(revisados a ciegas, proporción de acuerdo con la IA por campo)."""
        filas = await self._pool.fetch(
            f"SELECT m.sentimiento, m.tema, m.requiere_respuesta, m.etiqueta_ia {_DESDE} "
            "WHERE c.cliente_id = $1 AND m.revision_ciega AND m.etiqueta_ia IS NOT NULL",
            cliente_id,
        )
        if not filas:
            return 0, {}
        ia = [_json(f["etiqueta_ia"]) for f in filas]
        return len(filas), {
            k: sum(f[k] == e.get(k) for f, e in zip(filas, ia, strict=True)) / len(filas)
            for k in CAMPOS
        }

    # ---- reporte --------------------------------------------------------------------

    async def informe(
        self, cliente_id: int, plataforma: str | None, desde: date, hasta: date, zona: str
    ) -> dict[str, Any]:
        """Conteos del período sin spam. Sin porcentajes ni ejemplos por debajo del mínimo."""
        filtro = f"""{_DESDE}
            WHERE  c.cliente_id = $1 AND c.activo AND c.plataforma = $2
              AND  (m.publicado_en AT TIME ZONE $5)::date BETWEEN $3 AND $4
              AND  m.sentimiento IS NOT NULL
        """
        args = (cliente_id, plataforma, desde, hasta, zona)
        filas = await self._pool.fetch(
            f"SELECT m.sentimiento, m.tema, count(*) AS n {filtro} GROUP BY 1, 2", *args
        )
        spam = sum(f["n"] for f in filas if f["tema"] == "spam")
        utiles = [f for f in filas if f["tema"] != "spam"]
        total = sum(f["n"] for f in utiles)
        salida: dict[str, Any] = {
            "total": total,
            "minimo": MIN_COMENTARIOS,
            "spam": spam,
            "sentimientos": [],
            "temas": [],
            "ejemplos": [],
        }
        if total < MIN_COMENTARIOS:
            return salida
        por_sentimiento = {
            s: sum(f["n"] for f in utiles if f["sentimiento"] == s) for s in SENTIMIENTOS
        }
        por_tema: dict[str, int] = {}
        for f in utiles:
            por_tema[f["tema"]] = por_tema.get(f["tema"], 0) + f["n"]
        salida["sentimientos"] = [
            {"sentimiento": s, "n": n, "porcentaje": round(n * 100 / total)}
            for s, n in por_sentimiento.items()
        ]
        salida["temas"] = [
            {"tema": t, "n": n} for t, n in sorted(por_tema.items(), key=lambda x: (-x[1], x[0]))
        ]
        ejemplos = await self._pool.fetch(
            "SELECT DISTINCT ON (m.sentimiento) m.sentimiento, "
            "CASE WHEN length(m.texto) > 240 THEN rtrim(left(m.texto, 240)) || '…' "
            "ELSE m.texto END AS texto, "
            f"(m.publicado_en AT TIME ZONE $5)::date AS publicado_en, p.permalink {filtro} "
            "AND m.tema NOT IN ('spam', 'otro') "
            "AND length(m.texto) >= 15 ORDER BY m.sentimiento, m.publicado_en DESC",
            *args,
        )
        orden = {s: i for i, s in enumerate(SENTIMIENTOS)}
        salida["ejemplos"] = sorted(
            (dict(e) for e in ejemplos), key=lambda e: orden[e["sentimiento"]]
        )
        return salida
