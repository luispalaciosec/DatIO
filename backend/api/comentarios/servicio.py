"""Corrida nocturna de comentarios y aviso al equipo cuando se acumulan negativos."""

import logging
from datetime import date, timedelta

import asyncpg

from api.alertas.repositorio import RepositorioAlertas
from api.alertas.servicio import NOMBRES_RED, AlertaNueva
from api.comentarios.captura import capturar
from api.comentarios.clasificar import clasificar_pendientes
from api.comentarios.repositorio import REDES, RepositorioComentarios
from api.config import Configuracion
from api.etl.repositorio import RepositorioETL

log = logging.getLogger(__name__)

MIN_NEGATIVOS = 3
DIAS_AVISO = 3  # si la IA no respondió una noche, el aviso todavía sale en las siguientes


async def correr_comentarios(pool: asyncpg.Pool, config: Configuracion, hoy: date) -> None:
    cuentas = [c for red in REDES for c in await RepositorioETL(pool).cuentas_activas(red)]
    for marca in await RepositorioComentarios(pool).marcas_activas():
        try:
            leidos = 0
            for cuenta in cuentas:
                if cuenta.cliente_id == marca["id"]:
                    leidos += await capturar(pool, config, cuenta, hoy)
            clasificados = await clasificar_pendientes(pool, config, marca["id"])
            log.info(
                "comentarios %s: %s leídos, %s clasificados", marca["nombre"], leidos, clasificados
            )
        except Exception:
            log.exception("comentarios falló para la marca %s", marca["id"])


async def correr_avisos(pool: asyncpg.Pool, hoy: date, zona: str) -> list[AlertaNueva]:
    repo, alertas = RepositorioComentarios(pool), RepositorioAlertas(pool)
    etl = RepositorioETL(pool)
    redes = {c.id: red for red in REDES for c in await etl.cuentas_activas(red)}
    nuevas: list[AlertaNueva] = []
    for d in await repo.dias_con_negativos(
        hoy - timedelta(days=DIAS_AVISO), hoy - timedelta(days=1), zona, MIN_NEGATIVOS
    ):
        clave = f"comentarios:{d['cliente_id']}:{d['dia'].isoformat()}"
        if await repo.ya_avisado(clave):
            continue
        plataforma = redes.get(d["cuenta_id"], "")
        red = NOMBRES_RED.get(plataforma, plataforma)
        titulo = f"{d['nombre']}: {d['n']} comentarios negativos el {d['dia']:%d/%m}"
        detalle = {
            "clave": clave,
            "red": plataforma,
            "cliente_id": d["cliente_id"],
            "negativos": d["n"],
        }
        alerta_id = await alertas.crear(d["cuenta_id"], "comentarios", "alta", titulo, detalle)
        nuevas.append(
            AlertaNueva(
                alerta_id, d["nombre"], d["cliente_id"], red, "comentarios", "alta", titulo, detalle
            )
        )
    return nuevas
