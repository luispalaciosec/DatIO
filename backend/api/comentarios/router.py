"""Admin de comentarios: marcas, pendientes por responder y revisión a ciegas. Solo equipo."""

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from api.admin.router import usuario_equipo
from api.comentarios.etiquetas import Etiquetas
from api.comentarios.repositorio import ACUERDO_MINIMO, MIN_REVISADOS, RepositorioComentarios
from api.deps import UsuarioActual, obtener_pool

router = APIRouter(prefix="/admin/comentarios", tags=["admin-comentarios"])
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]
NO_ES_DE_LA_MARCA = "Comentario no encontrado en esta marca"


class CambiosMarca(BaseModel):
    activo: bool | None = None
    visible_cliente: bool | None = None


class Atencion(BaseModel):
    atendido: bool = True


@router.get("")
async def marcas(_: Equipo, pool: Pool) -> dict[str, Any]:
    return {"marcas": await RepositorioComentarios(pool).resumen(), "meta_revision": MIN_REVISADOS}


@router.put("/{cliente_id}")
async def configurar(
    cliente_id: int, cambios: CambiosMarca, _: Equipo, pool: Pool
) -> dict[str, str]:
    repo = RepositorioComentarios(pool)
    if not await repo.existe_cliente(cliente_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    if cambios.visible_cliente:
        revisados, acuerdos = await repo.acuerdos(cliente_id)
        if revisados < MIN_REVISADOS:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Faltan {MIN_REVISADOS - revisados} comentarios por revisar antes de "
                "mostrarlo al cliente",
            )
        if acuerdos["sentimiento"] < ACUERDO_MINIMO:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"La IA acierta el sentimiento en el {acuerdos['sentimiento'] * 100:.0f} % de lo "
                f"revisado y hace falta el {ACUERDO_MINIMO * 100:.0f} %",
            )
    await repo.configurar(cliente_id, cambios.activo, cambios.visible_cliente)
    return {"estado": "guardado"}


@router.get("/{cliente_id}/pendientes")
async def pendientes(cliente_id: int, _: Equipo, pool: Pool) -> dict[str, Any]:
    total, comentarios = await RepositorioComentarios(pool).pendientes(cliente_id)
    return {"total": total, "comentarios": comentarios}


@router.get("/{cliente_id}/revision")
async def revision(cliente_id: int, _: Equipo, pool: Pool) -> dict[str, Any]:
    repo = RepositorioComentarios(pool)
    revisados, acuerdos = await repo.acuerdos(cliente_id)
    return {
        "siguiente": await repo.siguiente_por_revisar(cliente_id),
        "revisados": revisados,
        "meta": MIN_REVISADOS,
        "acuerdos": acuerdos,
        "acuerdo_minimo": ACUERDO_MINIMO,
    }


@router.put("/{cliente_id}/{comentario_id}/atendido")
async def atender(
    cliente_id: int, comentario_id: int, cuerpo: Atencion, usuario: Equipo, pool: Pool
) -> dict[str, str]:
    if not await RepositorioComentarios(pool).atender(
        cliente_id, comentario_id, cuerpo.atendido, usuario.email
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_ES_DE_LA_MARCA)
    return {"estado": "guardado"}


@router.put("/{cliente_id}/{comentario_id}/etiquetas")
async def etiquetar(
    cliente_id: int,
    comentario_id: int,
    etiquetas: Etiquetas,
    usuario: Equipo,
    pool: Pool,
    ciega: bool = False,
) -> dict[str, Any]:
    r = await RepositorioComentarios(pool).guardar_revision(
        cliente_id, comentario_id, etiquetas, usuario.email, ciega
    )
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_ES_DE_LA_MARCA)
    return r
