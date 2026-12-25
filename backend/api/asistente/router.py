"""POST /reportes/{slug_publico}/asistente. El cliente sale del reporte ya autorizado."""

import logging
from datetime import date
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, StringConstraints

from api.asistente.repositorio import LIMITE_DIARIO, RepositorioAsistente
from api.asistente.servicio import IANoDisponibleError, LimiteDiarioError, responder
from api.config import Configuracion
from api.consulta.repositorio import Instancia
from api.deps import (
    UsuarioActual,
    instancia_autorizada,
    limite_por_usuario,
    obtener_config_app,
    obtener_pool,
    usuario_actual,
)

log = logging.getLogger(__name__)
router = APIRouter(tags=["asistente"])


class Pregunta(BaseModel):
    pregunta: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
    plataforma: str | None = None
    desde: date
    hasta: date


@router.post(
    "/reportes/{slug_publico}/asistente", dependencies=[limite_por_usuario("asistente", 6)]
)
async def preguntar(
    cuerpo: Pregunta,
    instancia: Annotated[Instancia, Depends(instancia_autorizada)],
    usuario: Annotated[UsuarioActual, Depends(usuario_actual)],
    pool: Annotated[asyncpg.Pool, Depends(obtener_pool)],
    config: Annotated[Configuracion, Depends(obtener_config_app)],
) -> dict[str, Any]:
    if not await RepositorioAsistente(pool).puede_ver(instancia.cliente_id, usuario.es_equipo):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El asistente no está activado")
    try:
        return await responder(
            pool,
            config,
            instancia,
            usuario.email,
            cuerpo.pregunta,
            cuerpo.plataforma,
            cuerpo.desde,
            cuerpo.hasta,
        )
    except LimiteDiarioError:
        # No es un 429: ese lo da el límite por minuto y ahí sí sirve reintentar.
        return {
            "estado": "limite",
            "texto": f"Ya se usaron las {LIMITE_DIARIO} preguntas de hoy. "
            "Podrás preguntar de nuevo mañana.",
            "tablas": [],
            "avisos": [],
            "restantes": 0,
        }
    except IANoDisponibleError as e:
        log.warning("asistente: IA no disponible (%s)", type(e.__cause__).__name__)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "El asistente no está disponible en este momento. Intenta en unos minutos; esta "
            "pregunta no cuenta.",
        ) from e
