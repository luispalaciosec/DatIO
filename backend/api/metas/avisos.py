"""Avisos nocturnos de metas para el equipo: uno al entrar en riesgo y otro al cumplirse."""

from datetime import date, timedelta
from typing import Any

import asyncpg

from api.alertas.repositorio import RepositorioAlertas
from api.alertas.servicio import NOMBRES_RED, AlertaNueva
from api.consulta.repositorio import RepositorioConsulta
from api.metas.repositorio import RepositorioMetas
from api.metas.servicio import avance_metas

MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
SEVERIDAD = {"en_riesgo": "media", "cumplida": "baja"}


def _cifra(x: float, unidad: str) -> str:
    return ("$" if unidad == "moneda" else "") + f"{x:,.0f}".replace(",", ".")


def _titulo(cliente: str, red: str, m: dict[str, Any], mes: date) -> str:
    meta = _cifra(m["valor"], m["unidad"])
    if m["estado"] == "cumplida":
        return (
            f"{cliente} · {red}: cumplió la meta de {m['nombre']} de {MESES[mes.month - 1]} "
            f"({_cifra(m['acumulado'], m['unidad'])} de {meta})"
        )
    return (
        f"{cliente} · {red}: la meta de {m['nombre']} ({meta}) está en riesgo; "
        f"cierre proyectado {_cifra(m['proyeccion'], m['unidad'])} "
        f"({m['proyeccion'] / m['valor'] * 100:.0f} %)"
    )


async def correr_metas(pool: asyncpg.Pool, hoy: date) -> list[AlertaNueva]:
    """Evalúa el mes de ayer: el día 1 todavía avisa lo que se cumplió el último día del mes."""
    repo, alertas, datos = (
        RepositorioMetas(pool),
        RepositorioAlertas(pool),
        RepositorioConsulta(pool),
    )
    mes = (hoy - timedelta(days=1)).replace(day=1)
    nuevas: list[AlertaNueva] = []
    vigentes: list[str] = []
    for c in await repo.clientes_con_metas():
        for m in await avance_metas(pool, c["id"], mes, hoy):
            severidad = SEVERIDAD.get(m["estado"])
            if severidad is None:
                continue
            clave = f"meta:{m['id']}:{mes:%Y-%m}:{m['estado']}"
            vigentes.append(clave)
            if await repo.ya_avisada(clave):
                continue
            cuentas = await datos.cuentas_de_pagina(c["id"], m["plataforma"])
            red = NOMBRES_RED.get(m["plataforma"], m["plataforma"])
            titulo = _titulo(c["nombre"], red, m, mes)
            detalle = {
                "clave": clave,
                "red": m["plataforma"],
                "cliente_id": c["id"],
                "metrica": m["metrica"],
                "meta": m["valor"],
                "acumulado": m["acumulado"],
                "proyeccion": m["proyeccion"],
            }
            # La cuenta enlaza la alerta con su cliente en /admin/alertas.
            alerta_id = await alertas.crear(cuentas[0], "meta", severidad, titulo, detalle)
            nuevas.append(
                AlertaNueva(
                    alerta_id, c["nombre"], c["id"], red, "meta", severidad, titulo, detalle
                )
            )
    await repo.cerrar_avisos(vigentes)
    return nuevas
