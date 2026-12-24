"""Admin del Genoma: activar marcas, revisar etiquetas a ciegas y recalcular. Solo equipo."""

from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from api.admin.router import usuario_equipo
from api.config import Configuracion
from api.deps import (
    UsuarioActual,
    obtener_config_app,
    obtener_pool,
    vaciar_cache_tras_escritura,
)
from api.etl.conector_base import hoy_en
from api.genoma.atributos import Etiquetas
from api.genoma.clasificar import miniatura_vigente
from api.genoma.repositorio import MIN_REVISADAS, RepositorioGenoma
from api.genoma.servicio import ACUERDO_MINIMO, generar_informe

router = APIRouter(
    prefix="/admin/genoma",
    tags=["admin-genoma"],
    dependencies=[Depends(vaciar_cache_tras_escritura)],
)
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]
Config = Annotated[Configuracion, Depends(obtener_config_app)]


class CambiosMarca(BaseModel):
    activo: bool | None = None
    visible_cliente: bool | None = None


@router.get("")
async def marcas(_: Equipo, pool: Pool) -> dict[str, Any]:
    return {"marcas": await RepositorioGenoma(pool).resumen(), "meta_revision": MIN_REVISADAS}


@router.put("/{cliente_id}")
async def configurar(
    cliente_id: int, cambios: CambiosMarca, _: Equipo, pool: Pool
) -> dict[str, str]:
    repo = RepositorioGenoma(pool)
    if not await repo.existe_cliente(cliente_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    if cambios.visible_cliente:
        revisadas, _acuerdos = await repo.acuerdos(cliente_id)
        if revisadas < MIN_REVISADAS:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Faltan {MIN_REVISADAS - revisadas} publicaciones por revisar antes de "
                "mostrarlo al cliente",
            )
    await repo.configurar(cliente_id, cambios.activo, cambios.visible_cliente)
    return {"estado": "guardado"}


@router.get("/{cliente_id}/revision")
async def revision(cliente_id: int, _: Equipo, pool: Pool, config: Config) -> dict[str, Any]:
    repo = RepositorioGenoma(pool)
    revisadas, acuerdos = await repo.acuerdos(cliente_id)
    p = await repo.siguiente_por_revisar(cliente_id)
    siguiente = None
    if p is not None:
        siguiente = {k: p[k] for k in ("id", "caption", "permalink", "tipo", "plataforma")}
        siguiente["publicado_en"] = p["publicado_en"]
        siguiente["thumbnail_url"] = await miniatura_vigente(p, cliente_id, pool, config)
    return {
        "siguiente": siguiente,
        "revisadas": revisadas,
        "meta": MIN_REVISADAS,
        "acuerdos": acuerdos,
        "acuerdo_minimo": ACUERDO_MINIMO,
    }


@router.put("/{cliente_id}/publicaciones/{publicacion_id}")
async def etiquetar(
    cliente_id: int, publicacion_id: int, etiquetas: Etiquetas, usuario: Equipo, pool: Pool
) -> dict[str, Any]:
    r = await RepositorioGenoma(pool).guardar_revision(
        cliente_id, publicacion_id, etiquetas, usuario.email
    )
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publicación no encontrada en esta marca")
    return r


@router.post("/{cliente_id}/recalcular")
async def recalcular(cliente_id: int, _: Equipo, pool: Pool, config: Config) -> dict[str, str]:
    if not await RepositorioGenoma(pool).existe_cliente(cliente_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    await generar_informe(pool, config, cliente_id, hoy_en(config.zona_horaria))
    return {"estado": "calculado"}
