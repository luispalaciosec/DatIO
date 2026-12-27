"""Propuestas de envío del reporte. Diseño: docs/superpowers/specs, 2026-12-27-mcp-propuestas.

Un agente propone; el correo al cliente solo sale cuando una persona del equipo aprueba. Los
destinatarios son siempre los usuarios activos del cliente: nadie los elige.
"""

import logging
from datetime import date
from typing import Any

import asyncpg

from api.alertas.repositorio import RepositorioAlertas
from api.config import Configuracion
from api.etl.conector_base import hoy_en
from api.llaves.router import LlaveActual
from api.mcp.escritura import Conexion, EscrituraRechazadaError, Hecho, escribir, registrar
from api.reportes.correo import MESES, enviar, html_propuesta
from api.reportes.envio import ResultadoEnvio, enviar_reporte, limites
from api.reportes.repositorio import RepositorioReportes

log = logging.getLogger(__name__)
NIVEL = 3  # sale de la empresa y no se deshace
MAXIMO_DIARIO = 5  # cada propuesta es un correo al equipo
ACCION_FINAL = {
    "enviada": "send_report",
    "fallida": "send_report_failed",
    "incierta": "send_report_unconfirmed",
}
_VIGENTE = "estado = 'pendiente' AND vence_en > NOW()"


class DecisionInvalidaError(Exception):
    """La propuesta ya no se puede decidir así. El mensaje es para quien aprueba."""


def nombre_mes(periodo: date) -> str:
    return f"{MESES[periodo.month - 1]} de {periodo.year}"


async def proponer(
    pool: asyncpg.Pool,
    config: Configuracion,
    llave: LlaveActual,
    periodo: date,
    motivo: str,
    clave_unica: str | None,
) -> Hecho:
    if limites(periodo)[1] >= hoy_en(config.zona_horaria):
        raise EscrituraRechazadaError("Ese mes no ha terminado. Propón un mes ya cerrado.")
    repo = RepositorioReportes(pool)
    if await repo.instancia_de_cliente(llave.cliente_id) is None:
        raise EscrituraRechazadaError("Este cliente todavía no tiene un reporte.")
    if not await repo.correos_cliente(llave.cliente_id):
        raise EscrituraRechazadaError(
            "Este cliente no tiene usuarios a quienes enviar el reporte. El equipo los invita en "
            "la pestaña «Usuarios» de su ficha."
        )

    async def crear(con: Conexion) -> int:
        await con.execute(
            "UPDATE propuestas_envio SET estado = 'vencida' "
            "WHERE cliente_id = $1 AND estado = 'pendiente' AND vence_en <= NOW()",
            llave.cliente_id,
        )
        if await con.fetchval(
            "SELECT 1 FROM propuestas_envio WHERE cliente_id = $1 AND periodo = $2 "
            "AND estado = 'pendiente'",
            llave.cliente_id,
            periodo,
        ):
            raise EscrituraRechazadaError(
                f"Ya hay una propuesta pendiente para {nombre_mes(periodo)}. Falta que el equipo "
                "la apruebe o la rechace."
            )
        recientes = await con.fetchval(
            "SELECT count(*) FROM propuestas_envio "
            "WHERE cliente_id = $1 AND creada_en > NOW() - INTERVAL '24 hours'",
            llave.cliente_id,
        )
        if recientes >= MAXIMO_DIARIO:
            raise EscrituraRechazadaError(
                f"Este cliente ya tuvo {MAXIMO_DIARIO} propuestas en 24 horas. Una persona del "
                "equipo puede enviar el reporte desde DatIO."
            )
        nueva = await con.fetchval(
            "INSERT INTO propuestas_envio (cliente_id, llave_id, persona, periodo, motivo, "
            "vence_en) VALUES ($1, $2, $3, $4, $5, NOW() + INTERVAL '24 hours') RETURNING id",
            llave.cliente_id,
            llave.id,
            llave.creada_por,
            periodo,
            motivo,
        )
        return int(nueva)

    contenido = {"mes": f"{periodo:%Y-%m}", "motivo": motivo}
    hecho = await escribir(
        pool, llave, "propose_report_send", "propuesta", contenido, clave_unica, crear, NIVEL
    )
    if not hecho.repetida:
        await _avisar(pool, config, llave, periodo, motivo)
    return hecho


