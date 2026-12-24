"""Gastos por cliente: IA (llm_uso), Apify repartido y servicios de tarifa fija."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest

from api.config import MODELOS_LLM_POR_DEFECTO
from api.etl import radar as mod_radar
from api.etl.radar import CorridaApifyError, correr_radar
from api.etl.repositorio import RepositorioETL
from api.gastos import servicio as mod_gastos
from api.gastos.repositorio import RepositorioGastos
from api.gastos.servicio import sincronizar_apify
from api.main import crear_app
from tests.conftest import requiere_db, token_para

MES = date(2026, 12, 1)
ZONA = "America/Guayaquil"


def test_ninguna_tarea_usa_opus_por_defecto() -> None:
    """Opus cuesta varias veces más y ninguna tarea de DatIO lo necesita."""
    assert not [t for t, m in MODELOS_LLM_POR_DEFECTO.items() if "opus" in m["modelo"]]


async def _corrida(pool, clientes: list[int], run_id: str) -> None:  # type: ignore[no-untyped-def]
    """Una corrida que devolvió un competidor por cada id de cliente recibido."""
    repo = RepositorioETL(pool)
    for cid in clientes:
        k = await pool.fetchval(
            "INSERT INTO cliente_competidores (cliente_id, plataforma, nombre, handle) "
            "VALUES ($1, 'meta_ig', 'x', $2) RETURNING id",
            cid,
            uuid.uuid4().hex,
        )
        await repo.guardar_raw_competidor(k, "actor-ig", {"runs": {"actor-ig": run_id}}, {})


@pytest.fixture
def apify(monkeypatch):  # type: ignore[no-untyped-def]
    costos: dict[str, float | Exception] = {}

    async def consultar(http, run_id):  # type: ignore[no-untyped-def]
        c = costos.get(run_id, LookupError("no existe"))
        if isinstance(c, Exception):
            raise c
        return datetime(2026, 12, 10, 12, tzinfo=UTC), Decimal(str(c))

    monkeypatch.setattr(mod_gastos, "consultar_corrida", consultar)
    return costos


@requiere_db
async def test_costo_de_apify_se_reparte_por_perfiles(
    pool, config, cliente_a, cliente_b, apify
) -> None:  # type: ignore[no-untyped-def]
    run = uuid.uuid4().hex
    await _corrida(pool, [cliente_a.id, cliente_a.id, cliente_a.id, cliente_b.id], run)
    apify[run] = 0.4
    cfg = config.model_copy(update={"apify_token": "x"})
    await sincronizar_apify(pool, cfg)
    await sincronizar_apify(pool, cfg)  # repetir no duplica
    r = await RepositorioGastos(pool).resumen(MES, ZONA)
    por = {c["id"]: c for c in r["clientes"]}
    assert por[cliente_a.id]["apify"] == pytest.approx(0.3)
    assert por[cliente_b.id]["apify"] == pytest.approx(0.1)


@requiere_db
async def test_una_corrida_que_apify_no_encuentra_no_frena_a_las_demas(
    pool, config, cliente_a, apify
) -> None:  # type: ignore[no-untyped-def]
    mala, buena = uuid.uuid4().hex, uuid.uuid4().hex
    await _corrida(pool, [cliente_a.id], mala)
    await _corrida(pool, [cliente_a.id], buena)
    apify[buena] = 0.2
    s = await sincronizar_apify(pool, config.model_copy(update={"apify_token": "x"}))
    assert s["fallidas"] >= 1
    r = await RepositorioGastos(pool).resumen(MES, ZONA)
    assert {c["id"]: c for c in r["clientes"]}[cliente_a.id]["apify"] == pytest.approx(0.2)


@requiere_db
async def test_corrida_fallida_del_radar_tambien_deja_su_identificador(
    pool, config, cliente_a, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    await pool.execute(
        "INSERT INTO cliente_competidores (cliente_id, plataforma, nombre, handle) "
        "VALUES ($1, 'meta_ig', 'x', 'marcax')",
        cliente_a.id,
    )

    async def falla(config, actor, entrada, timeout_seg=300):  # type: ignore[no-untyped-def]
        raise CorridaApifyError("terminó en FAILED", {actor: "run-fallida"})

    monkeypatch.setattr(mod_radar, "ejecutar_actor", falla)
    cfg = config.model_copy(update={"apify_token": "x"})
    r = await correr_radar(RepositorioETL(pool), cfg, cliente_a.id, forzar=True, pauta=False)
    assert len(r.errores) == 1
    pendientes = await RepositorioGastos(pool).corridas_pendientes(500)
    assert "run-fallida" in {p["run_id"] for p in pendientes}


@requiere_db
async def test_ia_por_mes_de_ecuador_y_llamadas_sin_costo(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    async def uso(cuando: datetime, costo: float | None, exito: bool = True) -> None:
        await pool.execute(
            "INSERT INTO llm_uso (tarea, proveedor, modelo, cliente_id, tokens_entrada, "
            "tokens_salida, costo_usd, exito, creado_en) "
            "VALUES ('clasificacion','anthropic','m',$1,10,5,$2::float8,$3,$4)",
            cliente_a.id,
            costo,
            exito,
            cuando,
        )

    await uso(datetime(2026, 12, 5, 12, tzinfo=UTC), 0.01)
    await uso(datetime(2027, 1, 1, 2, tzinfo=UTC), 0.02)  # 31-dic 21:00 en Ecuador
    await uso(datetime(2027, 1, 1, 12, tzinfo=UTC), 9)
    await uso(datetime(2026, 12, 6, 12, tzinfo=UTC), None)
    await uso(datetime(2026, 12, 6, 12, tzinfo=UTC), None, exito=False)
    r = await RepositorioGastos(pool).resumen(MES, ZONA)
    c = {c["id"]: c for c in r["clientes"]}[cliente_a.id]
    assert c["ia"] == pytest.approx(0.03)
    assert (c["llamadas_ia"], c["ia_sin_costo"]) == (3, 1)


@requiere_db
async def test_servicio_fijo_se_divide_entre_marcas_activas_mientras_esta_vigente(
    pool, cliente_a, cliente_b
) -> None:  # type: ignore[no-untyped-def]
    repo = RepositorioGastos(pool)
    antes = (await repo.resumen(MES, ZONA))["clientes"]
    fijo_antes = {c["id"]: c["fijos"] for c in antes}[cliente_a.id]
    sid = await repo.crear_servicio("Hosting", Decimal("100"), date(2026, 11, 1))
    try:
        r = await repo.resumen(MES, ZONA)
        activos = [c for c in r["clientes"] if c["activo"]]
        a = {c["id"]: c for c in r["clientes"]}[cliente_a.id]
        assert a["fijos"] - fijo_antes == pytest.approx(100 / len(activos))
        assert sum(c["fijos"] for c in activos) == pytest.approx(r["totales"]["fijos"])
        assert await repo.dar_de_baja(sid, date(2026, 11, 1))
        r = await repo.resumen(MES, ZONA)
        assert {c["id"]: c for c in r["clientes"]}[cliente_a.id]["fijos"] == fijo_antes
    finally:
        await repo.eliminar_servicio(sid)


@pytest.fixture
async def http(config) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    app = crear_app(config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            yield c


@requiere_db
async def test_gastos_es_solo_para_el_equipo(http, cliente_a, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    def h(email: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token_para(email)}"}

    nuevo = {"nombre": "X", "costo_mensual_usd": 5, "desde": "2026-12"}
    c = h(cliente_a.email)
    codigos = [
        (await http.get("/admin/gastos?mes=2026-12", headers=c)).status_code,
        (await http.post("/admin/gastos/servicios", json=nuevo, headers=c)).status_code,
        (await http.post("/admin/gastos/servicios/1/baja", headers=c)).status_code,
        (await http.delete("/admin/gastos/servicios/1", headers=c)).status_code,
        (await http.post("/admin/gastos/apify", headers=c)).status_code,
    ]
    assert codigos == [403] * 5
    e = h(usuario_equipo)
    r = await http.get("/admin/gastos?mes=2026-12", headers=e)
    assert r.status_code == 200 and r.json()["modelos"]["clasificacion"]
    assert (await http.get("/admin/gastos?mes=diciembre", headers=e)).status_code == 422
