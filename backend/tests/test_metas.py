"""Metas mensuales por red: estado, reporte, API del equipo y avisos."""

from collections.abc import AsyncIterator
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from api.main import crear_app
from api.metas import servicio as mod_servicio
from api.metas.avisos import correr_metas
from api.metas.calculo import estado_meta
from api.metas.repositorio import RepositorioMetas
from api.metas.servicio import avance_metas
from api.prediccion.pacing import calcular_pacing
from tests.conftest import ClientePrueba, requiere_db, token_para

DIC = date(2026, 12, 1)


def _plana(desde: date, hasta: date, valor: float = 100.0) -> dict[date, float]:
    return {desde + timedelta(days=i): valor for i in range((hasta - desde).days + 1)}


@pytest.mark.parametrize(
    ("dias", "meta", "esperado"),
    [
        (20, 2000, "cumplida"),  # 20 días x 100
        (20, 3444, "en_camino"),  # cierre 3.100: 90,01 %
        (20, 3445, "en_riesgo"),  # 89,99 %
        (9, 9000, "en_riesgo"),  # día 10, con 9 días de datos
        (8, 9000, "pronto"),  # día 9: baja, pero todavía no se afirma
        (8, 3100, "en_camino"),
        (0, 3100, "sin_proyeccion"),
    ],
)
def test_estado_del_mes_en_curso(dias: int, meta: float, esperado: str) -> None:
    hasta = DIC + timedelta(days=dias - 1)
    p = calcular_pacing(_plana(date(2026, 11, 1), hasta), hasta + timedelta(days=1), mes=DIC)
    assert estado_meta(p, meta, cerrado=False) == esperado


def test_estado_del_mes_cerrado() -> None:
    enero = date(2027, 1, 5)
    completo = calcular_pacing(_plana(date(2026, 11, 1), date(2026, 12, 31)), enero, mes=DIC)
    assert estado_meta(completo, 3100, cerrado=True) == "cumplida"
    assert estado_meta(completo, 3101, cerrado=True) == "no_cumplida"
    # Faltan días: con lo que hay no se puede afirmar que no se cumplió.
    cortado = calcular_pacing(_plana(date(2026, 11, 1), date(2026, 12, 20)), enero, mes=DIC)
    assert estado_meta(cortado, 3101, cerrado=True) == "sin_proyeccion"


async def _datos(
    pool: asyncpg.Pool, c: ClientePrueba, serie: dict[date, float], metrica: str = "sesiones"
) -> None:
    await pool.executemany(
        "INSERT INTO fct_metrica_diaria (cuenta_id, fecha, metrica_codigo, valor, fecha_snapshot) "
        "VALUES ($1, $2, $3, $4, $2)",
        [(c.cuenta.id, f, metrica, v) for f, v in serie.items()],
    )


