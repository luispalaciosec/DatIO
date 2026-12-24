"""Correo al equipo cuando la API lanza un error no controlado o el cron se cae.

Complementa a Sentry (que necesita su propia cuenta) usando Resend, ya configurado. Reglas:
  * nunca viajan secretos ni datos personales: solo la plantilla de la ruta (sin query ni
    parámetros) y el mensaje del error pasado por limpiar_texto
  * un mismo error avisa como máximo una vez por hora, y hay un tope global por hora
  * un fallo al avisar solo se registra: nunca tapa el error original
No cubre que el servidor esté apagado del todo: un proceso caído no puede avisar de sí mismo.
"""

import asyncio
import html
import logging
import time
import traceback
from collections import deque

import asyncpg
import httpx

from api.alertas.repositorio import RepositorioAlertas
from api.config import Configuracion
from api.observabilidad import limpiar_texto

log = logging.getLogger(__name__)
API = "https://api.resend.com/emails"
SEGUNDOS_VENTANA = 3600.0
MAXIMO_POR_VENTANA = 10


class LimitadorAvisos:
    """Una firma por ventana y un tope global, para que una caída no llene el correo."""

    def __init__(
        self, segundos: float = SEGUNDOS_VENTANA, maximo: int = MAXIMO_POR_VENTANA
    ) -> None:
        self.segundos = segundos
        self.maximo = maximo
        self._enviados: deque[tuple[float, str]] = deque()

    def permitir(self, firma: str, ahora: float | None = None) -> bool:
        t = ahora if ahora is not None else time.monotonic()
        while self._enviados and t - self._enviados[0][0] >= self.segundos:
            self._enviados.popleft()
        if len(self._enviados) >= self.maximo or any(f == firma for _, f in self._enviados):
            return False
        self._enviados.append((t, firma))
        return True


def _origen(error: BaseException) -> str:
    """Última línea de código propio en la traza (archivo:línea función)."""
    marcos = traceback.extract_tb(error.__traceback__)
    propios = [m for m in marcos if "/api/" in m.filename and "site-packages" not in m.filename]
    if not propios:
        return "origen desconocido"
    m = propios[-1]
    return f"api/{m.filename.rsplit('/api/', 1)[1]}:{m.lineno} {m.name}"


def renderizar_aviso(componente: str, donde: str, error: BaseException) -> str:
    e = html.escape
    mensaje = limpiar_texto(str(error))[:300] or "sin mensaje"
    return (
        '<div style="font-family:Inter,system-ui,sans-serif;max-width:640px;color:#1f1f2e">'
        f'<h1 style="font-weight:300;font-size:22px">DatIO: falló {e(componente)}</h1>'
        f"<p><strong>Dónde:</strong> {e(donde)}<br>"
        f"<strong>Error:</strong> {e(type(error).__name__)}: {e(mensaje)}<br>"
        f"<strong>Código:</strong> {e(_origen(error))}</p>"
        '<p style="color:#71717a">El detalle completo está en los logs de Railway. '
        "Si el mismo error se repite, no se avisa de nuevo hasta dentro de una hora.</p></div>"
    )


class AvisadorFallos:
    def __init__(self, config: Configuracion, limitador: LimitadorAvisos | None = None) -> None:
        self._config = config
        self._limitador = limitador or LimitadorAvisos()
        self._equipo: list[str] = []
        self._tareas: set[asyncio.Task[bool]] = set()

    async def cargar_destinatarios(self, pool: asyncpg.Pool) -> None:
        """Se guardan en memoria: cuando lo que falla es la base, ya no se podrían consultar."""
        try:
            async with asyncio.timeout(5):
                self._equipo = await RepositorioAlertas(pool).correos_equipo()
        except Exception:
            log.warning("No se pudieron leer los destinatarios de avisos de fallo", exc_info=True)

    @property
    def destinatarios(self) -> list[str]:
        return list(dict.fromkeys([*self._equipo, *self._config.alertas_destinatarios_extra]))

    def programar(self, componente: str, donde: str, error: BaseException) -> None:
        """Avisa en segundo plano: la respuesta 500 no espera al correo."""
        tarea = asyncio.create_task(self.avisar(componente, donde, error))
        self._tareas.add(tarea)
        tarea.add_done_callback(self._tareas.discard)

    async def avisar(self, componente: str, donde: str, error: BaseException) -> bool:
        if not self._config.resend_api_key or not self.destinatarios:
            return False
        if not self._limitador.permitir(f"{donde}|{type(error).__name__}"):
            return False
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                r = await http.post(
                    API,
                    json={
                        "from": self._config.correo_remitente,
                        "to": self.destinatarios,
                        "subject": f"DatIO · falló {componente} · {type(error).__name__}",
                        "html": renderizar_aviso(componente, donde, error),
                    },
                    headers={"Authorization": f"Bearer {self._config.resend_api_key}"},
                )
        except Exception:
            log.exception("No se pudo enviar el aviso de fallo")
            return False
        if r.status_code >= 400:
            log.error("Resend rechazó el aviso de fallo: %s %s", r.status_code, r.text[:300])
            return False
        return True
