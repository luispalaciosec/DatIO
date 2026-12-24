"""Gastos del mes por cliente. Solo equipo: el cliente nunca ve cuánto cuesta su cuenta."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from api.admin.router import usuario_equipo
from api.config import Configuracion
from api.deps import UsuarioActual, obtener_config_app, obtener_pool
from api.etl.conector_base import hoy_en
from api.gastos.repositorio import RepositorioGastos
from api.gastos.servicio import sincronizar_apify

router = APIRouter(prefix="/admin/gastos", tags=["admin-gastos"])
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]
Config = Annotated[Configuracion, Depends(obtener_config_app)]
MES = r"^20\d{2}-(0[1-9]|1[0-2])$"


class ServicioNuevo(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    costo_mensual_usd: Decimal = Field(ge=0, le=100_000, decimal_places=2)
    desde: str = Field(pattern=MES)


def _mes(texto: str) -> date:
    return date.fromisoformat(f"{texto}-01")


@router.get("")
async def gastos(
    _: Equipo, pool: Pool, config: Config, mes: Annotated[str, Query(pattern=MES)]
) -> dict[str, Any]:
    repo = RepositorioGastos(pool)
    zona = config.zona_horaria
    return {
        **await repo.resumen(_mes(mes), zona),
        "ia_por_tarea": await repo.ia_por_tarea(_mes(mes), zona),
        "modelos": {t: m["modelo"] for t, m in config.llm_modelos.items()},
        "apify_configurado": bool(config.apify_token),
    }


@router.post("/apify")
async def actualizar_apify(_: Equipo, pool: Pool, config: Config) -> dict[str, int]:
    if not config.apify_token:
        raise HTTPException(status.HTTP_409_CONFLICT, "Falta APIFY_TOKEN en este servicio")
    return await sincronizar_apify(pool, config)


@router.post("/servicios", status_code=status.HTTP_201_CREATED)
async def crear_servicio(nuevo: ServicioNuevo, _: Equipo, pool: Pool) -> dict[str, int]:
    nombre = nuevo.nombre.strip()
    if not nombre:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escribe el nombre del servicio")
    repo = RepositorioGastos(pool)
    return {"id": await repo.crear_servicio(nombre, nuevo.costo_mensual_usd, _mes(nuevo.desde))}


@router.post("/servicios/{servicio_id}/baja")
async def dar_de_baja(servicio_id: int, _: Equipo, pool: Pool, config: Config) -> dict[str, str]:
    """Este mes todavía cuenta; desde el siguiente ya no."""
    if not await RepositorioGastos(pool).dar_de_baja(servicio_id, hoy_en(config.zona_horaria)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ese servicio ya está de baja o todavía no empieza"
        )
    return {"estado": "guardado"}


@router.delete("/servicios/{servicio_id}")
async def eliminar_servicio(servicio_id: int, _: Equipo, pool: Pool) -> dict[str, str]:
    if not await RepositorioGastos(pool).eliminar_servicio(servicio_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servicio no encontrado")
    return {"estado": "eliminado"}
