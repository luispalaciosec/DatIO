"""Lo que un agente puede escribir. Diseño: docs/superpowers/specs, 2026-12-27-mcp-escritura.

Cada cambio y su registro van en la misma transacción: si no se puede registrar, no se escribe.
"""

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import asyncpg
from asyncpg.pool import PoolConnectionProxy

from api.llaves.router import LlaveActual

LIMITE_MINUTO = 30
MAX_COMPETIDORES_RED = 6
NIVEL = 1  # interno y reversible
Conexion = asyncpg.Connection | PoolConnectionProxy

# ¿Sigue ahí lo que se creó? Una orden idéntica solo cuenta como repetida si sigue vigente.
_VIGENTE = {
    "alerta": "SELECT EXISTS (SELECT 1 FROM alertas WHERE id = $1 AND NOT resuelta)",
    "nota": "SELECT EXISTS (SELECT 1 FROM notas_cliente WHERE id = $1)",
    "competidor": "SELECT EXISTS (SELECT 1 FROM cliente_competidores WHERE id = $1)",
}


class EscrituraRechazadaError(Exception):
    """El mensaje es para el agente: dice qué corregir."""


@dataclass(frozen=True)
class Hecho:
    id: int
    repetida: bool


async def _registrar(
    con: Conexion,
    llave: LlaveActual,
    accion: str,
    entidad: str,
    entidad_id: int,
    contenido: dict[str, Any],
    clave_unica: str | None,
    huella: str,
) -> None:
    await con.execute(
        """
        INSERT INTO auditoria (cliente_id, llave_id, persona, canal, accion, entidad, entidad_id,
                               despues, nivel, peticion_id, clave_unica, huella)
        VALUES ($1, $2, $3, 'mcp', $4, $5, $6, $7::jsonb, $8, $9, $10, $11)
        """,
        llave.cliente_id,
        llave.id,
        llave.creada_por,
        accion,
        entidad,
        entidad_id,
        json.dumps(contenido, ensure_ascii=False, default=str),
        NIVEL,
        uuid.uuid4(),
        clave_unica,
        huella,
    )


async def _anterior(
    con: Conexion, cliente_id: int, entidad: str, clave_unica: str | None, huella: str
) -> int | None:
    """Lo que ya creó esta misma orden en las últimas 24 horas."""
    filtro = "clave_unica = $2" if clave_unica else "clave_unica IS NULL AND huella = $2"
    fila = await con.fetchrow(
        f"SELECT entidad_id, huella FROM auditoria WHERE cliente_id = $1 AND {filtro} "
        "AND creada_en > NOW() - INTERVAL '24 hours' ORDER BY id DESC LIMIT 1",
        cliente_id,
        clave_unica or huella,
    )
    if fila is None:
        return None
    if fila["huella"] != huella:
        raise EscrituraRechazadaError(
            "Esa clave_unica ya se usó con otro contenido. Usa una distinta."
        )
    if clave_unica is None and not await con.fetchval(_VIGENTE[entidad], fila["entidad_id"]):
        return None
    return int(fila["entidad_id"])


async def _escribir(
    pool: asyncpg.Pool,
    llave: LlaveActual,
    accion: str,
    entidad: str,
    contenido: dict[str, Any],
    clave_unica: str | None,
    crear: Callable[[Conexion], Awaitable[int]],
) -> Hecho:
    texto = json.dumps([accion, contenido], ensure_ascii=False, sort_keys=True, default=str)
    huella = hashlib.sha256(texto.encode()).hexdigest()
    async with pool.acquire() as con, con.transaction():
        # Una escritura a la vez por cliente: sin esto, dos órdenes simultáneas se saltarían
        # los topes y el control de repetidos.
        await con.execute(
            "SELECT 1 FROM clientes WHERE id = $1 FOR NO KEY UPDATE", llave.cliente_id
        )
        previo = await _anterior(con, llave.cliente_id, entidad, clave_unica, huella)
        if previo is not None:
            return Hecho(previo, repetida=True)
        recientes = await con.fetchval(
            "SELECT count(*) FROM auditoria "
            "WHERE llave_id = $1 AND creada_en > NOW() - INTERVAL '1 minute'",
            llave.id,
        )
        if recientes >= LIMITE_MINUTO:
            raise EscrituraRechazadaError(
                f"Esta llave ya hizo {LIMITE_MINUTO} cambios en el último minuto. Espera un minuto."
            )
        nuevo = await crear(con)
        await _registrar(con, llave, accion, entidad, nuevo, contenido, clave_unica, huella)
        return Hecho(nuevo, repetida=False)