async def _avisar(
    pool: asyncpg.Pool, config: Configuracion, llave: LlaveActual, periodo: date, motivo: str
) -> None:
    """Correo al equipo. Si falla, la propuesta queda igual a la vista en «Alertas»."""
    try:
        para = await RepositorioAlertas(pool).correos_equipo()
        mes = nombre_mes(periodo)
        ok, error = await enviar(
            config,
            para,
            f"[DatIO] Por aprobar: reporte de {mes} de {llave.cliente_nombre}",
            html_propuesta(llave.cliente_nombre, mes, motivo, llave.nombre, enlace(config)),
        )
        if not ok:
            log.warning("No se avisó al equipo de la propuesta: %s", error)
    except Exception:
        log.exception("Falló el aviso de una propuesta")


def enlace(config: Configuracion) -> str:
    return f"{config.frontend_url.rstrip('/')}/admin/alertas"


async def estado_de(pool: asyncpg.Pool, propuesta_id: int) -> str:
    """Para el agente: repetir la misma orden con su clave_unica dice en qué quedó."""
    estado = await pool.fetchval(
        "SELECT CASE WHEN estado = 'pendiente' AND vence_en <= NOW() THEN 'vencida' "
        "ELSE estado END FROM propuestas_envio WHERE id = $1",
        propuesta_id,
    )
    return "pendiente_de_aprobacion" if estado == "pendiente" else str(estado)


async def pendientes(pool: asyncpg.Pool) -> list[dict[str, Any]]:
    filas = await pool.fetch(
        f"""
        SELECT p.id, p.cliente_id, c.nombre AS cliente, p.periodo, p.motivo, p.persona,
               l.nombre AS llave, p.creada_en, p.vence_en, i.slug_publico AS slug,
               ARRAY(SELECT u.email FROM usuarios u WHERE u.cliente_id = p.cliente_id
                     AND u.rol = 'cliente' AND u.activo ORDER BY u.email) AS destinatarios,
               e.ultimo_envio, e.envio_incierto
        FROM   propuestas_envio p
        JOIN   clientes c ON c.id = p.cliente_id
        JOIN   api_llaves l ON l.id = p.llave_id
        LEFT   JOIN LATERAL (SELECT slug_publico FROM reporte_instancias
                             WHERE cliente_id = p.cliente_id AND activa
                             ORDER BY id LIMIT 1) i ON TRUE
        LEFT   JOIN LATERAL (
            SELECT max(v.enviado_en) FILTER (WHERE v.estado = 'enviado') AS ultimo_envio,
                   max(v.enviado_en) FILTER (WHERE v.estado = 'incierto') AS envio_incierto
            FROM   envios_reporte v JOIN reporte_instancias r ON r.id = v.instancia_id
            WHERE  r.cliente_id = p.cliente_id AND v.periodo = p.periodo
              AND  (v.automatico OR v.al_cliente)) e ON TRUE
        WHERE  p.{_VIGENTE.replace(" AND ", " AND p.")} AND c.activo
        ORDER  BY p.vence_en
        """
    )
    return [dict(f) for f in filas]


async def _decidir(con: Conexion, propuesta_id: int, estado: str, persona: str) -> dict[str, Any]:
    """Toma la propuesta. Solo una persona lo consigue, aunque dos decidan a la vez."""
    fila = await con.fetchrow(
        f"UPDATE propuestas_envio SET estado = $2, decidida_por = $3, decidida_en = NOW() "
        f"WHERE id = $1 AND {_VIGENTE} RETURNING cliente_id, periodo, creada_en",
        propuesta_id,
        estado,
        persona,
    )
    if fila is None:
        raise DecisionInvalidaError("Esta propuesta ya se decidió, venció o se canceló.")
    return dict(fila)


