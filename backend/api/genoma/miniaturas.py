"""Miniaturas: los enlaces de Meta y TikTok llevan fecha de caducidad. Los de TikTok se
renuevan solos cada noche (se releen todos los videos); los de Instagram solo durante los 28
días de re-sync, así que para publicaciones más viejas se pide un enlace nuevo a la API."""

import re
from datetime import datetime, timedelta

from api.config import Configuracion
from api.etl.conectores.meta_publicaciones import ConectorMetaIGPublicaciones
from api.etl.repositorio import Cuenta, RepositorioETL

_RE_META = re.compile(r"[?&]oe=([0-9A-Fa-f]{8})\b")
_RE_TIKTOK = re.compile(r"[?&]x-expires=(\d+)")


def miniatura_vencida(url: str | None, ahora: datetime) -> bool:
    if not url:
        return True
    limite = (ahora + timedelta(minutes=10)).timestamp()
    if m := _RE_META.search(url):
        return int(m[1], 16) < limite
    if m := _RE_TIKTOK.search(url):
        return int(m[1]) < limite
    return False


async def pedir_miniatura(
    cuenta: Cuenta, id_externo: str, repo: RepositorioETL, config: Configuracion
) -> str | None:
    """Enlace vigente desde la API de la red. None si la red no permite pedirlo suelto."""
    if cuenta.plataforma != "meta_ig":
        return None
    conector = ConectorMetaIGPublicaciones(cuenta, repo, {}, config)
    datos = await conector.get(
        id_externo, await conector.token_acceso(), fields="thumbnail_url,media_url"
    )
    url = datos.get("thumbnail_url") or datos.get("media_url")
    return str(url) if url else None
