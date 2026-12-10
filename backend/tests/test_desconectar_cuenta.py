"""Desconectar una cuenta: revoca en TikTok, borra el token, pausa y conserva el histórico."""

import json
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal

import httpx
import pytest

from api.admin import router as router_admin
from api.etl.repositorio import RepositorioETL
from api.main import crear_app
from tests.conftest import requiere_db, token_para

pytestmark = requiere_db


@pytest.fixture
async def http(config) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    app = crear_app(config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as cliente:
            yield cliente


async def test_desconectar_revoca_borra_token_y_conserva_datos(  # type: ignore[no-untyped-def]
    http, pool, config, cliente_a, cliente_b, usuario_equipo, monkeypatch
) -> None:
    cid = cliente_a.cuenta.id
    await RepositorioETL(pool).guardar_credencial(
        cid, json.dumps({"access_token": "tok"}), config.clave_cifrado
    )
    await RepositorioETL(pool).upsert_metricas(
        cid, [(date(2026, 11, 1), "seguidores", Decimal(5))], date(2026, 11, 2)
    )
    revocados: list[str | None] = []

    async def falso(_config, _plataforma, credencial):  # type: ignore[no-untyped-def]
        revocados.append(credencial)
        return True

    monkeypatch.setattr(router_admin, "revocar_en_proveedor", falso)
    url = f"/admin/cuentas/{cid}/desconectar"

    # un cliente no puede desconectar cuentas (solo el equipo)
    r = await http.post(url, headers={"Authorization": f"Bearer {token_para(cliente_b.email)}"})
    assert r.status_code == 403

    equipo = {"Authorization": f"Bearer {token_para(usuario_equipo)}"}
    r = await http.post(url, headers=equipo)
    assert r.status_code == 200 and r.json()["revocado_en_plataforma"] is True
    assert revocados == [json.dumps({"access_token": "tok"})]

    fila = await pool.fetchrow(
        "SELECT activo, credencial_cifrada FROM cuentas_conectadas WHERE id = $1", cid
    )
    assert fila["activo"] is False and fila["credencial_cifrada"] is None
    assert await pool.fetchval("SELECT count(*) FROM fct_metrica_diaria WHERE cuenta_id = $1", cid)

    assert (
        await http.post("/admin/cuentas/999999999/desconectar", headers=equipo)
    ).status_code == 404
