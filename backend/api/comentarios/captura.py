"""Lectura nocturna de comentarios por Graph API.

El autor solo se usa en memoria para reconocer a la propia marca: ni el raw ni la tabla lo
guardan. Por eso el raw de este conector es la respuesta ya reducida (excepción documentada en
el diseño a «raw tal como llega»)."""

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from typing import Any

import asyncpg

from api.comentarios.repositorio import RepositorioComentarios
from api.comentarios.texto import enmascarar
from api.config import Configuracion
from api.etl.conectores.meta_publicaciones import (
    ConectorMetaFBPublicaciones,
    ConectorMetaIGPublicaciones,
)
from api.etl.repositorio import Cuenta, RepositorioETL

log = logging.getLogger(__name__)

ENDPOINT = "comentarios"
CAMPOS_IG = "id,text,timestamp,username,replies{username}"
CAMPOS_FB = "id,message,created_time,from{id},comments{from{id}}"
Lector = Callable[[str], Awaitable[list[dict[str, Any]]]]


def _autor(c: dict[str, Any]) -> str | None:
    autor = c.get("username") or (c.get("from") or {}).get("id")
    return str(autor) if autor else None


def reducir(crudo: dict[str, Any], marca: str) -> dict[str, Any] | None:
    """Solo lo que se guarda. None si lo escribió la marca o no tiene texto (sticker, GIF)."""
    if _autor(crudo) == marca:
        return None
    texto = enmascarar(str(crudo.get("text") or crudo.get("message") or "")).strip()
    if not texto:
        return None
    respuestas = (crudo.get("replies") or crudo.get("comments") or {}).get("data", [])
    return {
        "id": str(crudo["id"]),
        "texto": texto,
        "publicado_en": crudo.get("timestamp") or crudo["created_time"],
        "respondido": any(_autor(r) == marca for r in respuestas),
    }


async def _lector(cuenta: Cuenta, repo: RepositorioETL, config: Configuracion) -> Lector:
    if cuenta.plataforma == "meta_ig":
        ig = ConectorMetaIGPublicaciones(cuenta, repo, {}, config)
        token = await ig.token_acceso()
        marca = str((await ig.get(cuenta.id_externo, token, fields="username"))["username"])
        leer, campos = ig.get_paginado, CAMPOS_IG
    else:
        fb = ConectorMetaFBPublicaciones(cuenta, repo, {}, config)
        pagina = await fb.get(cuenta.id_externo, await fb.token_acceso(), fields="access_token")
        token, marca = str(pagina["access_token"]), cuenta.id_externo
        leer, campos = fb.get_paginado, CAMPOS_FB

    async def lector(publicacion: str) -> list[dict[str, Any]]:
        crudos = await leer(f"{publicacion}/comments", token, fields=campos, limit=50)
        return [r for c in crudos if (r := reducir(c, marca)) is not None]

    return lector


async def capturar(pool: asyncpg.Pool, config: Configuracion, cuenta: Cuenta, hoy: date) -> int:
    """Comentarios vigentes leídos. Los fallos quedan en el job, no se propagan."""
    etl, repo = RepositorioETL(pool), RepositorioComentarios(pool)
    publicaciones = await repo.publicaciones_por_leer(cuenta.id, hoy)
    if not publicaciones:
        return 0
    job = await etl.abrir_job(cuenta.id, f"{cuenta.plataforma}_{ENDPOINT}")
    leidos: dict[int, list[dict[str, Any]]] = {}
    errores: list[str] = []
    try:
        lector = await _lector(cuenta, etl, config)
        for p in publicaciones:
            try:
                leidos[p["id"]] = await lector(p["id_externo"])
            except Exception as e:  # una publicación borrada o restringida no detiene al resto
                errores.append(f"{p['id_externo']}: {e}")
        if leidos:
            await etl.guardar_raw(
                cuenta.id,
                ENDPOINT,
                {"hasta": hoy.isoformat()},
                [{"publicacion_id": k, "data": v} for k, v in leidos.items()],
                job,
            )
        for publicacion_id, comentarios in leidos.items():
            await repo.reemplazar(
                publicacion_id,
                [
                    (
                        c["id"],
                        datetime.strptime(c["publicado_en"], "%Y-%m-%dT%H:%M:%S%z"),
                        c["texto"],
                        c["respondido"],
                    )
                    for c in comentarios
                ],
            )
    except Exception as e:
        log.exception("comentarios: falló la cuenta %s", cuenta.id)
        await etl.cerrar_job(job, "error", 0, f"{type(e).__name__}: {e}"[:1000])
        return 0
    total = sum(len(v) for v in leidos.values())
    detalle = f"{len(errores)} publicación(es) sin leer. {errores[0]}"[:1000] if errores else None
    # Una suelta puede estar borrada; si ninguna se pudo leer, el problema es la cuenta.
    await etl.cerrar_job(job, "ok" if leidos else "error", total, detalle)
    return total
