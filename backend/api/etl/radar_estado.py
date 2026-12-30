"""Estado de cada competidor en el radar. Lo comparten la captura, las alertas y la ficha.

Apify cobra también los intentos sobre un perfil que no existe, así que un perfil que falla en
dos días distintos deja de consultarse hasta que alguien corrija (o vuelva a guardar) su usuario.
"""

from datetime import date
from typing import Literal

MAX_FALLOS = 2
REDES_SIN_RADAR = ("linkedin", "youtube")  # se pueden cargar, pero aún no hay actor de Apify
MOTIVOS_SERVICIO = ("apify", "sin_credito")  # no son culpa del perfil: no lo pausan

Motivo = Literal["no_existe", "sin_datos", "apify", "sin_credito"]
Estado = Literal["sin_soporte", "pendiente", "ok", "fallo", "pausado", "sin_servicio"]

TEXTO_MOTIVO: dict[str, str] = {
    "no_existe": "no existe",
    "sin_datos": "no devuelve datos (mal escrito, privado o borrado)",
    "apify": "Apify no respondió bien",
    "sin_credito": "se acabó el crédito de Apify",
}


def estado_radar(
    plataforma: str,
    fallos: int,
    motivo: str | None,
    ultimo: date | None,
    por_capturar: bool = False,
) -> Estado:
    if plataforma in REDES_SIN_RADAR:
        return "sin_soporte"
    if fallos >= MAX_FALLOS:
        return "pausado"
    if motivo in MOTIVOS_SERVICIO:
        return "sin_servicio"
    if motivo is not None:
        return "fallo"
    return "ok" if ultimo is not None and not por_capturar else "pendiente"
