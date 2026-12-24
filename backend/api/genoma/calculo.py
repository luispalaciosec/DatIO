"""Cálculo de hallazgos. Python puro, sin IA.

Cada publicación se divide por la mediana de su red y formato (1 = publicación típica); así
«con rostro» no se confunde con «es reel». Después se compara la mediana del grupo con el
atributo contra la del grupo sin él. El formato se compara contra la mediana de toda la red.
"""

import random
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from math import log
from statistics import median
from typing import Any

MIN_GRUPO = 8
MIN_FORMATO = 5  # con menos, la mediana del formato no sirve de referencia
MIN_MEDIANA_RED = 10
DIAS_MADURACION = 7
DIFERENCIA_MINIMA = 0.25
REMUESTREOS = 1000
MAX_FUNCIONA = 3
MAX_NO_FUNCIONA = 2
PRIMER_MES_PATRON = date(2027, 2, 1)  # antes no hay los 6 meses de historia que pide la spec


@dataclass(frozen=True)
class Post:
    id: int
    plataforma: str
    formato: str
    publicado_en: datetime
    interacciones: float
    atributos: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Hallazgo:
    plataforma: str
    atributo: str
    valor: str
    direccion: str  # 'funciona' | 'no_funciona'
    veces: float
    ic_inf: float
    ic_sup: float
    n_con: int
    n_sin: int
    publicaciones: tuple[int, ...]

    def con(self, **cambios: Any) -> "Hallazgo":
        return replace(self, **cambios)


def _intervalo(con: list[float], sin: list[float], semilla: str) -> tuple[float, float]:
    """IC 95 % de mediana(con)/mediana(sin) por bootstrap. Semilla fija: mismo dato, mismo
    resultado."""
    azar = random.Random(semilla)
    razones = []
    for _ in range(REMUESTREOS):
        abajo = median(azar.choices(sin, k=len(sin)))
        arriba = median(azar.choices(con, k=len(con)))
        razones.append(arriba / abajo if abajo > 0 else float("inf"))
    razones.sort()
    return razones[int(REMUESTREOS * 0.025)], razones[int(REMUESTREOS * 0.975) - 1]


def _comparar(
    posts: list[Post], valor_de: Callable[[Post], float], atributo: str, valor: Any
) -> Hallazgo | None:
    con = [p for p in posts if p.atributos[atributo] == valor]
    sin = [p for p in posts if p.atributos[atributo] != valor]
    if len(con) < MIN_GRUPO or len(sin) < MIN_GRUPO:
        return None
    v_con, v_sin = [valor_de(p) for p in con], [valor_de(p) for p in sin]
    base = median(v_sin)
    if base <= 0:
        return None
    veces = round(median(v_con) / base, 4)
    if abs(veces - 1) <= DIFERENCIA_MINIMA:
        return None
    nombre = "si" if valor is True else str(valor)
    inf, sup = _intervalo(v_con, v_sin, f"{posts[0].plataforma}|{atributo}|{nombre}")
    if not (inf > 1 if veces > 1 else sup < 1):
        return None
    return Hallazgo(
        posts[0].plataforma,
        atributo,
        nombre,
        "funciona" if veces > 1 else "no_funciona",
        veces,
        round(inf, 4),
        round(min(sup, 9999.0), 4),
        len(con),
        len(sin),
        tuple(p.id for p in sorted(con, key=valor_de, reverse=veces > 1)),
    )


def calcular(posts: list[Post], hoy: date, atributos: set[str]) -> list[Hallazgo]:
    """Todos los hallazgos que pasan las reglas, del más fuerte al más débil. `atributos` son
    los que se pueden usar; una publicación sin etiqueta no entra en esa comparación."""
    por_red: dict[str, list[Post]] = defaultdict(list)
    for p in posts:
        if (hoy - p.publicado_en.date()).days >= DIAS_MADURACION:
            por_red[p.plataforma].append(p)

    salida: list[Hallazgo] = []
    for red in por_red.values():
        mediana_red = median(p.interacciones for p in red)
        if mediana_red < MIN_MEDIANA_RED:
            continue
        por_formato: dict[str, list[float]] = defaultdict(list)
        for p in red:
            por_formato[p.formato].append(p.interacciones)
        tipica = {
            f: median(v) for f, v in por_formato.items() if len(v) >= MIN_FORMATO and median(v) > 0
        }

        def crudo(p: Post) -> float:
            return p.interacciones

        def relativo(p: Post, tipica: dict[str, float] = tipica) -> float:
            return p.interacciones / tipica[p.formato]

        for atributo in sorted(atributos):
            if atributo == "formato":
                grupo = [replace(p, atributos={"formato": p.formato}) for p in red]
                medida: Callable[[Post], float] = crudo
            else:
                grupo = [
                    p for p in red if p.formato in tipica and p.atributos.get(atributo) is not None
                ]
                medida = relativo
            valores = {p.atributos[atributo] for p in grupo} - {False}
            for valor in sorted(valores, key=str):
                h = _comparar(grupo, medida, atributo, valor)
                if h is not None:
                    salida.append(h)
    return sorted(salida, key=lambda h: -abs(log(max(h.veces, 0.01))))


def seleccionar(hallazgos: list[Hallazgo]) -> list[Hallazgo]:
    """Los que se muestran: hasta 3 a favor y 2 en contra, uno por atributo y red."""
    elegidos: list[Hallazgo] = []
    for direccion, tope in (("funciona", MAX_FUNCIONA), ("no_funciona", MAX_NO_FUNCIONA)):
        vistos: set[tuple[str, str]] = set()
        for h in hallazgos:
            clave = (h.plataforma, h.atributo)
            if h.direccion == direccion and clave not in vistos and len(vistos) < tope:
                vistos.add(clave)
                elegidos.append(h)
    return elegidos


def estado_hallazgo(mes: date, repetido: bool) -> str:
    return "patron" if repetido and mes >= PRIMER_MES_PATRON else "indicio"
