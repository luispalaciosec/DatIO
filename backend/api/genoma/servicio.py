"""Informe mensual del Genoma y su corrida nocturna."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, timedelta

import asyncpg

from api.config import Configuracion
from api.genoma.atributos import ATRIBUTOS_IA, atributos_de_datos
from api.genoma.calculo import DIAS_MADURACION, Post, calcular, estado_hallazgo, seleccionar
from api.genoma.clasificar import clasificar_pendientes
from api.genoma.redaccion import (
    INSTRUCCIONES,
    ideas_por_reglas,
    leer_redaccion,
    texto_por_reglas,
)
from api.genoma.repositorio import MIN_REVISADAS, RepositorioGenoma
from api.llm.repositorio import RepositorioLLM
from api.llm.router import completar
from api.observabilidad import limpiar_texto

log = logging.getLogger(__name__)

ATRIBUTOS_DATOS = frozenset({"formato", "largo", "dia", "franja"})
ACUERDO_MINIMO = 0.8
PROPORCION_CLASIFICADA = 0.8  # con menos, el informe del mes espera a la noche siguiente


@dataclass
class ResumenGenoma:
    cliente: str
    clasificadas: int = 0
    fallidas: int = 0
    sin_miniatura: int = 0
    detenido: bool = False
    informe: bool = False


def atributos_usables(revisadas: int, acuerdos: dict[str, float]) -> set[str]:
    """Con la revisión completa, solo los atributos donde la IA acierta. Antes se usan todos,
    pero ese informe queda como preliminar y no lo ve el cliente."""
    if revisadas < MIN_REVISADAS:
        return {*ATRIBUTOS_DATOS, *ATRIBUTOS_IA}
    confiables = {k for k in ATRIBUTOS_IA if acuerdos.get(k, 0) >= ACUERDO_MINIMO}
    return {*ATRIBUTOS_DATOS, *confiables}


async def generar_informe(
    pool: asyncpg.Pool, config: Configuracion, cliente_id: int, hoy: date
) -> None:
    repo = RepositorioGenoma(pool)
    mes = hoy.replace(day=1)
    revisadas, acuerdos = await repo.acuerdos(cliente_id)
    filas = await repo.publicaciones(cliente_id, hoy)
    posts = [
        Post(
            f["id"],
            f["plataforma"],
            f["formato"],
            f["publicado_en"],
            float(f["interacciones"]),
            {
                **atributos_de_datos(f["publicado_en"], f["caption"], config.zona_horaria),
                **{k: f[k] for k in ATRIBUTOS_IA},
            },
        )
        for f in filas
    ]
    # Varios segundos de CPU: fuera del bucle de eventos para no congelar la API.
    todos = await asyncio.to_thread(calcular, posts, hoy, atributos_usables(revisadas, acuerdos))
    elegidos = seleccionar(todos)
    bases = [texto_por_reglas(h) for h in elegidos]
    textos, ideas, fuente = bases, ideas_por_reglas(elegidos), "reglas"
    if elegidos:
        try:
            salida = await completar(
                "narrativa",
                [
                    {"role": "system", "content": INSTRUCCIONES},
                    {"role": "user", "content": "\n".join(bases)},
                ],
                config,
                RepositorioLLM(pool),
                cliente_id,
                max_tokens=8000,
            )
            redaccion = leer_redaccion(salida, bases)
            if redaccion is not None:
                textos, ideas = redaccion
                fuente = "ia"
            else:
                log.warning("genoma: redacción de la IA descartada (cliente %s)", cliente_id)
        except Exception as e:  # sin clave, sin red: quedan los textos por reglas
            log.info("genoma: redacción sin IA: %s", limpiar_texto(str(e))[:120])

    maduras = sum((hoy - p.publicado_en.date()).days >= DIAS_MADURACION for p in posts)
    previas = await repo.claves_mes(cliente_id, (mes - timedelta(days=1)).replace(day=1))
    guardar = []
    for h in todos:
        repetido = (h.plataforma, h.atributo, h.valor, h.direccion) in previas
        orden = elegidos.index(h) if h in elegidos else None
        texto = textos[orden] if orden is not None else None
        guardar.append((h, estado_hallazgo(mes, repetido), orden, texto))
    await repo.guardar_informe(
        cliente_id, mes, guardar, ideas, fuente, revisadas >= MIN_REVISADAS, maduras
    )


async def correr_genoma(
    pool: asyncpg.Pool, config: Configuracion, hoy: date, solo: int | None = None
) -> list[ResumenGenoma]:
    """Cada noche clasifica lo nuevo; el informe se calcula una vez al mes (o a mano desde el
    admin), en cuanto la mayoría de las publicaciones está clasificada."""
    repo = RepositorioGenoma(pool)
    salida = []
    for marca in await repo.marcas_activas():
        if solo is not None and marca["id"] != solo:
            continue
        r = ResumenGenoma(marca["nombre"])
        salida.append(r)
        try:
            c = await clasificar_pendientes(pool, config, marca["id"], hoy)
            r.clasificadas, r.fallidas = c.clasificadas, c.fallidas
            r.sin_miniatura, r.detenido = c.sin_miniatura, c.detenido
            if await repo.tiene_informe(marca["id"], hoy.replace(day=1)):
                continue
            pubs = await repo.publicaciones(marca["id"], hoy)
            listas = sum(bool(p["clasificada"]) for p in pubs)
            if pubs and listas / len(pubs) >= PROPORCION_CLASIFICADA:
                await generar_informe(pool, config, marca["id"], hoy)
                r.informe = True
        except Exception:
            log.exception("genoma falló para la marca %s", marca["id"])
            r.detenido = True
    return salida
