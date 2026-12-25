"""Metas mensuales de un cliente. Solo equipo: el cliente las ve en su reporte."""

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.admin.router import usuario_equipo
from api.config import Configuracion
from api.deps import (
    UsuarioActual,
    obtener_config_app,
    obtener_pool,
    vaciar_cache_tras_escritura,
)
from api.metas import servicio
from api.metas.repositorio import RepositorioMetas

router = APIRouter(
    prefix="/admin/clientes/{cliente_id}/metas",
    tags=["admin-metas"],
    dependencies=[Depends(vaciar_cache_tras_escritura)],
)
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]
Config = Annotated[Configuracion, Depends(obtener_config_app)]


class ValorMeta(BaseModel):
    valor: float = Field(gt=0, le=1e12, allow_inf_nan=False)


class MetaNueva(ValorMeta):
    plataforma: str = Field(max_length=40)
    metrica: str = Field(max_length=60)


@router.get("")
async def listar(cliente_id: int, _: Equipo, pool: Pool, config: Config) -> dict[str, Any]:
    repo = RepositorioMetas(pool)
    if not await repo.existe_cliente(cliente_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    hoy = servicio.hoy_en(config.zona_horaria)
    return {
        "metas": await servicio.avance_metas(pool, cliente_id, hoy, hoy),
        "opciones": await repo.opciones(cliente_id, hoy),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def crear(
    cliente_id: int, nueva: MetaNueva, _: Equipo, pool: Pool, config: Config
) -> dict[str, int]:
    repo = RepositorioMetas(pool)
    opciones = await repo.opciones(cliente_id, servicio.hoy_en(config.zona_horaria))
    if (nueva.plataforma, nueva.metrica) not in {(o["plataforma"], o["metrica"]) for o in opciones}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Esa métrica no admite meta o no tiene datos recientes en esa red",
        )
    try:
        return {"id": await repo.crear(cliente_id, nueva.plataforma, nueva.metrica, nueva.valor)}
    except asyncpg.UniqueViolationError as e:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ya hay una meta para esa métrica. Cambia su valor."
        ) from e


@router.put("/{meta_id}")
async def cambiar(
    cliente_id: int, meta_id: int, cuerpo: ValorMeta, _: Equipo, pool: Pool
) -> dict[str, str]:
    if not await RepositorioMetas(pool).cambiar(cliente_id, meta_id, cuerpo.valor):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meta no encontrada")
    return {"estado": "guardado"}


@router.delete("/{meta_id}")
async def eliminar(cliente_id: int, meta_id: int, _: Equipo, pool: Pool) -> dict[str, str]:
    if not await RepositorioMetas(pool).eliminar(cliente_id, meta_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meta no encontrada")
    return {"estado": "eliminada"}
