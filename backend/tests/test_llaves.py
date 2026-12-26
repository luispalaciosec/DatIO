"""Llaves de API por cliente: creación, uso, revocación, límites y aislamiento."""

from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import httpx
import pytest

from api.llaves import repositorio as mod_repo
from api.main import crear_app
from tests.conftest import ClientePrueba, requiere_db, token_para

pytestmark = requiere_db
NUEVA = {"nombre": " Claude de Luis ", "permisos": ["read:metricas", "read:reporte"]}


@pytest.fixture
async def api(pool: asyncpg.Pool, config) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    app = crear_app(config)
    app.state.config, app.state.pool = config, pool
    transporte = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://test") as c:
        yield c


def _con(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _sector(pool: asyncpg.Pool, c: ClientePrueba, sector: str | None) -> None:
    await pool.execute("UPDATE clientes SET sector = $2 WHERE id = $1", c.id, sector)


async def _crear(api: httpx.AsyncClient, c: ClientePrueba, equipo: str) -> dict[str, Any]:
    r = await api.post(
        f"/admin/clientes/{c.id}/llaves", json=NUEVA, headers=_con(token_para(equipo))
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def _usar(api: httpx.AsyncClient, llave: str) -> int:
    return (await api.get("/v1/llave", headers=_con(llave))).status_code


async def test_crear_mostrar_una_vez_y_usar(
    api: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    await _sector(pool, cliente_a, "retail")
    llave = (await _crear(api, cliente_a, usuario_equipo))["llave"]
    assert llave.startswith("datio_") and len(llave) > 40

    fila = await pool.fetchrow("SELECT * FROM api_llaves WHERE cliente_id = $1", cliente_a.id)
    assert fila is not None and llave not in str(dict(fila))
    assert 364 <= (fila["vence_en"] - fila["creada_en"]).days <= 366

    r = await api.get("/v1/llave", headers=_con(llave))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["cliente"]["slug"] == cliente_a.slug and d["nombre"] == "Claude de Luis"
    assert d["permisos"] == NUEVA["permisos"]

    url = f"/admin/clientes/{cliente_a.id}/llaves"
    lista = (await api.get(url, headers=_con(token_para(usuario_equipo)))).json()
    assert lista["bloqueo"] is None
    una = lista["llaves"][0]
    assert (una["estado"], una["creada_por"]) == ("activa", usuario_equipo)
    assert una["ultimo_uso"] and llave.startswith(una["prefijo"])
    assert "hash" not in una and "llave" not in una


async def test_la_llave_es_de_un_solo_cliente(
    api: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    cliente_b: ClientePrueba,
    usuario_equipo: str,
) -> None:
    await _sector(pool, cliente_a, "retail")
    creada = await _crear(api, cliente_a, usuario_equipo)
    # El cliente sale de la llave: pedir otro no cambia nada.
    r = await api.get(
        "/v1/llave", params={"cliente_id": cliente_b.id}, headers=_con(creada["llave"])
    )
    assert r.json()["cliente"]["slug"] == cliente_a.slug
    # Una llave no es una sesión: no abre reportes ni la administración.
    for ruta in ("/yo", "/admin/clientes", f"/clientes/{cliente_b.slug}/cuentas"):
        assert (await api.get(ruta, headers=_con(creada["llave"]))).status_code == 401, ruta
    # Y una sesión no es una llave.
    assert await _usar(api, token_para(usuario_equipo)) == 401
    # Revocar por la ruta de otro cliente no la toca.
    url = f"/admin/clientes/{cliente_b.id}/llaves/{creada['id']}/revocar"
    r = await api.post(url, headers=_con(token_para(usuario_equipo)))
    assert r.status_code == 404 and await _usar(api, creada["llave"]) == 200


async def test_solo_el_equipo_administra(api: httpx.AsyncClient, cliente_a: ClientePrueba) -> None:
    cab, url = _con(token_para(cliente_a.email)), f"/admin/clientes/{cliente_a.id}/llaves"
    assert (await api.get(url, headers=cab)).status_code == 403
    assert (await api.post(url, json=NUEVA, headers=cab)).status_code == 403
    assert (await api.post(f"{url}/1/revocar", headers=cab)).status_code == 403
    assert (await api.get(url)).status_code == 401


async def test_deja_de_funcionar(
    api: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    await _sector(pool, cliente_a, "retail")
    creada = await _crear(api, cliente_a, usuario_equipo)
    llave = creada["llave"]
    assert await _usar(api, "datio_inventada") == 401
    assert (await api.get("/v1/llave")).status_code == 401
    casos = [
        ("clientes", "activo = FALSE", "activo = TRUE", "id = $1", cliente_a.id),
        ("clientes", "sector = 'banca'", "sector = 'retail'", "id = $1", cliente_a.id),
        ("clientes", "sector = NULL", "sector = 'retail'", "id = $1", cliente_a.id),
        ("usuarios", "activo = FALSE", "activo = TRUE", "email = $1", usuario_equipo),
        (
            "api_llaves",
            "vence_en = NOW() - INTERVAL '1 second'",
            "vence_en = NOW() + INTERVAL '1 day'",
            "id = $1",
            creada["id"],
        ),
    ]
    url = f"/admin/clientes/{cliente_a.id}/llaves"
    cab = _con(token_para(usuario_equipo))
    for tabla, corta, repone, donde, valor in casos:
        await pool.execute(f"UPDATE {tabla} SET {corta} WHERE {donde}", valor)
        assert await _usar(api, llave) == 401, corta
        una = (await api.get(url, headers=cab)).json()["llaves"][0] if tabla != "usuarios" else {}
        assert una.get("estado", "suspendida") in ("suspendida", "vencida"), corta
        await pool.execute(f"UPDATE {tabla} SET {repone} WHERE {donde}", valor)
        assert await _usar(api, llave) == 200, repone

    assert (await api.post(f"{url}/{creada['id']}/revocar", headers=cab)).status_code == 200
    assert await _usar(api, llave) == 401
    una = (await api.get(url, headers=cab)).json()["llaves"][0]
    assert (una["estado"], una["revocada_por"]) == ("revocada", usuario_equipo)
    assert (await api.post(f"{url}/{creada['id']}/revocar", headers=cab)).status_code == 404


@pytest.mark.parametrize("sector", ["banca", " Seguros ", "", None])
async def test_sector_financiero_o_vacio_necesita_autorizacion(
    api: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    sector: str | None,
) -> None:
    await _sector(pool, cliente_a, sector)
    cab, url = _con(token_para(usuario_equipo)), f"/admin/clientes/{cliente_a.id}/llaves"
    r = await api.post(url, json=NUEVA, headers=cab)
    assert r.status_code == 409 and "sector" in r.json()["detail"]
    assert (await api.get(url, headers=cab)).json()["bloqueo"] == r.json()["detail"]
    await pool.execute("UPDATE clientes SET llaves_autorizadas = TRUE WHERE id = $1", cliente_a.id)
    assert await _usar(api, (await _crear(api, cliente_a, usuario_equipo))["llave"]) == 200


@pytest.mark.parametrize(
    "cambio",
    [{"nombre": "  "}, {"permisos": []}, {"permisos": ["read:todo"]}, {"nombre": "x" * 61}],
)
async def test_datos_invalidos(
    api: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    cambio: dict[str, Any],
) -> None:
    await _sector(pool, cliente_a, "retail")
    r = await api.post(
        f"/admin/clientes/{cliente_a.id}/llaves",
        json={**NUEVA, **cambio},
        headers=_con(token_para(usuario_equipo)),
    )
    assert r.status_code == 422


async def test_limite_por_minuto(
    api: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert mod_repo.LIMITE_MINUTO == 120
    monkeypatch.setattr(mod_repo, "LIMITE_MINUTO", 2)
    await _sector(pool, cliente_a, "retail")
    creada = await _crear(api, cliente_a, usuario_equipo)
    await pool.execute(
        "UPDATE api_llaves SET ventana = NOW(), usos = 2 WHERE id = $1",
        creada["id"],
    )
    r = await api.get("/v1/llave", headers=_con(creada["llave"]))
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 60
    await pool.execute(
        "UPDATE api_llaves SET ventana = NOW() - INTERVAL '2 minutes' WHERE id = $1",
        creada["id"],
    )
    assert await _usar(api, creada["llave"]) == 200


async def test_cliente_inactivo_no_crea_llaves(
    api: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    await pool.execute(
        "UPDATE clientes SET sector = 'retail', activo = FALSE WHERE id = $1", cliente_a.id
    )
    cab, url = _con(token_para(usuario_equipo)), f"/admin/clientes/{cliente_a.id}/llaves"
    r = await api.post(url, json=NUEVA, headers=cab)
    assert r.status_code == 409 and "inactivo" in r.json()["detail"]
    assert (await api.get(url, headers=cab)).json()["bloqueo"] == r.json()["detail"]
    assert (await api.get("/admin/clientes/0/llaves", headers=cab)).status_code == 404
