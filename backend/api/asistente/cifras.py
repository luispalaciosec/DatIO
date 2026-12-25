"""Comprueba que un texto de la IA solo contenga cifras y fechas que están en los datos."""

import re
from dataclasses import dataclass, field

from api.narrativa.hechos import _RE_NUM, MESES, _normalizar

_MES = "|".join(MESES)
_FECHA = re.compile(
    rf"\b(?:(\d{{1,2}})\s+(?:al?|y|hasta)\s+(?:el\s+)?)?(\d{{1,2}})\s+de\s+({_MES})\b", re.I
)
_SOLO_MES = re.compile(rf"\b({_MES})\b(?:\s+(?:de|del)\s+(\d{{4}}))?", re.I)
# Cantidades escritas con letras: esquivarían la comprobación.
_CANTIDAD = re.compile(
    r"\b(dobl\w+|tripl\w+|cu[aá]drupl\w+|duplic\w+|mitad|tercios?|por ciento|cien\w*|mil|miles"
    r"|mill[oó]n\w*|docenas?|decenas?)\b",
    re.I,
)
# Los datos dicen qué cambió, nunca por qué.
_CAUSA = re.compile(
    r"\b(porque|debido a\w*|gracias a\w*|provoc\w+|causad\w+|causó|a ra[ií]z de)\b", re.I
)


@dataclass
class _Cifras:
    dias: set[tuple[int, str]] = field(default_factory=set)
    meses: set[str] = field(default_factory=set)
    anios: set[float] = field(default_factory=set)
    numeros: set[tuple[float, bool]] = field(default_factory=set)  # (valor, es porcentaje)


def _extraer(texto: str) -> _Cifras:
    c = _Cifras()

    def fecha(m: re.Match[str]) -> str:
        mes = m[3].lower()
        c.dias.update((int(d), mes) for d in (m[1], m[2]) if d)
        return f" {mes} "

    def solo_mes(m: re.Match[str]) -> str:
        c.meses.add(m[1].lower())
        if m[2]:
            c.anios.add(float(m[2]))
        return " "

    resto = _SOLO_MES.sub(solo_mes, _FECHA.sub(fecha, texto))
    for m in _RE_NUM.finditer(resto):
        valor = _normalizar(m[0])
        if valor is not None:
            c.numeros.add((valor, resto[m.end() :].lstrip().startswith("%")))
    return c


def cifras_ajenas(texto: str, datos: str) -> list[str]:
    """Lo que el texto dice y los datos no respaldan. Lista vacía = se puede publicar."""
    t, d = _extraer(texto), _extraer(datos)
    ajenas = [f"{dia} de {mes}" for dia, mes in t.dias - d.dias]
    ajenas += sorted(t.meses - d.meses)
    ajenas += [str(a) for a in t.anios - d.anios]
    # Un año suelto («en 2026») vale si los datos hablan de ese año.
    ajenas += [str(n) for n, pct in t.numeros - d.numeros if pct or n not in d.anios]
    ajenas += [m[0] for r in (_CANTIDAD, _CAUSA) for m in r.finditer(texto)]
    return ajenas