@pytest.fixture
async def http(config, monkeypatch) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(mod_servicio, "hoy_en", lambda _: date(2026, 12, 21))
    monkeypatch.setattr("api.resolvedores.pacing_mes.hoy_en", lambda _: date(2026, 12, 21))
    app = crear_app(config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as cliente:
            yield cliente


def _aut(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_para(email)}"}


@requiere_db
async def test_el_equipo_crea_cambia_y_quita_metas(pool, http, cliente_a, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    await _datos(pool, cliente_a, _plana(date(2026, 11, 1), date(2026, 12, 20)))
    await _datos(pool, cliente_a, _plana(date(2026, 12, 1), date(2026, 12, 20)), "tasa_rebote")
    ruta, h = f"/admin/clientes/{cliente_a.id}/metas", _aut(usuario_equipo)
    r = (await http.get(ruta, headers=h)).json()
    assert r["metas"] == []
    assert [(o["plataforma"], o["metrica"]) for o in r["opciones"]] == [("ga4", "sesiones")]

    nueva = {"plataforma": "ga4", "metrica": "sesiones", "valor": 5000}
    creada = await http.post(ruta, headers=h, json=nueva)
    assert creada.status_code == 201
    assert (await http.post(ruta, headers=h, json=nueva)).status_code == 409
    rebote = {**nueva, "metrica": "tasa_rebote"}
    assert (await http.post(ruta, headers=h, json=rebote)).status_code == 422
    assert (await http.post(ruta, headers=h, json={**nueva, "valor": 0})).status_code == 422

    m = (await http.get(ruta, headers=h)).json()["metas"][0]
    assert (m["estado"], m["acumulado"], m["valor"]) == ("en_riesgo", 2000, 5000)
    assert m["proyeccion"] == pytest.approx(3100)
    una = f"{ruta}/{creada.json()['id']}"
    assert (await http.put(una, headers=h, json={"valor": 2000})).status_code == 200
    assert (await http.get(ruta, headers=h)).json()["metas"][0]["estado"] == "cumplida"
    assert (await http.delete(una, headers=h)).status_code == 200
    assert (await http.get(ruta, headers=h)).json()["metas"] == []


@requiere_db
async def test_metas_aisladas_por_cliente(pool, http, cliente_a, cliente_b, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    meta = await RepositorioMetas(pool).crear(cliente_a.id, "ga4", "sesiones", 100)
    propia = f"/admin/clientes/{cliente_a.id}/metas"
    assert (await http.get(propia, headers=_aut(cliente_a.email))).status_code == 403
    r = await http.put(f"{propia}/{meta}", headers=_aut(cliente_a.email), json={"valor": 1})
    assert r.status_code == 403
    ajena = f"/admin/clientes/{cliente_b.id}/metas/{meta}"
    h = _aut(usuario_equipo)
    assert (await http.put(ajena, headers=h, json={"valor": 1})).status_code == 404
    assert (await http.delete(ajena, headers=h)).status_code == 404


@requiere_db
async def test_el_reporte_muestra_la_meta_solo_si_existe(
    pool, http, cliente_a, cliente_b, usuario_equipo
) -> None:  # type: ignore[no-untyped-def]
    await _datos(pool, cliente_a, _plana(date(2026, 11, 1), date(2026, 12, 20)))
    plantilla = await pool.fetchval(
        "INSERT INTO reporte_plantillas (nombre) VALUES ('metas-' || $1) RETURNING id",
        cliente_a.slug,
    )
    pagina = await pool.fetchval(
        "INSERT INTO reporte_paginas (plantilla_id, plataforma, slug, titulo, orden) "
        "VALUES ($1, 'ga4', 'metricas', 'Web', 1) RETURNING id",
        plantilla,
    )
    metas, pacing = [
        await pool.fetchval(
            "INSERT INTO reporte_bloques (pagina_id, tipo, orden, config) "
            "VALUES ($1, $2, $3, $4::jsonb) RETURNING id",
            pagina,
            tipo,
            orden,
            config,
        )
        for tipo, orden, config in (
            ("metas", 1, "{}"),
            ("pacing_mes", 2, '{"metrica": "sesiones"}'),
        )
    ]
    instancia = await pool.fetchval(
        "INSERT INTO reporte_instancias (cliente_id, plantilla_id, slug_publico) "
        "VALUES ($1, $2, $3) RETURNING id",
        cliente_a.id,
        plantilla,
        cliente_a.slug,
    )
    try:
        h = _aut(cliente_a.email)

        async def tipos() -> list[str]:
            r = await http.get(f"/reportes/{cliente_a.slug}", headers=h)
            return [b["tipo"] for b in r.json()["paginas"][0]["bloques"]]

        async def consulta(bloque: int, email: str = cliente_a.email) -> httpx.Response:
            return await http.post(
                "/consulta",
                headers=_aut(email),
                json={
                    "instancia_id": instancia,
                    "bloque_id": bloque,
                    "desde": "2026-11-23",
                    "hasta": "2026-12-20",
                },
            )

        assert await tipos() == ["pacing_mes"]
        assert (await consulta(pacing)).json()["datos"]["objetivo"] is None
        repo = RepositorioMetas(pool)
        # Por la API: así también se comprueba que la caché de /consulta se vacía.
        r = await http.post(
            f"/admin/clientes/{cliente_a.id}/metas",
            headers=_aut(usuario_equipo),
            json={"plataforma": "ga4", "metrica": "sesiones", "valor": 3100},
        )
        assert r.status_code == 201
        await repo.crear(cliente_b.id, "gsc", "clics_busqueda", 7)
        assert await tipos() == ["metas", "pacing_mes"]
        r = (await consulta(metas)).json()["datos"]
        assert [(m["metrica"], m["estado"]) for m in r["metas"]] == [("sesiones", "en_camino")]
        assert r["cerrado"] is False
        assert (await consulta(pacing)).json()["datos"]["objetivo"] == 3100
        assert (await consulta(metas, cliente_b.email)).status_code == 403
    finally:
        await pool.execute("DELETE FROM reporte_instancias WHERE id = $1", instancia)
        await pool.execute("DELETE FROM reporte_plantillas WHERE id = $1", plantilla)


async def _avisos(pool: asyncpg.Pool, c: ClientePrueba, hoy: date) -> list[str]:
    return [a.titulo for a in await correr_metas(pool, hoy) if a.cliente_id == c.id]


async def _abiertas(pool: asyncpg.Pool, c: ClientePrueba) -> int:
    return int(
        await pool.fetchval(
            "SELECT count(*) FROM alertas WHERE cuenta_id = $1 AND tipo = 'meta' AND NOT resuelta",
            c.cuenta.id,
        )
    )


@requiere_db
async def test_aviso_de_riesgo_una_vez_y_se_cierra_solo(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    await _datos(pool, cliente_a, _plana(date(2026, 11, 1), date(2026, 12, 20)))
    repo = RepositorioMetas(pool)
    meta = await repo.crear(cliente_a.id, "ga4", "sesiones", 5000)
    assert await _avisos(pool, cliente_a, date(2026, 12, 9)) == []  # antes del día 10
    (titulo,) = await _avisos(pool, cliente_a, date(2026, 12, 21))
    assert "Sitio web" in titulo and "5.000" in titulo and "3.100" in titulo and "62 %" in titulo
    assert await _avisos(pool, cliente_a, date(2026, 12, 21)) == []
    assert await _abiertas(pool, cliente_a) == 1

    await pool.execute(
        "UPDATE alertas SET resuelta = TRUE WHERE cuenta_id = $1", cliente_a.cuenta.id
    )
    assert await _avisos(pool, cliente_a, date(2026, 12, 21)) == []  # resuelta a mano: no insiste
    await pool.execute(
        "UPDATE alertas SET resuelta = FALSE WHERE cuenta_id = $1", cliente_a.cuenta.id
    )
    await repo.cambiar(cliente_a.id, meta, 3100)
    assert await _avisos(pool, cliente_a, date(2026, 12, 21)) == []
    assert await _abiertas(pool, cliente_a) == 0


@requiere_db
async def test_la_meta_alcanzada_el_ultimo_dia_se_avisa_el_dia_1(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    await _datos(pool, cliente_a, _plana(date(2026, 11, 1), date(2026, 12, 31)))
    await RepositorioMetas(pool).crear(cliente_a.id, "ga4", "sesiones", 3100)
    (titulo,) = await _avisos(pool, cliente_a, date(2027, 1, 1))
    assert "cumplió" in titulo and "diciembre" in titulo
    assert await _avisos(pool, cliente_a, date(2027, 1, 1)) == []


@requiere_db
async def test_seguidores_se_mide_por_nivel(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    serie = {date(2026, 11, 1) + timedelta(days=i): 1000.0 + 10 * i for i in range(50)}
    await _datos(pool, cliente_a, serie, "seguidores")
    await RepositorioMetas(pool).crear(cliente_a.id, "ga4", "seguidores", 1600)
    (m,) = await avance_metas(pool, cliente_a.id, DIC, date(2026, 12, 21))
    assert (m["acumulado"], m["proyeccion"], m["estado"]) == (1490, 1600, "en_camino")
