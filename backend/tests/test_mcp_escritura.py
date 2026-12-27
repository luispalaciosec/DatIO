"""Escritura por MCP: permisos, aislamiento, registro, repetidos y límites."""

import json
from typing import Any

import asyncpg
import httpx
import pytest

from api.alertas.repositorio import RepositorioAlertas
from api.mcp import escritura as mod_escritura
from tests.conftest import ClientePrueba, requiere_db, token_para
from tests.test_mcp import _error, _llave, _usar

pytestmark = requiere_db
TODOS = ["read:alertas", "write:alertas", "write:notas", "write:competencia"]
ALERTA = {"titulo": "Subió el costo por clic", "severidad": "media"}
NOTA = {"texto": "El pico del 12 fue por el sorteo", "mes": "2026-11"}
RIVAL = {"red": "meta_ig", "nombre": "Rival", "usuario": "https://instagram.com/rival.ec/"}


async def _contar(pool: asyncpg.Pool, tabla: str, cliente_id: int) -> int:
    return int(
        await pool.fetchval(f"SELECT count(*) FROM {tabla} WHERE cliente_id = $1", cliente_id)
    )


async def _hacer(
    http: httpx.AsyncClient, llave: str, nombre: str, args: dict[str, Any], **mas: Any
) -> dict[str, Any]:
    r = await _usar(http, llave, nombre, **args, **mas)
    assert r["isError"] is False, r
    return dict(r["structuredContent"])


async def _panel(http: httpx.AsyncClient, equipo: str, ruta: str) -> Any:
    r = await http.get(ruta, headers={"Authorization": f"Bearer {token_para(equipo)}"})
    assert r.status_code == 200, r.text
    return r.json()


