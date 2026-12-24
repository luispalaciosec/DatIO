"""Avisos por correo cuando falla la API o el cron: sin secretos, sin repetirse."""

import asyncio
from typing import Any

import httpx
import pytest

import api.avisos_fallo as avisos
from api.avisos_fallo import AvisadorFallos, LimitadorAvisos, renderizar_aviso
from api.etl import cli
from api.main import crear_app


def _config(config, clave: str = "re_prueba"):  # type: ignore[no-untyped-def]
    return config.model_copy(
        update={"resend_api_key": clave, "alertas_destinatarios_extra": ["equipo@geeks.test"]}
    )


@pytest.fixture
def correos(monkeypatch) -> list[dict[str, Any]]:  # type: ignore[no-untyped-def]
    enviados: list[dict[str, Any]] = []

    class ClienteFalso:
        def __init__(self, **_: Any) -> None: ...

        async def __aenter__(self) -> "ClienteFalso":
            return self

        async def __aexit__(self, *_: Any) -> None: ...

        async def post(self, url: str, json: dict[str, Any], headers: Any) -> httpx.Response:
            enviados.append(json)
            return httpx.Response(200)

    # Solo se reemplaza el nombre dentro del módulo: httpx sigue intacto para el resto.
    falso = type("httpx_falso", (), {"AsyncClient": ClienteFalso})
    monkeypatch.setattr(avisos, "httpx", falso)
    return enviados


def test_limitador_no_repite_y_tiene_tope() -> None:
    lim = LimitadorAvisos(segundos=100, maximo=2)
    assert lim.permitir("a", 0) and not lim.permitir("a", 99)
    assert lim.permitir("b", 1) and not lim.permitir("c", 2)  # tope global
    assert lim.permitir("a", 100)


def test_aviso_no_lleva_secretos_ni_correos() -> None:
    error = RuntimeError("falló https://x/y?access_token=EAAB123 de ana@cliente.com <b>")
    texto = renderizar_aviso("la API", "GET /consulta", error)
    assert "EAAB123" not in texto and "ana@cliente.com" not in texto and "<b>" not in texto
    assert "GET /consulta" in texto and "RuntimeError" in texto


async def test_error_no_controlado_responde_500_y_avisa_una_vez(config, correos) -> None:  # type: ignore[no-untyped-def]
    app = crear_app(_config(config))

    @app.get("/rota/{clave}")
    async def rota(clave: str) -> None:
        raise ValueError("se rompió")

    transporte = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transporte, base_url="http://t") as http:
        r = await http.get("/rota/dato-privado?token=secreto")
        assert r.status_code == 500 and "se rompió" not in r.text
        await http.get("/rota/otro")
        assert (await http.get("/no-existe")).status_code == 404  # los 4xx no avisan
    await asyncio.sleep(0)
    await asyncio.gather(*app.state.avisador._tareas)
    assert len(correos) == 1
    assert "GET /rota/{clave}" in correos[0]["html"]
    assert "dato-privado" not in str(correos[0]) and "secreto" not in str(correos[0])


async def test_sin_clave_o_con_resend_caido_no_lanza(config, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    assert not await AvisadorFallos(_config(config, "")).avisar("x", "y", ValueError())

    class Caido:
        def __init__(self, **_: Any) -> None:
            raise OSError("sin red")

    monkeypatch.setattr(avisos, "httpx", type("httpx_falso", (), {"AsyncClient": Caido}))
    assert not await AvisadorFallos(_config(config)).avisar("x", "y", ValueError())


def test_cron_caido_avisa_y_conserva_el_error(config, correos, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def explota(*_: Any) -> None:
        raise ConnectionError("base caída")

    monkeypatch.setattr(cli, "ejecutar", explota)
    monkeypatch.setattr(cli, "obtener_config", lambda: _config(config))
    monkeypatch.setattr(cli, "crear_pool", explota)  # tampoco se pueden leer destinatarios
    with pytest.raises(ConnectionError, match="base caída"):
        cli.main([])
    assert len(correos) == 1 and correos[0]["to"] == ["equipo@geeks.test"]
