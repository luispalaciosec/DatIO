"""Propuestas de envío: un agente propone y solo una persona del equipo envía."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import asyncpg
import httpx
import pytest

from api.propuestas import servicio as mod_servicio
from api.reportes import envio as mod_envio
from api.reportes.envio import enviar_reporte
from api.reportes.repositorio import RepositorioReportes
from tests.conftest import ClientePrueba, pdf_valido, requiere_db, token_para
from tests.test_estreno import _borrar_instancia, _instancia_de_prueba
from tests.test_mcp import _error, _llave, _usar

pytestmark = requiere_db
PERMISO = ["write:propuestas"]
OCTUBRE = {"mes": "2026-10", "motivo": "El cliente pidió el reporte por teléfono"}


@dataclass
class Correos:
    al_cliente: list[list[str]] = field(default_factory=list)
    al_equipo: list[str] = field(default_factory=list)
    falla: str | None = None
    excepcion: Exception | None = None


@pytest.fixture
async def correos(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    config: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Correos]:
    """Cliente con reporte y un usuario. Ningún correo sale de verdad."""
    c = Correos()

    async def pdf(url: str, timeout_ms: int = 0) -> bytes:
        await asyncio.sleep(0.05)
        return pdf_valido()

    async def enviar(
        cfg: Any, para: list[str], asunto: str, html: str, adjunto: Any = None
    ) -> tuple[bool, str | None]:
        c.al_cliente.append(para)
        if c.excepcion:
            raise c.excepcion
        return c.falla is None, c.falla

    async def avisar(cfg: Any, para: list[str], asunto: str, html: str) -> tuple[bool, str | None]:
        c.al_equipo.append(html)
        return True, None

    monkeypatch.setattr(mod_envio.render, "generar_pdf", pdf)
    monkeypatch.setattr(mod_envio, "enviar", enviar)
    monkeypatch.setattr(mod_servicio, "enviar", avisar)
    app = http._transport.app  # type: ignore[attr-defined]
    app.state.config = config.model_copy(
        update={"resend_api_key": "re_test", "pdf_secret": "x" * 32, "llm_modelos": {}}
    )
    plantilla = await _instancia_de_prueba(pool, cliente_a.id)
    yield c
    await pool.execute("DELETE FROM narrativas WHERE cliente_id = $1", cliente_a.id)
    await _borrar_instancia(pool, plantilla)


async def _proponer(http: httpx.AsyncClient, llave: str, **args: Any) -> dict[str, Any]:
    r = await _usar(http, llave, "propose_report_send", **{**OCTUBRE, **args})
    assert r["isError"] is False, r
    return dict(r["structuredContent"])


def _con(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_para(email)}"}


async def _pendientes(http: httpx.AsyncClient, equipo: str, cliente: int) -> list[dict[str, Any]]:
    r = await http.get("/admin/propuestas", headers=_con(equipo))
    assert r.status_code == 200, r.text
    return [p for p in r.json() if p["cliente_id"] == cliente]


async def _aprobar(
    http: httpx.AsyncClient, equipo: str, propuesta: int, para: list[str]
) -> httpx.Response:
    return await http.post(
        f"/admin/propuestas/{propuesta}/aprobar",
        json={"destinatarios": para},
        headers=_con(equipo),
    )


async def _estado(pool: asyncpg.Pool, propuesta: int) -> str:
    return str(await pool.fetchval("SELECT estado FROM propuestas_envio WHERE id = $1", propuesta))


async def test_proponer_no_envia_y_una_persona_aprueba(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = await _proponer(http, llave)
    assert p["estado"] == "pendiente_de_aprobacion" and p["enlace"].endswith("/admin/alertas")
    assert correos.al_cliente == [] and len(correos.al_equipo) == 1
    assert OCTUBRE["motivo"] in correos.al_equipo[0]

    una = (await _pendientes(http, usuario_equipo, cliente_a.id))[0]
    assert (una["id"], una["periodo"], una["motivo"]) == (p["id"], "2026-10-01", OCTUBRE["motivo"])
    assert una["destinatarios"] == [cliente_a.email] and una["ultimo_envio"] is None
    assert (una["llave"], una["persona"]) == ("Prueba", usuario_equipo)

    r = await _aprobar(http, usuario_equipo, p["id"], [cliente_a.email])
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "enviado"
    assert correos.al_cliente == [[cliente_a.email]]
    assert await _estado(pool, p["id"]) == "enviada"
    assert await _pendientes(http, usuario_equipo, cliente_a.id) == []
    # Una propuesta decidida no se vuelve a decidir.
    assert (await _aprobar(http, usuario_equipo, p["id"], [cliente_a.email])).status_code == 409
    assert len(correos.al_cliente) == 1

    filas = await pool.fetch(
        "SELECT accion, canal, persona, nivel, aprobada_por FROM auditoria "
        "WHERE cliente_id = $1 ORDER BY id",
        cliente_a.id,
    )
    assert [tuple(f) for f in filas] == [
        ("propose_report_send", "mcp", usuario_equipo, 3, None),
        ("approve_report_send", "panel", usuario_equipo, 3, usuario_equipo),
        ("send_report", "panel", usuario_equipo, 3, usuario_equipo),
    ]


async def test_ni_la_llave_ni_el_cliente_aprueban(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = await _proponer(http, llave)
    ruta = f"/admin/propuestas/{p['id']}"
    for cabecera, codigo in (
        ({"Authorization": f"Bearer {llave}"}, 401),
        (_con(cliente_a.email), 403),
        ({}, 401),
    ):
        cuerpo = {"destinatarios": [cliente_a.email]}
        r = await http.post(f"{ruta}/aprobar", json=cuerpo, headers=cabecera)
        assert r.status_code == codigo
        assert (await http.post(f"{ruta}/rechazar", headers=cabecera)).status_code == codigo
        assert (await http.get("/admin/propuestas", headers=cabecera)).status_code == codigo
    assert await _estado(pool, p["id"]) == "pendiente" and correos.al_cliente == []


async def test_rechazar_vencer_y_revocar(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    para = [cliente_a.email]
    rechazada = (await _proponer(http, llave))["id"]
    ruta = f"/admin/propuestas/{rechazada}/rechazar"
    assert (await http.post(ruta, headers=_con(usuario_equipo))).status_code == 200
    assert (await _aprobar(http, usuario_equipo, rechazada, para)).status_code == 409

    vencida = (await _proponer(http, llave))["id"]
    horas = await pool.fetchval(
        "SELECT extract(epoch FROM vence_en - creada_en) / 3600 FROM propuestas_envio "
        "WHERE id = $1",
        vencida,
    )
    assert round(horas) == 24
    await pool.execute("UPDATE propuestas_envio SET vence_en = NOW() WHERE id = $1", vencida)
    assert await _pendientes(http, usuario_equipo, cliente_a.id) == []
    assert (await _aprobar(http, usuario_equipo, vencida, para)).status_code == 409

    # Una vencida no impide proponer de nuevo.
    revocada = (await _proponer(http, llave))["id"]
    assert await _estado(pool, vencida) == "vencida"
    llave_id = await pool.fetchval("SELECT id FROM api_llaves WHERE cliente_id = $1", cliente_a.id)
    ruta = f"/admin/clientes/{cliente_a.id}/llaves/{llave_id}/revocar"
    assert (await http.post(ruta, headers=_con(usuario_equipo))).status_code == 200
    assert await _estado(pool, revocada) == "cancelada"
    assert correos.al_cliente == []


async def test_dos_personas_a_la_vez_envian_una_sola_vez(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    para = [cliente_a.email]
    r = await asyncio.gather(*(_aprobar(http, usuario_equipo, p, para) for _ in range(2)))
    assert sorted(x.status_code for x in r) == [200, 409]
    assert correos.al_cliente == [para]


async def test_se_aprueba_lo_que_se_vio(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    # Los destinatarios enviados solo se comparan: nunca deciden a quién le llega.
    r = await _aprobar(http, usuario_equipo, p, ["otro@prueba.test"])
    assert r.status_code == 409 and "destinatarios" in r.json()["detail"]
    # Si mientras tanto el mes ya se envió, no sale otra vez.
    app = http._transport.app  # type: ignore[attr-defined]
    await enviar_reporte(pool, app.state.config, cliente_a.id, date(2026, 10, 1), automatico=True)
    r = await _aprobar(http, usuario_equipo, p, [cliente_a.email])
    assert r.status_code == 409 and "ya se envió" in r.json()["detail"]
    assert len(correos.al_cliente) == 1 and await _estado(pool, p) == "pendiente"


async def test_el_automatico_no_repite_un_envio_aprobado(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    cfg = http._transport.app.state.config  # type: ignore[attr-defined]
    mes = date(2026, 10, 1)
    # Una prueba a otro correo no cuenta como envío al cliente.
    await enviar_reporte(pool, cfg, cliente_a.id, mes, ["yo@geeks.test"])
    inst = await RepositorioReportes(pool).instancia_de_cliente(cliente_a.id)
    assert inst and not await RepositorioReportes(pool).ya_enviado(inst["id"], mes)
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    assert (await _aprobar(http, usuario_equipo, p, [cliente_a.email])).status_code == 200
    r = await enviar_reporte(pool, cfg, cliente_a.id, mes, automatico=True)
    assert r.estado == "ya_enviado"


async def test_si_el_envio_falla_lo_dice_y_no_reintenta_solo(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    correos.falla = 'Resend 422: {"name": "validation_error"}'
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    r = await _aprobar(http, usuario_equipo, p, [cliente_a.email])
    assert r.status_code == 200 and r.json()["estado"] == "no_enviado"
    # El detalle técnico queda en la base, no en la pantalla.
    assert "Resend" not in r.json()["mensaje"] and "rechazó" in r.json()["mensaje"]
    assert "Resend 422" in await pool.fetchval(
        "SELECT error FROM propuestas_envio WHERE id = $1", p
    )
    assert await _estado(pool, p) == "fallida"


@pytest.mark.parametrize(
    ("excepcion", "estado"),
    [
        (httpx.ReadTimeout("sin respuesta"), "incierto"),
        (httpx.RemoteProtocolError("se cortó"), "incierto"),
        (httpx.ConnectError("sin conexión"), "no_enviado"),
        (ValueError("otra cosa"), "no_enviado"),
    ],
)
async def test_si_no_se_sabe_si_salio_no_dice_que_no_salio(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
    excepcion: Exception,
    estado: str,
) -> None:
    correos.excepcion = excepcion
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    r = await _aprobar(http, usuario_equipo, p, [cliente_a.email])
    assert (r.status_code, r.json()["estado"]) == (200, estado)
    incierto = estado == "incierto"
    assert ("puede que" in r.json()["mensaje"]) is incierto
    assert await _estado(pool, p) == ("incierta" if incierto else "fallida")
    # La siguiente propuesta del mes avisa que quizá el cliente ya lo tiene, y el automático no
    # lo repite: la persona quedó en confirmarlo.
    await _proponer(http, llave)
    una = (await _pendientes(http, usuario_equipo, cliente_a.id))[0]
    assert (una["envio_incierto"] is not None) is incierto and una["ultimo_envio"] is None
    repo = RepositorioReportes(pool)
    inst = await repo.instancia_de_cliente(cliente_a.id)
    assert inst and await repo.ya_enviado(inst["id"], date(2026, 10, 1)) is incierto


async def test_si_falla_despues_de_enviar_queda_sin_confirmar(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def romper(*_: Any, **__: Any) -> None:
        raise RuntimeError("base caída")

    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    monkeypatch.setattr(RepositorioReportes, "registrar_envio", romper)
    with pytest.raises(RuntimeError):
        await _aprobar(http, usuario_equipo, p, [cliente_a.email])
    assert len(correos.al_cliente) == 1 and await _estado(pool, p) == "incierta"


async def test_si_no_se_registra_no_se_envia(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def romper(*_: Any, **__: Any) -> None:
        raise RuntimeError("sin registro")

    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    p = (await _proponer(http, llave))["id"]
    monkeypatch.setattr(mod_servicio, "registrar", romper)
    with pytest.raises(RuntimeError):
        await _aprobar(http, usuario_equipo, p, [cliente_a.email])
    assert await _estado(pool, p) == "pendiente" and correos.al_cliente == []


async def test_que_se_puede_proponer(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    cliente_b: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
) -> None:
    async def error(**args: Any) -> str:
        return await _error(http, llave, "propose_report_send", **{**OCTUBRE, **args})

    otros = ["read:reporte", "write:alertas", "write:notas", "write:competencia"]
    llave = await _llave(http, pool, cliente_a, usuario_equipo, otros)
    assert PERMISO[0] in await error()
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    assert "terminado" in await error(mes="2099-01")
    # El cliente y los destinatarios no se pueden elegir.
    p = await _proponer(
        http, llave, cliente_id=cliente_b.id, slug=cliente_b.slug, destinatarios=["x@malo.test"]
    )
    una = (await _pendientes(http, usuario_equipo, cliente_a.id))[0]
    assert (una["id"], una["destinatarios"]) == (p["id"], [cliente_a.email])
    assert await _pendientes(http, usuario_equipo, cliente_b.id) == []
    # Repetirla devuelve la misma, sin otro correo; con otro motivo avisa que ya hay una.
    assert (await _proponer(http, llave))["id"] == p["id"]
    assert "pendiente" in await error(motivo="Otro motivo distinto")
    assert len(correos.al_equipo) == 1
    await pool.execute("UPDATE usuarios SET activo = FALSE WHERE cliente_id = $1", cliente_a.id)
    assert "usuarios" in await error(mes="2026-09")
    # Sin reporte tampoco.
    llave = await _llave(http, pool, cliente_b, usuario_equipo, PERMISO)
    assert "reporte" in await error()


async def test_tope_diario_de_propuestas(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    correos: Correos,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mod_servicio, "MAXIMO_DIARIO", 1)
    llave = await _llave(http, pool, cliente_a, usuario_equipo, PERMISO)
    await _proponer(http, llave)
    texto = await _error(http, llave, "propose_report_send", **{**OCTUBRE, "mes": "2026-09"})
    assert "24 horas" in texto and len(correos.al_equipo) == 1
