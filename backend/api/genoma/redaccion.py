"""Texto de los hallazgos. Las reglas siempre producen un texto; la IA solo lo reescribe y
propone ideas, y su salida se descarta entera si trae una cifra ajena o afirma una causa."""

import re

from api.genoma.atributos import extraer_json
from api.genoma.calculo import Hallazgo
from api.narrativa.hechos import _RE_NUM, _normalizar

RED = {"meta_ig": "Instagram", "tiktok": "TikTok"}
FRASES: dict[tuple[str, str], str] = {
    ("tema", "educativo"): "de tema educativo",
    ("tema", "promocional"): "de tema promocional",
    ("tema", "institucional"): "de tema institucional",
    ("tema", "fecha_especial"): "de fechas especiales",
    ("tema", "testimonial"): "con testimonios",
    ("tono", "informativo"): "de tono informativo",
    ("tono", "emocional"): "de tono emocional",
    ("tono", "urgente"): "de tono urgente",
    ("tono", "aspiracional"): "de tono aspiracional",
    ("tono", "humoristico"): "de tono humorístico",
    ("tiene_rostro", "si"): "con rostro en la portada",
    ("tiene_texto_img", "si"): "con texto sobre la imagen",
    ("tipo_cta", "ninguno"): "sin llamado a la acción",
    ("tipo_cta", "suave"): "con un llamado a la acción suave",
    ("tipo_cta", "directo"): "con un llamado a la acción directo",
    ("tipo_cta", "urgente"): "con un llamado a la acción urgente",
    ("largo", "corto"): "con texto corto",
    ("largo", "medio"): "con texto de largo medio",
    ("largo", "largo"): "con texto largo",
    ("formato", "reel"): "en formato reel",
    ("formato", "carrusel"): "en formato carrusel",
    ("formato", "imagen"): "de imagen única",
    ("formato", "video"): "en video",
}
_RE_CAUSA = re.compile(
    r"\b(caus\w+|porque|debido a|gracias a|provoc\w+|genera(n|r|ndo)?|logr\w+|garantiz\w+"
    r"|hace que)\b",
    re.I,
)
# Cantidades escritas con letras: esquivarían la validación de cifras.
_RE_CANTIDAD = re.compile(
    r"\b(dobl\w+|tripl\w+|cu[aá]druple|mitad|tercio|duplic\w+|por ciento|cien\w*|mil)\b", re.I
)

INSTRUCCIONES = (
    "Eres analista de contenido de una agencia en Ecuador. Recibes hallazgos ya calculados, uno "
    "por línea. Devuelve solo un objeto JSON con dos claves: «hallazgos», una lista con cada "
    "línea reescrita en una frase clara, en el mismo orden y la misma cantidad; e «ideas», una "
    "lista de exactamente 3 propuestas de contenido para el próximo mes, de una frase cada una, "
    "basadas solo en esos hallazgos. REGLAS ESTRICTAS: en «hallazgos» conserva todas las cifras "
    "tal como están escritas y no agregues ninguna; en «ideas» no escribas cifras. Usa el verbo "
    "«coincidir»; nunca digas que algo causa, genera, logra o provoca un resultado. No inventes "
    "productos, promociones ni datos de la marca. Español de Ecuador, sin adjetivos de relleno."
)


def frase(h: Hallazgo) -> str:
    if h.atributo == "dia":
        return f"del {h.valor}" if h.valor != "domingo" else "del domingo"
    if h.atributo == "franja":
        return f"de la {h.valor}"
    return FRASES.get((h.atributo, h.valor), f"con {h.atributo} «{h.valor}»")


def texto_por_reglas(h: Hallazgo) -> str:
    if h.direccion == "funciona":
        cuanto = f"{h.veces:.1f}".replace(".", ",") + " veces las interacciones"
    else:
        cuanto = f"un {round((1 - h.veces) * 100)} % menos de interacciones"
    frente = "del resto de formatos" if h.atributo == "formato" else "de las demás de su formato"
    if h.direccion == "no_funciona":
        frente = frente.replace("del ", "que el ", 1).replace("de las", "que las", 1)
    return (
        f"En {RED.get(h.plataforma, h.plataforma)}, publicar contenido {frase(h)} coincide con "
        f"{cuanto} {frente} ({h.n_con} publicaciones)."
    )


def ideas_por_reglas(hallazgos: list[Hallazgo]) -> list[str]:
    ideas = [
        f"Programar más contenido {frase(h)} en {RED.get(h.plataforma, h.plataforma)} y comparar "
        "el resultado al cierre del mes."
        for h in hallazgos
        if h.direccion == "funciona"
    ]
    ideas += [
        f"Probar una alternativa al contenido {frase(h)} en {RED.get(h.plataforma, h.plataforma)}."
        for h in hallazgos
        if h.direccion == "no_funciona"
    ]
    return ideas[:3]


def _cifras(texto: str) -> list[float | None]:
    return sorted((_normalizar(t) for t in _RE_NUM.findall(texto)), key=str)


def leer_redaccion(salida: str, bases: list[str]) -> tuple[list[str], list[str]] | None:
    """(hallazgos, ideas) si la salida cumple todas las reglas; None si hay que usar las bases."""
    try:
        datos = extraer_json(salida)
    except ValueError:
        return None
    if not isinstance(datos, dict):
        return None
    textos, ideas = datos.get("hallazgos"), datos.get("ideas")
    if not isinstance(textos, list) or not isinstance(ideas, list):
        return None
    if len(textos) != len(bases) or len(ideas) != 3:
        return None
    todos = [*textos, *ideas]
    if not all(isinstance(t, str) and 0 < len(t.strip()) <= 400 for t in todos):
        return None
    if any(_RE_CAUSA.search(t) or _RE_CANTIDAD.search(t) for t in todos):
        return None
    if any("coincid" not in t.lower() for t in textos):
        return None
    if any(_cifras(t) != _cifras(b) for t, b in zip(textos, bases, strict=True)):
        return None
    if any(_RE_NUM.search(i) for i in ideas):
        return None
    return [t.strip() for t in textos], [i.strip() for i in ideas]
