"""Propuestas de envío: el equipo las ve y decide. Una llave de API no abre estas rutas."""

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from api.admin.router import usuario_equipo
from api.config import Configuracion
from api.deps import UsuarioActual, limite_por_usuario, obtener_config_app, obtener_pool
from api.propuestas import servicio
from api.propuestas.servicio import DecisionInvalidaError
from api.reportes.envio import ResultadoEnvio

router = APIRouter(prefix="/admin/propuestas", tags=["propuestas"])
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]
Config = Annotated[Configuracion, Depends(obtener_config_app)]


class Aprobacion(BaseModel):
    destinatarios: list[str]  # los que la persona vio en pantalla


@router.get("")
async def listar(_: Equipo, pool: Pool) -> list[dict[str, Any]]:
    return await servicio.pendientes(pool)


@router.post("/{propuesta_id}/aprobar", dependencies=[limite_por_usuario("aprobar", 5)])
async def aprobar(
    propuesta_id: int, cuerpo: Aprobacion, usuario: Equipo, pool: Pool, config: Config
) -> dict[str, Any]:
    if not config.resend_api_key:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "El envío de correos no está configurado. Avisa a quien administra DatIO.",
        )
    try:
        r = await servicio.aprobar(pool, config, propuesta_id, usuario.email, cuerpo.destinatarios)
    except DecisionInvalidaError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    # Desde aquí la propuesta está decidida: el resultado va en la respuesta, no como error HTTP,
    # para que la pantalla no lo confunda con una conexión cortada.
    if r.estado == "enviado":
        return {"estado": "enviado", "destinatarios": r.destinatarios, "mensaje": None}
    return {
        "estado": "incierto" if r.estado == "incierto" else "no_enviado",
        "destinatarios": [],
        "mensaje": _explicar(r),
    }


def _explicar(r: ResultadoEnvio) -> str:
    """El motivo en palabras de quien aprueba. El detalle técnico queda en el registro."""
    if r.estado == "incierto":
        return (
            "El servicio de correo no respondió: puede que el reporte sí haya salido. Confírmalo "
            "con el cliente antes de enviarlo otra vez."
        )
    if r.estado == "pdf_invalido":
        motivo = "el PDF del reporte no se generó bien"
    elif (r.error or "").startswith("Resend"):
        motivo = "el servicio de correo lo rechazó"
    else:
        motivo = "falló la preparación del reporte"
    return f"No se envió: {motivo}. Para intentarlo de nuevo, pide al agente otra propuesta."


@router.post("/{propuesta_id}/rechazar")
async def rechazar(propuesta_id: int, usuario: Equipo, pool: Pool) -> dict[str, str]:
    try:
        await servicio.rechazar(pool, propuesta_id, usuario.email)
    except DecisionInvalidaError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    return {"estado": "rechazada"}
