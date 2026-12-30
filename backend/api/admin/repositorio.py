"""SQL del módulo administrador. Todo el acceso a datos del admin vive aquí."""

import json
from typing import Any

import asyncpg

from api.etl.radar_estado import estado_radar

CAMPOS_TEMA = (
    "logo_url",
    "banner_url",
    "color_primario",
    "color_secundario",
    "color_acento",
    "fuente_titulos",
    "fuente_cuerpo",
    "modo_oscuro",
)


class CuentaDeOtroClienteError(Exception):
    """Una cuenta elegida al activar una conexión ya pertenece a otro cliente."""


class UsuarioDeOtroClienteError(Exception):
    """El correo ya es usuario de otro cliente o de otro rol."""


CAMPOS_CLIENTE = {"nombre", "sector", "activo", "asistente_visible"}


class RepositorioAdmin:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ---- clientes -----------------------------------------------------------

    async def clientes(self) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT c.id, c.nombre, c.slug, c.sector, c.activo, c.creado_en,
                   (SELECT count(*) FROM cuentas_conectadas x
                     WHERE x.cliente_id = c.id AND x.activo) AS cuentas,
                   (SELECT count(*) FROM usuarios u
                     WHERE u.cliente_id = c.id AND u.activo) AS usuarios,
                   (SELECT slug_publico FROM reporte_instancias i
                     WHERE i.cliente_id = c.id AND i.activa ORDER BY i.id LIMIT 1) AS slug_publico,
                   t.color_primario, t.logo_url
            FROM   clientes c LEFT JOIN cliente_tema t ON t.cliente_id = c.id
            ORDER  BY c.activo DESC, c.nombre
            """
        )
        return [dict(f) for f in filas]

    async def cliente(self, cliente_id: int) -> dict[str, Any] | None:
        f = await self._pool.fetchrow(
            "SELECT id, nombre, slug, sector, activo, asistente_visible, creado_en, "
            "crm_proveedor, crm_empresa_ref, "
            "crm_contacto_ref, crm_config, "
            "crm_credencial_cifrada IS NOT NULL AS crm_con_credencial "
            "FROM clientes WHERE id = $1",
            cliente_id,
        )
        if f is None:
            return None
        d = dict(f)
        if isinstance(d.get("crm_config"), str):
            d["crm_config"] = json.loads(d["crm_config"])
        return d

    async def crear_cliente(
        self, nombre: str, slug: str, sector: str | None, plantilla_id: int | None
    ) -> int:
        async with self._pool.acquire() as con, con.transaction():
            cliente_id = await con.fetchval(
                "INSERT INTO clientes (nombre, slug, sector) VALUES ($1, $2, $3) RETURNING id",
                nombre,
                slug,
                sector,
            )
            await con.execute("INSERT INTO cliente_tema (cliente_id) VALUES ($1)", cliente_id)
            if plantilla_id is None:
                plantilla_id = await con.fetchval(
                    "SELECT id FROM reporte_plantillas WHERE activa ORDER BY id LIMIT 1"
                )
            if plantilla_id is not None:
                await con.execute(
                    "INSERT INTO reporte_instancias (cliente_id, plantilla_id, nombre_publico, "
                    "slug_publico) VALUES ($1, $2, $3, $4)",
                    cliente_id,
                    plantilla_id,
                    f"{nombre} - RRSS",
                    slug,
                )
            return int(cliente_id)

    async def eliminar_cliente(self, cliente_id: int) -> dict[str, int]:
        """Borra el cliente y TODO lo suyo en una transacción: también raw_payloads. Es la
        eliminación que promete la política de privacidad al terminar la relación; el raw solo
        es append-only mientras el cliente existe.

        Lo que cuelga de clientes se va en cascada (usuarios, reporte e historial de envíos,
        tema, competidores y su radar, conexiones OAuth, narrativas, disparos CRM). Lo que
        cuelga de sus cuentas no tiene cascada y se borra antes, en orden. llm_uso conserva el
        costo con cliente_id NULL. Devuelve cuántas filas se borraron por tabla."""
        borradas: dict[str, int] = {}
        async with self._pool.acquire() as con, con.transaction():
            cuentas = [
                int(f["id"])
                for f in await con.fetch(
                    "SELECT id FROM cuentas_conectadas WHERE cliente_id = $1", cliente_id
                )
            ]
            borradas["alertas"] = int(
                (
                    await con.execute(
                        "DELETE FROM alertas WHERE cuenta_id = ANY($1::bigint[]) "
                        "OR (cuenta_id IS NULL AND detalle->>'cliente_id' = $2::text)",
                        cuentas,
                        str(cliente_id),
                    )
                ).split()[-1]
            )
            for tabla in (
                "disparos_crm",
                "fct_proyeccion",
                "jobs_ejecucion",
                "fct_metrica_diaria",
                "fct_metrica_dimension",
                "dim_publicacion",
                "raw_payloads",
            ):
                estado = await con.execute(
                    f"DELETE FROM {tabla} WHERE cuenta_id = ANY($1::bigint[])", cuentas
                )
                borradas[tabla] = int(estado.split()[-1])
            borradas["cuentas_conectadas"] = len(cuentas)
            estado = await con.execute("DELETE FROM clientes WHERE id = $1", cliente_id)
            borradas["clientes"] = int(estado.split()[-1])
        return borradas

    async def actualizar_cliente(self, cliente_id: int, cambios: dict[str, Any]) -> None:
        permitidos = {k: v for k, v in cambios.items() if k in CAMPOS_CLIENTE}
        if not permitidos:
            return
        asignaciones = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(permitidos))
        await self._pool.execute(
            f"UPDATE clientes SET {asignaciones} WHERE id = $1", cliente_id, *permitidos.values()
        )

    # ---- tema ---------------------------------------------------------------

    async def tema(self, cliente_id: int) -> dict[str, Any]:
        f = await self._pool.fetchrow(
            f"SELECT {', '.join(CAMPOS_TEMA)} FROM cliente_tema WHERE cliente_id = $1", cliente_id
        )
        if f is None:
            await self._pool.execute(
                "INSERT INTO cliente_tema (cliente_id) VALUES ($1) ON CONFLICT DO NOTHING",
                cliente_id,
            )
            return await self.tema(cliente_id)
        return dict(f)

    async def guardar_tema(self, cliente_id: int, cambios: dict[str, Any]) -> dict[str, Any]:
        permitidos = {k: v for k, v in cambios.items() if k in CAMPOS_TEMA}
        await self.tema(cliente_id)  # asegura la fila
        if permitidos:
            asignaciones = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(permitidos))
            await self._pool.execute(
                f"UPDATE cliente_tema SET {asignaciones} WHERE cliente_id = $1",
                cliente_id,
                *permitidos.values(),
            )
        return await self.tema(cliente_id)

    # ---- cuentas ------------------------------------------------------------

    async def cuentas(self, cliente_id: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT c.id, c.plataforma, p.nombre AS plataforma_nombre, c.id_externo,
                   c.nombre_cuenta, c.activo, c.creado_en,
                   c.credencial_cifrada IS NOT NULL AS tiene_credencial,
                   (SELECT max(iniciado_en) FROM jobs_ejecucion j
                     WHERE j.cuenta_id = c.id AND j.estado IN ('ok','parcial')) AS ultima_captura
            FROM   cuentas_conectadas c JOIN plataformas p ON p.codigo = c.plataforma
            WHERE  c.cliente_id = $1 ORDER BY c.plataforma, c.id
            """,
            cliente_id,
        )
        return [dict(f) for f in filas]

    async def crear_cuenta(
        self, cliente_id: int, plataforma: str, id_externo: str, nombre_cuenta: str | None
    ) -> int:
        cuenta_id = await self._pool.fetchval(
            "INSERT INTO cuentas_conectadas (cliente_id, plataforma, id_externo, nombre_cuenta) "
            "VALUES ($1, $2, $3, $4) RETURNING id",
            cliente_id,
            plataforma,
            id_externo,
            nombre_cuenta,
        )
        return int(cuenta_id)

    async def actualizar_cuenta(self, cuenta_id: int, cambios: dict[str, Any]) -> None:
        permitidos = {k: v for k, v in cambios.items() if k in {"nombre_cuenta", "activo"}}
        if not permitidos:
            return
        asignaciones = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(permitidos))
        await self._pool.execute(
            f"UPDATE cuentas_conectadas SET {asignaciones} WHERE id = $1",
            cuenta_id,
            *permitidos.values(),
        )

    async def guardar_credencial(self, cuenta_id: int, credencial: str, clave: str) -> None:
        await self._pool.execute(
            "UPDATE cuentas_conectadas SET credencial_cifrada = pgp_sym_encrypt($2, $3) "
            "WHERE id = $1",
            cuenta_id,
            credencial,
            clave,
        )

    async def cuenta_para_desconectar(self, cuenta_id: int, clave: str) -> dict[str, Any] | None:
        fila = await self._pool.fetchrow(
            "SELECT plataforma, CASE WHEN credencial_cifrada IS NULL THEN NULL "
            "ELSE pgp_sym_decrypt(credencial_cifrada, $2) END AS credencial "
            "FROM cuentas_conectadas WHERE id = $1",
            cuenta_id,
            clave,
        )
        return dict(fila) if fila else None

    async def desconectar_cuenta(self, cuenta_id: int) -> None:
        """Borra el token y pausa la cuenta. El histórico se conserva: al reconectar la misma
        cuenta (mismo id externo) se reactiva y vuelve a verse."""
        await self._pool.execute(
            "UPDATE cuentas_conectadas SET credencial_cifrada = NULL, token_expira_en = NULL, "
            "activo = FALSE WHERE id = $1",
            cuenta_id,
        )

    async def cuenta_cliente(self, cuenta_id: int) -> int | None:
        v = await self._pool.fetchval(
            "SELECT cliente_id FROM cuentas_conectadas WHERE id = $1", cuenta_id
        )
        return int(v) if v is not None else None

    # ---- usuarios -----------------------------------------------------------

    async def usuarios(self, cliente_id: int | None = None) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT u.email, u.rol, u.cliente_id, c.nombre AS cliente_nombre, u.activo, u.creado_en
            FROM   usuarios u LEFT JOIN clientes c ON c.id = u.cliente_id
            WHERE  ($1::bigint IS NULL OR u.cliente_id = $1)
            ORDER  BY u.rol, u.email
            """,
            cliente_id,
        )
        return [dict(f) for f in filas]

    async def guardar_usuario(self, email: str, rol: str, cliente_id: int | None) -> None:
        """Crea el usuario o lo reactiva si ya existe con el MISMO rol y cliente. Nunca cambia
        cliente_id ni rol de uno existente (N-1): eso lanza UsuarioDeOtroClienteError. Mover
        a alguien de cliente, si algún día hace falta, será una acción explícita aparte."""
        fila = await self._pool.fetchrow(
            """
            INSERT INTO usuarios (email, rol, cliente_id, activo) VALUES ($1, $2, $3, TRUE)
            ON CONFLICT (email) DO UPDATE SET activo = TRUE
             WHERE usuarios.rol = EXCLUDED.rol
               AND usuarios.cliente_id IS NOT DISTINCT FROM EXCLUDED.cliente_id
            RETURNING email
            """,
            email,
            rol,
            cliente_id,
        )
        if fila is None:
            raise UsuarioDeOtroClienteError()

    async def desactivar_usuario(self, email: str) -> None:
        await self._pool.execute("UPDATE usuarios SET activo = FALSE WHERE email = $1", email)

    # ---- catálogos y capturas ------------------------------------------------

    async def plataformas(self) -> list[dict[str, Any]]:
        return [dict(f) for f in await self._pool.fetch("SELECT codigo, nombre FROM plataformas")]

    async def plantillas(self) -> list[dict[str, Any]]:
        return [
            dict(f)
            for f in await self._pool.fetch(
                "SELECT id, nombre, descripcion FROM reporte_plantillas WHERE activa ORDER BY id"
            )
        ]

    async def jobs_recientes(self, limite: int = 50) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT j.id, j.conector, j.cuenta_id, cl.nombre AS cliente, c.nombre_cuenta,
                   j.estado, j.filas_escritas, j.error_detalle, j.iniciado_en, j.finalizado_en
            FROM   jobs_ejecucion j
            LEFT   JOIN cuentas_conectadas c ON c.id = j.cuenta_id
            LEFT   JOIN clientes cl ON cl.id = c.cliente_id
            ORDER  BY j.id DESC LIMIT $1
            """,
            limite,
        )
        return [dict(f) for f in filas]

    # ---- conexiones OAuth ---------------------------------------------------

    async def crear_conexion(
        self,
        cliente_id: int,
        proveedor: str,
        creado_por: str,
        credencial: str,
        clave: str,
        expira_en: Any,
        activos: list[dict[str, Any]],
    ) -> int:
        cid = await self._pool.fetchval(
            """
            INSERT INTO conexiones_oauth
                   (cliente_id, proveedor, creado_por, token_cifrado, token_expira_en, activos)
            VALUES ($1, $2, $3, pgp_sym_encrypt($4, $5), $6, $7::jsonb) RETURNING id
            """,
            cliente_id,
            proveedor,
            creado_por,
            credencial,
            clave,
            expira_en,
            json.dumps(activos),
        )
        return int(cid)

    async def conexion(self, conexion_id: int) -> dict[str, Any] | None:
        f = await self._pool.fetchrow(
            "SELECT id, cliente_id, proveedor, creado_por, activos, estado, creado_en, "
            "token_expira_en FROM conexiones_oauth WHERE id = $1",
            conexion_id,
        )
        if f is None:
            return None
        d = dict(f)
        if isinstance(d["activos"], str):
            d["activos"] = json.loads(d["activos"])
        return d

    async def activar_conexion(
        self, conexion_id: int, elegidos: list[dict[str, Any]], clave: str
    ) -> list[int]:
        """Crea (o reactiva) cuentas_conectadas con el token de la conexión y la marca activada."""
        ids: list[int] = []
        async with self._pool.acquire() as con, con.transaction():
            fila = await con.fetchrow(
                "SELECT cliente_id, pgp_sym_decrypt(token_cifrado, $2) AS credencial, "
                "token_expira_en FROM conexiones_oauth WHERE id = $1 AND estado = 'pendiente'",
                conexion_id,
                clave,
            )
            if fila is None:
                raise LookupError("Conexión no encontrada o ya activada")
            for a in elegidos:
                cuenta_id = await self._recuperar_cuenta_tiktok(con, fila, a, clave)
                if cuenta_id is not None:
                    ids.append(cuenta_id)
                    continue
                cuenta_id = await con.fetchval(
                    """
                    INSERT INTO cuentas_conectadas
                           (cliente_id, plataforma, id_externo, nombre_cuenta, credencial_cifrada,
                            token_expira_en, activo)
                    VALUES ($1, $2, $3, $4, pgp_sym_encrypt($5, $6), $7, TRUE)
                    ON CONFLICT (plataforma, id_externo) DO UPDATE
                       SET nombre_cuenta = EXCLUDED.nombre_cuenta,
                           credencial_cifrada = EXCLUDED.credencial_cifrada,
                           token_expira_en = EXCLUDED.token_expira_en, activo = TRUE
                     -- B-1: solo renueva cuentas del MISMO cliente; nunca las mueve de cliente
                     WHERE cuentas_conectadas.cliente_id = EXCLUDED.cliente_id
                    RETURNING id
                    """,
                    fila["cliente_id"],
                    a["plataforma"],
                    a["id_externo"],
                    a.get("nombre"),
                    fila["credencial"],
                    clave,
                    fila["token_expira_en"],
                )
                if cuenta_id is None:
                    # La cuenta ya es de otro cliente: se revierte el lote entero y la conexión
                    # sigue pendiente (la excepción aborta la transacción).
                    raise CuentaDeOtroClienteError()
                ids.append(int(cuenta_id))
            await con.execute(
                "UPDATE conexiones_oauth SET estado = 'activada', token_cifrado = ''::bytea "
                "WHERE id = $1",
                conexion_id,
            )
        return ids

    @staticmethod
    async def _recuperar_cuenta_tiktok(
        con: "asyncpg.Connection[Any] | asyncpg.pool.PoolConnectionProxy[Any]",
        fila: asyncpg.Record,
        activo: dict[str, Any],
        clave: str,
    ) -> int | None:
        """TikTok entrega un open_id distinto por cada client key: al pasar de sandbox a
        producción la misma cuenta llega con otro id_externo. Si la marca ya tiene una cuenta
        de TikTok con el mismo @usuario (activa o desconectada), se le cambia el id_externo y
        se renueva el token en lugar de crear una cuenta nueva sin histórico."""
        username = (activo.get("extra") or {}).get("username")
        if activo.get("plataforma") != "tiktok" or not username:
            return None
        ya_existe = await con.fetchval(
            "SELECT 1 FROM cuentas_conectadas WHERE plataforma = 'tiktok' AND id_externo = $1",
            activo["id_externo"],
        )
        if ya_existe:
            return None  # el upsert normal la renueva (o la rechaza si es de otro cliente)
        cuenta_id = await con.fetchval(
            """
            UPDATE cuentas_conectadas
               SET id_externo = $3, nombre_cuenta = $4,
                   credencial_cifrada = pgp_sym_encrypt($5, $6),
                   token_expira_en = $7, activo = TRUE
             WHERE id = (SELECT id FROM cuentas_conectadas
                          WHERE cliente_id = $1 AND plataforma = 'tiktok'
                            AND split_part(nombre_cuenta, ' · ', 1) = '@' || $2
                          ORDER BY activo DESC, id
                          LIMIT 1)
            RETURNING id
            """,
            fila["cliente_id"],
            username,
            activo["id_externo"],
            activo.get("nombre"),
            fila["credencial"],
            clave,
            fila["token_expira_en"],
        )
        return int(cuenta_id) if cuenta_id is not None else None

    # ---- competidores (PT-15) ------------------------------------------------

    async def competidores(self, cliente_id: int) -> list[dict[str, Any]]:
        filas = await self._pool.fetch(
            """
            SELECT k.id, k.plataforma, p.nombre AS plataforma_nombre, k.nombre, k.handle,
                   k.logo_url, k.orden, k.fallos, k.fallo_motivo, k.por_capturar,
                   (SELECT max(fecha_snapshot) FROM fct_competidor_snapshot s
                     WHERE s.competidor_id = k.id) AS ultimo_snapshot
            FROM   cliente_competidores k JOIN plataformas p ON p.codigo = k.plataforma
            WHERE  k.cliente_id = $1 ORDER BY k.plataforma, k.orden, k.id
            """,
            cliente_id,
        )
        salida = []
        for f in filas:
            d = dict(f)
            d["estado_radar"] = estado_radar(
                d["plataforma"],
                int(d.pop("fallos")),
                d["fallo_motivo"],
                d["ultimo_snapshot"],
                bool(d.pop("por_capturar")),
            )
            salida.append(d)
        return salida

    async def crear_competidor(
        self,
        cliente_id: int,
        plataforma: str,
        nombre: str,
        handle: str,
        logo_url: str | None,
        orden: int,
    ) -> int:
        cid = await self._pool.fetchval(
            """
            INSERT INTO cliente_competidores
                   (cliente_id, plataforma, nombre, handle, logo_url, orden)
            VALUES ($1, $2, $3, $4, $5, $6) RETURNING id
            """,
            cliente_id,
            plataforma,
            nombre,
            handle,
            logo_url,
            orden,
        )
        return int(cid)

    async def actualizar_competidor(self, competidor_id: int, cambios: dict[str, Any]) -> None:
        permitidos = {
            k: v for k, v in cambios.items() if k in {"nombre", "handle", "logo_url", "orden"}
        }
        if not permitidos:
            return
        asignaciones = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(permitidos))
        async with self._pool.acquire() as con, con.transaction():
            if "handle" in permitidos:
                # Corregido, o confirmado tras un fallo: el radar vuelve a consultarlo.
                n = list(permitidos).index("handle") + 2
                asignaciones += (
                    f", por_capturar = por_capturar OR handle <> ${n} OR fallos > 0, "
                    "fallos = 0, fallo_motivo = NULL, fallo_en = NULL"
                )
                # Lo guardado es de otra cuenta: se conserva, pero fuera de los promedios.
                await con.execute(
                    "UPDATE competidor_publicaciones SET compartidos = NULL "
                    "WHERE competidor_id = $1 AND EXISTS (SELECT 1 FROM cliente_competidores "
                    "WHERE id = $1 AND handle <> $2)",
                    competidor_id,
                    permitidos["handle"],
                )
            await con.execute(
                f"UPDATE cliente_competidores SET {asignaciones} WHERE id = $1",
                competidor_id,
                *permitidos.values(),
            )

    async def plataforma_competidor(self, competidor_id: int) -> str | None:
        v = await self._pool.fetchval(
            "SELECT plataforma FROM cliente_competidores WHERE id = $1", competidor_id
        )
        return str(v) if v is not None else None

    async def borrar_competidor(self, competidor_id: int) -> int | None:
        """Devuelve el cliente_id del competidor borrado (None si no existía)."""
        v = await self._pool.fetchval(
            "DELETE FROM cliente_competidores WHERE id = $1 RETURNING cliente_id", competidor_id
        )
        return int(v) if v is not None else None
