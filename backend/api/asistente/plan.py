"""Lista cerrada de consultas y lectura del plan que propone la IA."""

import logging
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, model_validator

from api.asistente.alcance import Red
from api.genoma.atributos import extraer_json

log = logging.getLogger(__name__)

MAX_CONSULTAS = 4
MAX_METRICAS = 8
MAX_DIAS = 800


class _Periodo(BaseModel):
    red: str
    desde: date
    hasta: date

    @model_validator(mode="after")
    def _rango(self) -> "_Periodo":
        if not 0 <= (self.hasta - self.desde).days <= MAX_DIAS:
            raise ValueError("rango inválido")
        return self


class Resumen(_Periodo):
    tipo: Literal["resumen"]
    metricas: list[str] = Field(min_length=1)
    comparar_desde: date | None = None
    comparar_hasta: date | None = None


class Evolucion(_Periodo):
    tipo: Literal["evolucion"]
    metrica: str
    granularidad: Literal["dia", "semana", "mes"] = "semana"


class Publicaciones(_Periodo):
    tipo: Literal["publicaciones"]
    metrica: Literal[
        "interacciones",
        "alcance",
        "impresiones",
        "me_gusta",
        "comentarios",
        "compartidos",
        "guardados",
        "reproducciones_video",
    ] = "interacciones"
    orden: Literal["mejores", "peores"] = "mejores"
    formato: str | None = None
    cuantas: int = Field(default=5, ge=1, le=10)


class Metas(BaseModel):
    tipo: Literal["metas"]
    red: str
    mes: str = Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")


class Competencia(BaseModel):
    tipo: Literal["competencia"]
    red: str


Consulta = Resumen | Evolucion | Publicaciones | Metas | Competencia
_ADAPTADOR: TypeAdapter[Consulta] = TypeAdapter(Annotated[Consulta, Field(discriminator="tipo")])


def _permitida(c: Consulta, redes: dict[str, Red]) -> bool:
    red = redes.get(c.red)
    if red is None:
        return False
    if isinstance(c, Resumen):
        c.metricas = list(dict.fromkeys(m for m in c.metricas if m in red.metricas))[:MAX_METRICAS]
        return bool(c.metricas)
    if isinstance(c, Evolucion):
        return c.metrica in red.metricas
    if isinstance(c, Publicaciones):
        return red.publicaciones and (c.formato is None or c.formato in red.tipos)
    return red.metas if isinstance(c, Metas) else red.competencia is not None


def leer_plan(salida: str, redes: dict[str, Red]) -> list[Consulta] | None:
    """Consultas válidas dentro del alcance del reporte. None si la IA no devolvió un plan."""
    try:
        datos = extraer_json(salida)
    except ValueError:
        return None
    if not isinstance(datos, dict) or not isinstance(datos.get("consultas"), list):
        return None
    plan: list[Consulta] = []
    for item in datos["consultas"]:
        try:
            c = _ADAPTADOR.validate_python(item)
        except ValidationError:
            log.info("asistente: consulta fuera del catálogo")
            continue
        if _permitida(c, redes):
            plan.append(c)
    return plan[:MAX_CONSULTAS]