async def _cuenta(con: Conexion, cliente_id: int, red: str) -> int:
    filas = await con.fetch(
        "SELECT id, plataforma FROM cuentas_conectadas WHERE cliente_id = $1 AND activo "
        "ORDER BY id",
        cliente_id,
    )
    for f in filas:
        if f["plataforma"] == red:
            return int(f["id"])
    hay = ", ".join(sorted({str(f["plataforma"]) for f in filas})) or "ninguna"
    raise EscrituraRechazadaError(f"Este cliente no tiene la red «{red}» conectada. Hay: {hay}.")


async def crear_alerta(
    pool: asyncpg.Pool,
    llave: LlaveActual,
    titulo: str,
    severidad: str,
    detalle: str | None,
    red: str | None,
    clave_unica: str | None,
) -> Hecho:
    async def crear(con: Conexion) -> int:
        cuenta = await _cuenta(con, llave.cliente_id, red) if red else None
        nuevo = await con.fetchval(
            "INSERT INTO alertas (cuenta_id, cliente_id, tipo, severidad, titulo, detalle) "
            "VALUES ($1, $2, 'agente', $3, $4, $5::jsonb) RETURNING id",
            cuenta,
            llave.cliente_id,
            severidad,
            titulo,
            json.dumps({"texto": detalle, "llave": llave.nombre}, ensure_ascii=False),
        )
        return int(nuevo)

    contenido = {"titulo": titulo, "severidad": severidad, "detalle": detalle, "red": red}
    return await _escribir(pool, llave, "create_alert", "alerta", contenido, clave_unica, crear)


async def agregar_nota(
    pool: asyncpg.Pool,
    llave: LlaveActual,
    texto: str,
    mes: date | None,
    red: str | None,
    clave_unica: str | None,
) -> Hecho:
    async def crear(con: Conexion) -> int:
        if red:
            await _cuenta(con, llave.cliente_id, red)
        nuevo = await con.fetchval(
            "INSERT INTO notas_cliente (cliente_id, mes, plataforma, texto, origen, creada_por) "
            "VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
            llave.cliente_id,
            mes,
            red,
            texto,
            llave.nombre,
            llave.creada_por,
        )
        return int(nuevo)

    contenido = {"texto": texto, "mes": mes, "red": red}
    return await _escribir(pool, llave, "add_report_note", "nota", contenido, clave_unica, crear)


async def agregar_competidor(
    pool: asyncpg.Pool,
    llave: LlaveActual,
    red: str,
    nombre: str,
    handle: str,
    clave_unica: str | None,
) -> Hecho:
    async def crear(con: Conexion) -> int:
        usados = [
            str(f["handle"]).lower()
            for f in await con.fetch(
                "SELECT handle FROM cliente_competidores WHERE cliente_id = $1 AND plataforma = $2",
                llave.cliente_id,
                red,
            )
        ]
        if handle.lower() in usados:
            raise EscrituraRechazadaError(f"«{handle}» ya está entre los competidores de esa red.")
        if len(usados) >= MAX_COMPETIDORES_RED:
            raise EscrituraRechazadaError(
                f"Esa red ya tiene {len(usados)} competidores y el tope para agentes es "
                f"{MAX_COMPETIDORES_RED}. El equipo puede quitar uno en DatIO."
            )
        nuevo = await con.fetchval(
            "INSERT INTO cliente_competidores (cliente_id, plataforma, nombre, handle, orden) "
            "VALUES ($1, $2, $3, $4, $5) RETURNING id",
            llave.cliente_id,
            red,
            nombre,
            handle,
            len(usados),
        )
        return int(nuevo)

    contenido = {"nombre": nombre, "red": red, "usuario": handle}
    return await _escribir(
        pool, llave, "add_competitor", "competidor", contenido, clave_unica, crear
    )
