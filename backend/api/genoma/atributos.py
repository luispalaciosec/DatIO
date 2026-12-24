"""Catálogo de atributos: los que etiqueta la IA y los que salen de los datos."""

import json
import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError

ATRIBUTOS_IA = ("tema", "tono", "tiene_rostro", "tiene_texto_img", "tipo_cta")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


class EtiquetasInvalidasError(ValueError):
    """La IA respondió algo que no es una etiqueta del catálogo."""


class Etiquetas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tema: Literal["educativo", "promocional", "institucional", "fecha_especial", "testimonial"]
    tono: Literal["informativo", "emocional", "urgente", "aspiracional", "humoristico"]
    tiene_rostro: StrictBool
    tiene_texto_img: StrictBool
    tipo_cta: Literal["ninguno", "suave", "directo", "urgente"]


def extraer_json(texto: str) -> object:
    """JSON de la respuesta, con o sin bloque de código alrededor. ValueError si no hay."""
    limpio = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", texto)
    return json.loads(limpio)


def leer_etiquetas(texto: str) -> Etiquetas:
    try:
        return Etiquetas.model_validate(extraer_json(texto))
    except (ValueError, ValidationError) as e:
        raise EtiquetasInvalidasError(f"respuesta fuera del catálogo: {texto[:80]!r}") from e


def _franja(hora: int) -> str:
    if hora < 6:
        return "madrugada"
    if hora < 12:
        return "mañana"
    return "tarde" if hora < 18 else "noche"


def atributos_de_datos(publicado_en: datetime, caption: str | None, zona: str) -> dict[str, str]:
    local = publicado_en.astimezone(ZoneInfo(zona))
    n = len(caption or "")
    return {
        "dia": DIAS[local.weekday()],
        "franja": _franja(local.hour),
        "largo": "corto" if n <= 125 else "medio" if n <= 500 else "largo",
    }