async def test_crea_una_alerta_que_ve_el_equipo(
    http: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    general = await _hacer(http, llave, "create_alert", ALERTA, detalle="De 0,10 a 0,18")
    assert general["repetida"] is False
    de_red = await _hacer(http, llave, "create_alert", {**ALERTA, "titulo": "Web", "red": "ga4"})
    assert "ga4" in await _error(http, llave, "create_alert", **ALERTA, red="tiktok")

    alertas = {a["id"]: a for a in await _panel(http, usuario_equipo, "/admin/alertas")}
    a = alertas[general["id"]]
    assert (a["tipo"], a["cliente_id"], a["plataforma"]) == ("agente", cliente_a.id, None)
    assert a["detalle"]["texto"] == "De 0,10 a 0,18"
    assert alertas[de_red["id"]]["plataforma"] == "ga4"
    # El agente también las ve, y el cierre automático no las toca.
    await RepositorioAlertas(pool).cerrar_operativas_no_vigentes(set())
    d = await _hacer(http, llave, "list_alerts", {})
    assert {x["id"] for x in d["alertas"]} == {general["id"], de_red["id"]}


async def test_nota_interna_solo_para_el_equipo(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    cliente_b: ClientePrueba,
    usuario_equipo: str,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    nota = await _hacer(http, llave, "add_report_note", NOTA, red="ga4")
    ruta = f"/admin/clientes/{cliente_a.id}/notas"
    una = (await _panel(http, usuario_equipo, ruta))[0]
    assert (una["id"], una["texto"], una["mes"]) == (nota["id"], NOTA["texto"], "2026-11-01")
    assert (una["plataforma"], una["origen"], una["creada_por"]) == (
        "ga4",
        "Prueba",
        usuario_equipo,
    )
    suyo = {"Authorization": f"Bearer {token_para(cliente_a.email)}"}
    equipo = {"Authorization": f"Bearer {token_para(usuario_equipo)}"}
    assert (await http.get(ruta, headers=suyo)).status_code == 403
    assert (await http.delete(f"{ruta}/{nota['id']}", headers=suyo)).status_code == 403
    # Por la ruta de otro cliente no se borra.
    ajena = f"/admin/clientes/{cliente_b.id}/notas/{nota['id']}"
    assert (await http.delete(ajena, headers=equipo)).status_code == 404
    assert (await http.delete(f"{ruta}/{nota['id']}", headers=equipo)).status_code == 200
    assert await _panel(http, usuario_equipo, ruta) == []


async def test_agrega_competidor_con_tope_por_red(
    http: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    await _hacer(http, llave, "add_competitor", RIVAL)
    guardado = await pool.fetchval(
        "SELECT handle FROM cliente_competidores WHERE cliente_id = $1", cliente_a.id
    )
    assert guardado == "rival.ec"
    assert "ya está" in await _error(
        http, llave, "add_competitor", **{**RIVAL, "nombre": "Otro nombre"}
    )
    for i in range(5):
        await _hacer(http, llave, "add_competitor", {**RIVAL, "usuario": f"r{i}"})
    assert "6" in await _error(http, llave, "add_competitor", **{**RIVAL, "usuario": "r9"})
    # El tope es por red.
    await _hacer(http, llave, "add_competitor", {**RIVAL, "red": "tiktok", "usuario": "r9"})
    assert await _contar(pool, "cliente_competidores", cliente_a.id) == 7


async def test_todo_queda_registrado(
    http: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    nota = await _hacer(http, llave, "add_report_note", NOTA)
    f = await pool.fetchrow("SELECT * FROM auditoria WHERE cliente_id = $1", cliente_a.id)
    assert f is not None
    assert (f["persona"], f["canal"], f["accion"]) == (usuario_equipo, "mcp", "add_report_note")
    assert (f["entidad"], f["entidad_id"], f["nivel"]) == ("nota", nota["id"], 1)
    assert f["antes"] is None and json.loads(f["despues"])["texto"] == NOTA["texto"]
    assert f["llave_id"] and f["peticion_id"]

    ruta = f"/admin/clientes/{cliente_a.id}/cambios"
    c = (await _panel(http, usuario_equipo, ruta))[0]
    assert (c["accion"], c["llave"], c["persona"]) == ("add_report_note", "Prueba", usuario_equipo)
    assert c["resumen"] == NOTA["texto"]
    await _hacer(http, llave, "add_competitor", RIVAL)
    await _hacer(http, llave, "add_report_note", {"texto": "palabra " * 50})
    nota_larga, rival = (await _panel(http, usuario_equipo, ruta))[:2]
    assert rival["resumen"] == "Rival en Instagram"
    assert nota_larga["resumen"].endswith("palabra…") and len(nota_larga["resumen"]) <= 140
    suyo = {"Authorization": f"Bearer {token_para(cliente_a.email)}"}
    assert (await http.get(ruta, headers=suyo)).status_code == 403


async def test_si_no_se_registra_no_se_escribe(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def romper(*_: Any, **__: Any) -> None:
        raise RuntimeError("sin registro")

    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    monkeypatch.setattr(mod_escritura, "_registrar", romper)
    for nombre, args in (
        ("create_alert", ALERTA),
        ("add_report_note", NOTA),
        ("add_competitor", RIVAL),
    ):
        assert "sin registro" not in await _error(http, llave, nombre, **args)
    for tabla in ("alertas", "notas_cliente", "cliente_competidores"):
        assert await _contar(pool, tabla, cliente_a.id) == 0


async def test_repetir_no_duplica(
    http: httpx.AsyncClient, pool: asyncpg.Pool, cliente_a: ClientePrueba, usuario_equipo: str
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    primera = await _hacer(http, llave, "add_report_note", NOTA)
    otra_vez = await _hacer(http, llave, "add_report_note", NOTA)
    assert (otra_vez["id"], otra_vez["repetida"]) == (primera["id"], True)
    # Si alguien la borró, la misma nota se puede volver a escribir.
    await pool.execute("DELETE FROM notas_cliente WHERE id = $1", primera["id"])
    assert (await _hacer(http, llave, "add_report_note", NOTA))["repetida"] is False

    clave = {"clave_unica": "tarea-1"}
    a = await _hacer(http, llave, "create_alert", ALERTA, **clave)
    assert (await _hacer(http, llave, "create_alert", ALERTA, **clave))["id"] == a["id"]
    otro = {**ALERTA, "titulo": "Otra cosa"}
    assert "clave_unica" in await _error(http, llave, "create_alert", **otro, **clave)
    # La clave vive 24 horas.
    await pool.execute(
        "UPDATE auditoria SET creada_en = NOW() - INTERVAL '25 hours' WHERE cliente_id = $1",
        cliente_a.id,
    )
    assert (await _hacer(http, llave, "create_alert", otro, **clave))["id"] != a["id"]


async def test_limite_de_escrituras(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    usuario_equipo: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llave = await _llave(http, pool, cliente_a, usuario_equipo, TODOS)
    monkeypatch.setattr(mod_escritura, "LIMITE_MINUTO", 1)
    await _hacer(http, llave, "add_report_note", NOTA)
    assert "minuto" in await _error(http, llave, "create_alert", **ALERTA)
    # Leer sigue funcionando.
    await _hacer(http, llave, "list_alerts", {})


@pytest.mark.parametrize(
    ("nombre", "args", "permiso", "tabla"),
    [
        ("create_alert", ALERTA, "write:alertas", "alertas"),
        ("add_report_note", NOTA, "write:notas", "notas_cliente"),
        ("add_competitor", RIVAL, "write:competencia", "cliente_competidores"),
    ],
)
async def test_permiso_y_aislamiento(
    http: httpx.AsyncClient,
    pool: asyncpg.Pool,
    cliente_a: ClientePrueba,
    cliente_b: ClientePrueba,
    usuario_equipo: str,
    nombre: str,
    args: dict[str, Any],
    permiso: str,
    tabla: str,
) -> None:
    resto = [p for p in [*TODOS, "read:competencia"] if p != permiso]
    sin = await _llave(http, pool, cliente_a, usuario_equipo, resto)
    assert permiso in await _error(http, sin, nombre, **args)
    con = await _llave(http, pool, cliente_a, usuario_equipo, [permiso])
    # Pedir otro cliente no cambia nada: se escribe en el de la llave.
    await _hacer(http, con, nombre, args, cliente_id=cliente_b.id, slug=cliente_b.slug)
    assert await _contar(pool, tabla, cliente_b.id) == 0
    assert await _contar(pool, "auditoria", cliente_b.id) == 0
    assert await _contar(pool, tabla, cliente_a.id) == 1