async def _anotar(
    con: Conexion, p: dict[str, Any], propuesta_id: int, accion: str, persona: str, **mas: Any
) -> None:
    await registrar(
        con,
        cliente_id=p["cliente_id"],
        llave_id=None,
        persona=persona,
        canal="panel",
        accion=accion,
        entidad="propuesta",
        entidad_id=propuesta_id,
        contenido={"mes": f"{p['periodo']:%Y-%m}", **mas},
        nivel=NIVEL,
        aprobada_por=None if accion == "reject_report_send" else persona,
    )


async def rechazar(pool: asyncpg.Pool, propuesta_id: int, persona: str) -> None:
    async with pool.acquire() as con, con.transaction():
        p = await _decidir(con, propuesta_id, "rechazada", persona)
        await _anotar(con, p, propuesta_id, "reject_report_send", persona)


async def aprobar(
    pool: asyncpg.Pool,
    config: Configuracion,
    propuesta_id: int,
    persona: str,
    destinatarios_vistos: list[str],
) -> ResultadoEnvio:
    """Aprueba y envía. `destinatarios_vistos` solo sirve para comprobar que la persona aprobó
    lo que había en pantalla: a quién le llega lo decide la base."""
    # La decisión y su registro se guardan antes de enviar: sin registro no sale nada.
    async with pool.acquire() as con, con.transaction():
        p = await _decidir(con, propuesta_id, "enviando", persona)
        para = [
            str(f["email"])
            for f in await con.fetch(
                "SELECT u.email FROM usuarios u JOIN clientes c ON c.id = u.cliente_id "
                "WHERE u.cliente_id = $1 AND u.rol = 'cliente' AND u.activo AND c.activo",
                p["cliente_id"],
            )
        ]
        if not para or set(para) != set(destinatarios_vistos):
            raise DecisionInvalidaError(
                "Cambiaron los destinatarios de este cliente. Revisa la lista actualizada."
            )
        if await con.fetchval(
            "SELECT 1 FROM envios_reporte e JOIN reporte_instancias i ON i.id = e.instancia_id "
            "WHERE i.cliente_id = $1 AND e.periodo = $2 "
            "AND e.estado IN ('enviado', 'incierto') "
            "AND (e.automatico OR e.al_cliente) AND e.enviado_en > $3",
            p["cliente_id"],
            p["periodo"],
            p["creada_en"],
        ):
            raise DecisionInvalidaError(
                "Este mes ya se envió después de que llegó la propuesta. Recházala; si hace falta "
                "repetirlo, pide otra."
            )
        await _anotar(con, p, propuesta_id, "approve_report_send", persona, destinatarios=para)
    try:
        r = await enviar_reporte(pool, config, p["cliente_id"], p["periodo"])
    except Exception as e:
        # enviar_reporte atrapa los fallos previos al correo: si algo sale por aquí, pudo salir.
        motivo = f"falla interna ({type(e).__name__})"
        await _cerrar(pool, p, propuesta_id, persona, "incierta", motivo)
        raise
    if r.estado == "enviado":
        await _cerrar(pool, p, propuesta_id, persona, "enviada", None)
    else:
        estado = "incierta" if r.estado == "incierto" else "fallida"
        await _cerrar(pool, p, propuesta_id, persona, estado, r.error or r.estado)
    return r


async def _cerrar(
    pool: asyncpg.Pool,
    p: dict[str, Any],
    propuesta_id: int,
    persona: str,
    estado: str,
    error: str | None,
) -> None:
    async with pool.acquire() as con, con.transaction():
        await con.execute(
            "UPDATE propuestas_envio SET estado = $2, error = $3 WHERE id = $1",
            propuesta_id,
            estado,
            error,
        )
        await _anotar(con, p, propuesta_id, ACCION_FINAL[estado], persona, error=error)
