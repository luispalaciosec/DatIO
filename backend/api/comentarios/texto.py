"""Tapa datos personales antes de guardar un comentario o enviarlo a la IA."""

import re

_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_MENCION = re.compile(r"(?<!\w)@[\w.]*\w")
# Cédulas, teléfonos, cuentas y tarjetas: 7 dígitos o más, con espacios, puntos o guiones.
_NUMERO = re.compile(r"\+?\(?\d(?:[\s().-]{0,2}\d){6,}")


def enmascarar(texto: str) -> str:
    texto = _CORREO.sub("[correo]", texto)
    texto = _MENCION.sub("@usuario", texto)
    return _NUMERO.sub("[número]", texto)
