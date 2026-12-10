"""Correo semanal de cuentas en riesgo (B) al equipo, vía Resend. Interno: nunca al cliente."""

import html
import logging
from typing import Any

import httpx

from api.config import Configuracion
from api.riesgo.servicio import EvaluacionRiesgo

log = logging.getLogger(__name__)
API = "https://api.resend.com/emails"
COLOR = {"rojo": "#dc2626", "amarillo": "#f59e0b", "verde": "#16a34a"}
FLECHA = {"empeoró": "▲ empeoró", "mejoró": "▼ mejoró", "igual": "= igual", "nuevo": "nuevo"}

ESTILO_CAJA = "border:1px solid #e9e9ec;border-radius:14px;padding:12px 14px;margin:8px 0"
ESTILO_ETIQUETA = (
    "display:inline-block;color:#fff;font-size:11px;padding:2px 8px;"
    "border-radius:999px;margin-right:8px;background:"
)


def renderizar_riesgo(evaluaciones: list[EvaluacionRiesgo], semana: str) -> str:
    e = html.escape
    rojas = sum(1 for x in evaluaciones if x.nivel == "rojo")
    amarillas = sum(1 for x in evaluaciones if x.nivel == "amarillo")
    partes = [
        '<div style="font-family:Inter,system-ui,sans-serif;max-width:640px;'
        'margin:0 auto;color:#1f1f2e">',
        '<h1 style="font-weight:300;font-size:24px">Dat<span style="color:#0EA5E9">IO</span>'
        f" · cuentas en riesgo · semana del {e(semana)}</h1>",
        f'<p style="color:#71717a">{rojas} en rojo y {amarillas} en amarillo de '
        f"{len(evaluaciones)} marcas. Llama primero a las de arriba, antes de que te llamen. "
        "Uso interno: no reenviar al cliente.</p>",
    ]
    for x in evaluaciones:
        color = COLOR.get(x.nivel, "#64748b")
        anterior = "" if x.puntaje_anterior is None else f" (antes {x.puntaje_anterior})"
        partes.append(
            f'<div style="{ESTILO_CAJA}">'
            f'<span style="{ESTILO_ETIQUETA}{color}">{e(x.nivel)} · {x.puntaje}</span>'
            f'<strong style="font-weight:500">{e(x.cliente)}</strong>'
            f'<span style="font-size:12px;color:#71717a;margin-left:8px">'
            f"{e(FLECHA.get(x.tendencia, x.tendencia))}{e(anterior)}</span>"
        )
        if x.senales:
            partes.append('<ul style="margin:8px 0 0;padding-left:18px;font-size:14px">')
            partes.extend(f"<li>{e(s.texto)}</li>" for s in x.senales)
            partes.append("</ul>")
        else:
            partes.append(
                '<div style="margin-top:6px;font-size:14px;color:#71717a">Sin señales.</div>'
            )
        partes.append("</div>")
    partes.append("</div>")
    return "".join(partes)


async def enviar_riesgo(
    config: Configuracion,
    destinatarios: list[str],
    evaluaciones: list[EvaluacionRiesgo],
    semana: str,
) -> bool:
    if not evaluaciones:
        return False
    if not config.resend_api_key:
        log.info("RESEND_API_KEY no configurada: ranking de riesgo solo en el log")
        return False
    if not destinatarios:
        log.warning("Sin destinatarios para el ranking de riesgo (usuarios de equipo activos)")
        return False
    rojas = sum(1 for x in evaluaciones if x.nivel == "rojo")
    asunto = f"DatIO · cuentas en riesgo · {rojas} en rojo · semana del {semana}"
    cuerpo: dict[str, Any] = {
        "from": config.correo_remitente,
        "to": destinatarios,
        "subject": asunto,
        "html": renderizar_riesgo(evaluaciones, semana),
    }
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(
            API, json=cuerpo, headers={"Authorization": f"Bearer {config.resend_api_key}"}
        )
    if r.status_code >= 400:
        log.error("Resend rechazó el ranking de riesgo: %s %s", r.status_code, r.text[:300])
        return False
    return True
