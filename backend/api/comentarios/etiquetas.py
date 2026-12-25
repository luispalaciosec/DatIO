"""Catálogo de etiquetas y lectura de la respuesta de la IA."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError

from api.genoma.atributos import extraer_json

log = logging.getLogger(__name__)

SENTIMIENTOS = ("positivo", "neutro", "negativo")
CAMPOS = ("sentimiento", "tema", "requiere_respuesta")


class Etiquetas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sentimiento: Literal["positivo", "neutro", "negativo"]
    tema: Literal["queja", "pregunta", "elogio", "spam", "otro"]
    requiere_respuesta: StrictBool


def leer_lote(salida: str, cuantos: int) -> dict[int, Etiquetas]:
    """Etiquetas por número de comentario. Lo inválido, repetido o inventado se descarta: ese
    comentario queda pendiente para la noche siguiente y no estropea el resto del lote."""
    try:
        datos = extraer_json(salida)
    except ValueError:
        log.warning("comentarios: la IA no devolvió JSON")
        return {}
    if not isinstance(datos, list):
        return {}
    leidas: dict[int, Etiquetas] = {}
    repetidos: set[int] = set()
    for item in datos:
        if not isinstance(item, dict):
            continue
        n = item.pop("n", None)
        if type(n) is not int or not 1 <= n <= cuantos:
            continue
        if n in leidas:
            repetidos.add(n)
            continue
        try:
            leidas[n] = Etiquetas.model_validate(item)
        except ValidationError:
            log.warning("comentarios: etiqueta fuera del catálogo")
    return {n: e for n, e in leidas.items() if n not in repetidos}
