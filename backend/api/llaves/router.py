"""Llaves de API: el equipo las administra; un programa se identifica con una de ellas.

Una llave no es una sesión: solo abre las rutas que dependen de `llave_actual`, y el cliente
sale siempre de la llave.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field, StringConstraints

from api.admin.router import usuario_equipo
from api.deps import UsuarioActual, obtener_pool
from api.llaves import repositorio
from api.llaves.repositorio import RepositorioLlaves

PREFIJO = "datio_"
BLOQUEO = (
    "Este cliente es financiero o no tiene sector. Si falta el sector, complétalo en «Datos». "
    "Si es financiero, sus llaves necesitan la autorización de la dirección."
)
INACTIVO = "Este cliente está inactivo. Actívalo en «Datos» para crear llaves."
Permiso = Literal[
    "read:metricas",
    "read:reporte",
    "read:alertas",
    "read:competencia",
    "write:alertas",
    "write:notas",
    "write:competencia",
    "write:propuestas",
]

router = APIRouter(tags=["llaves"])
Equipo = Annotated[UsuarioActual, Depends(usuario_equipo)]
Pool = Annotated[asyncpg.Pool, Depends(obtener_pool)]


class LlaveNueva(BaseModel):
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    permisos: set[Permiso] = Field(min_length=1)


@dataclass(frozen=True)
class LlaveActual:
    id: int
    nombre: str
    creada_por: str
    permisos: tuple[str, ...]
    vence_en: datetime
    cliente_id: int
    cliente_nombre: str
    cliente_slug: str


def _hash(llave: str) -> str:
    # 256 bits al azar: no hay nada que adivinar, así que basta un SHA-256 sin sal.
    return hashlib.sha256(llave.encode()).hexdigest()


async def autenticar_llave(pool: asyncpg.Pool, authorization: str) -> LlaveActual:
    """Identifica al programa que llama. Un solo mensaje para todos los rechazos: quien no
    tiene una llave válida no se entera de por qué."""
    tipo, _, llave = authorization.partition(" ")
    llave = llave.strip()
    fila = None
    if tipo.lower() == "bearer" and llave.startswith(PREFIJO):
        fila = await RepositorioLlaves(pool).usar(_hash(llave))
    if fila is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Llave inválida, vencida o revocada",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if fila["usos"] > repositorio.LIMITE_MINUTO:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Demasiadas consultas con esta llave. Intenta en un minuto",
            headers={"Retry-After": str(max(1, fila["espera"]))},
        )
    return LlaveActual(
        id=fila["id"],
        nombre=fila["nombre"],
        creada_por=fila["creada_por"],
        permisos=tuple(fila["permisos"]),
        vence_en=fila["vence_en"],
        cliente_id=fila["cliente_id"],
        cliente_nombre=fila["cliente_nombre"],
        cliente_slug=fila["cliente_slug"],
    )


async def llave_actual(pool: Pool, authorization: Annotated[str, Header()] = "") -> LlaveActual:
    return await autenticar_llave(pool, authorization)


@router.get("/v1/llave")
async def ver_llave(llave: Annotated[LlaveActual, Depends(llave_actual)]) -> dict[str, Any]:
    """Para comprobar que una llave funciona y a qué cliente pertenece."""
    return {
        "nombre": llave.nombre,
        "permisos": llave.permisos,
        "vence_en": llave.vence_en,
        "cliente": {"nombre": llave.cliente_nombre, "slug": llave.cliente_slug},
    }


async def _bloqueo(repo: RepositorioLlaves, cliente_id: int) -> str | None:
    cliente = await repo.cliente(cliente_id)
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente no encontrado")
    if not cliente["activo"]:
        return INACTIVO
    return None if cliente["admite"] else BLOQUEO


@router.get("/admin/clientes/{cliente_id}/llaves")
async def listar(cliente_id: int, _: Equipo, pool: Pool) -> dict[str, Any]:
    repo = RepositorioLlaves(pool)
    return {"bloqueo": await _bloqueo(repo, cliente_id), "llaves": await repo.listar(cliente_id)}


@router.post("/admin/clientes/{cliente_id}/llaves", status_code=status.HTTP_201_CREATED)
async def crear(
    cliente_id: int, nueva: LlaveNueva, usuario: Equipo, pool: Pool, respuesta: Response
) -> dict[str, Any]:
    repo = RepositorioLlaves(pool)
    if bloqueo := await _bloqueo(repo, cliente_id):
        raise HTTPException(status.HTTP_409_CONFLICT, bloqueo)
    llave = PREFIJO + secrets.token_urlsafe(32)
    creada = await repo.crear(
        cliente_id,
        nueva.nombre,
        sorted(nueva.permisos),
        usuario.email,
        llave[: len(PREFIJO) + 4],
        _hash(llave),
    )
    # Única vez que la llave completa sale del servidor.
    respuesta.headers["Cache-Control"] = "no-store"
    return {**creada, "llave": llave}


@router.post("/admin/clientes/{cliente_id}/llaves/{llave_id}/revocar")
async def revocar(cliente_id: int, llave_id: int, usuario: Equipo, pool: Pool) -> dict[str, str]:
    if not await RepositorioLlaves(pool).revocar(cliente_id, llave_id, usuario.email):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Llave no encontrada o ya revocada")
    return {"estado": "revocada"}
