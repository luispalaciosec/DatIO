"""Notas internas y cambios hechos por agentes. Solo equipo: el cliente nunca los ve."""

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status

from api.admin.router import usuario_equipo
from api.deps import obtener_pool
from api.notas.repositorio import RepositorioNotas

router = APIRouter(
    prefix="/admin/clientes/{cliente_id}", tags=["notas"], dependencies=[Depends(usuario_equipo)]
)
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]


@router.get("/notas")
async def listar(cliente_id: int, pool: Pool) -> list[dict[str, Any]]:
    return await RepositorioNotas(pool).listar(cliente_id)


@router.delete("/notas/{nota_id}")
async def borrar(cliente_id: int, nota_id: int, pool: Pool) -> dict[str, str]:
    if not await RepositorioNotas(pool).borrar(cliente_id, nota_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nota no encontrada")
    return {"estado": "ok"}


@router.get("/cambios")
async def cambios(cliente_id: int, pool: Pool) -> list[dict[str, Any]]:
    return await RepositorioNotas(pool).cambios(cliente_id)
