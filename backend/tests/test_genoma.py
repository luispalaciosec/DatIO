"""Genoma (PT-17) con base: clasificación, informe del mes, revisión a mano y quién lo ve."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from api.genoma import clasificar as mod_clasificar
from api.genoma import servicio as mod_servicio
from api.genoma.atributos import leer_etiquetas
from api.genoma.clasificar import clasificar_pendientes
from api.genoma.repositorio import RepositorioGenoma
from api.genoma.servicio import atributos_usables, correr_genoma, generar_informe
from api.main import crear_app
from api.pdf.render import emitir_token_render
from tests.conftest import requiere_db, token_para

pytestmark = requiere_db
HOY = date(2026, 12, 23)
MES = date(2026, 12, 1)
VIGENTE = "https://x.cdninstagram.com/a.jpg?oe=7FFFFFFF"
VENCIDA = "https://x.cdninstagram.com/a.jpg?oe=6AC41179"
ETIQUETA = {
    "tema": "educativo",
    "tono": "informativo",
    "tiene_rostro": True,
    "tiene_texto_img": False,
    "tipo_cta": "suave",
}


async def _publicar(pool, cliente_id: int, n: int, miniatura: str = VIGENTE) -> list[int]:  # type: ignore[no-untyped-def]
    """n reels de Instagram; la primera mitad rinde el triple que la segunda."""
    cuenta = await pool.fetchval(
        "INSERT INTO cuentas_conectadas (cliente_id, plataforma, id_externo) "
        "VALUES ($1, 'meta_ig', $2) RETURNING id",
        cliente_id,
        uuid.uuid4().hex,
    )
    ids = []
    for i in range(n):
        pid = await pool.fetchval(
            "INSERT INTO dim_publicacion (cuenta_id, id_externo, tipo, publicado_en, caption, "
            "thumbnail_url, permalink) VALUES ($1, $2, 'reel', $3, 'Ahorra hoy', $4, $5) "
            "RETURNING id",
            cuenta,
            f"m{i}",
            datetime(2026, 11, 1, 15, tzinfo=UTC) + timedelta(days=i),
            miniatura,
            f"https://instagram.test/{i}",
        )
        await pool.execute(
            "INSERT INTO fct_publicacion_diaria VALUES ($1, $2, 'interacciones', $3)",
            pid,
            HOY,
            60 + i if i < n // 2 else 20 + i % 3,
        )
        ids.append(int(pid))
    return ids


async def _etiquetar(pool, ids: list[int], con_rostro: int) -> None:  # type: ignore[no-untyped-def]
    repo = RepositorioGenoma(pool)
    for i, pid in enumerate(ids):
        e = leer_etiquetas(json.dumps({**ETIQUETA, "tiene_rostro": i < con_rostro}))
        await repo.guardar_etiquetas(pid, e, 10, "prueba")


@pytest.fixture
def ia(monkeypatch):  # type: ignore[no-untyped-def]
    """IA y descarga falsas. `estado['respuesta']` puede ser un texto o una excepción."""
    estado = {"respuesta": json.dumps(ETIQUETA), "llamadas": [], "descargas": []}

    async def completar(tarea, mensajes, config, repo, cliente_id=None, max_tokens=None):  # type: ignore[no-untyped-def]
        estado["llamadas"].append((tarea, mensajes, cliente_id))
        if isinstance(estado["respuesta"], Exception):
            raise estado["respuesta"]
        return estado["respuesta"]

    async def descargar(http, url, lado_maximo=640):  # type: ignore[no-untyped-def]
        estado["descargas"].append(url)
        return b"jpeg", "image/jpeg"

    monkeypatch.setattr(mod_clasificar, "completar", completar)
    monkeypatch.setattr(mod_servicio, "completar", completar)
    monkeypatch.setattr(mod_clasificar, "descargar_reducida", descargar)
    return estado


# ---- clasificación -------------------------------------------------------------------


async def test_clasifica_con_imagen_y_guarda_lo_que_dijo_la_ia(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    [pid] = await _publicar(pool, cliente_a.id, 1)
    r = await clasificar_pendientes(pool, config, cliente_a.id, HOY)
    assert (r.clasificadas, r.fallidas) == (1, 0)
    fila = await pool.fetchrow("SELECT * FROM publicacion_atributos WHERE publicacion_id=$1", pid)
    assert (fila["tema"], fila["tiene_rostro"], fila["largo_copy"]) == ("educativo", True, 10)
    assert json.loads(fila["etiqueta_ia"]) == ETIQUETA
    assert fila["revisado_por"] is None
    tarea, mensajes, cliente = ia["llamadas"][0]
    assert (tarea, cliente) == ("clasificacion", cliente_a.id)
    partes = {p["type"] for p in mensajes[1]["content"]}
    assert partes == {"text", "image_url"}
    # ya clasificada: la noche siguiente no se vuelve a pagar
    assert (await clasificar_pendientes(pool, config, cliente_a.id, HOY)).clasificadas == 0


async def test_miniatura_vencida_se_pide_de_nuevo_y_se_guarda(
    pool, config, cliente_a, ia, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    [pid] = await _publicar(pool, cliente_a.id, 1, VENCIDA)

    async def pedir(cuenta, id_externo, repo, config):  # type: ignore[no-untyped-def]
        assert (cuenta.plataforma, id_externo) == ("meta_ig", "m0")
        return VIGENTE

    monkeypatch.setattr(mod_clasificar, "pedir_miniatura", pedir)
    assert (await clasificar_pendientes(pool, config, cliente_a.id, HOY)).clasificadas == 1
    assert ia["descargas"] == [VIGENTE]
    url = await pool.fetchval("SELECT thumbnail_url FROM dim_publicacion WHERE id = $1", pid)
    assert url == VIGENTE


async def test_sin_miniatura_no_se_llama_a_la_ia(pool, config, cliente_a, ia, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    await _publicar(pool, cliente_a.id, 1, VENCIDA)

    async def pedir(*_):  # type: ignore[no-untyped-def]
        raise RuntimeError("publicación borrada")

    monkeypatch.setattr(mod_clasificar, "pedir_miniatura", pedir)
    r = await clasificar_pendientes(pool, config, cliente_a.id, HOY)
    assert (r.clasificadas, r.sin_miniatura) == (0, 1)
    assert ia["llamadas"] == []


async def test_etiqueta_fuera_de_catalogo_no_se_guarda(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _publicar(pool, cliente_a.id, 1)
    ia["respuesta"] = json.dumps({**ETIQUETA, "tema": "inventado"})
    r = await clasificar_pendientes(pool, config, cliente_a.id, HOY)
    assert (r.clasificadas, r.fallidas) == (0, 1)


async def test_sin_clave_se_detiene_en_el_primer_lote(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _publicar(pool, cliente_a.id, 12)
    ia["respuesta"] = RuntimeError("AuthenticationError")
    r = await clasificar_pendientes(pool, config, cliente_a.id, HOY)
    assert r.detenido and r.clasificadas == 0
    assert len(ia["llamadas"]) == mod_clasificar.EN_PARALELO


# ---- informe -------------------------------------------------------------------------


async def test_informe_con_ia_caida_usa_las_reglas(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _etiquetar(pool, await _publicar(pool, cliente_a.id, 20), 10)
    ia["respuesta"] = RuntimeError("caída")
    await generar_informe(pool, config, cliente_a.id, HOY)
    await pool.execute(
        "UPDATE dim_publicacion SET caption = repeat('palabra ', 20) WHERE cuenta_id IN "
        "(SELECT id FROM cuentas_conectadas WHERE cliente_id = $1)",
        cliente_a.id,
    )
    informe = await RepositorioGenoma(pool).informe(cliente_a.id, MES)
    assert informe is not None
    assert (informe["fuente"], informe["con_revision"], informe["analizadas"]) == (
        "reglas",
        False,
        20,
    )
    [rostro] = [h for h in informe["hallazgos"] if "rostro" in h["texto"]]
    assert (rostro["direccion"], rostro["estado"], len(rostro["publicaciones"])) == (
        "funciona",
        "indicio",
        10,
    )
    assert rostro["publicaciones"][0]["caption"].endswith("palabra…")
    assert rostro["publicaciones"][0]["permalink"].startswith("https://instagram.test/")


async def test_sin_hallazgos_no_llama_a_la_ia_ni_inventa_ideas(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _etiquetar(pool, await _publicar(pool, cliente_a.id, 4), 2)
    await generar_informe(pool, config, cliente_a.id, HOY)
    informe = await RepositorioGenoma(pool).informe(cliente_a.id, MES)
    assert informe is not None and informe["hallazgos"] == [] and informe["ideas"] == []
    assert ia["llamadas"] == []


async def test_corrida_nocturna_genera_un_solo_informe_por_mes(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _publicar(pool, cliente_a.id, 20)
    assert await correr_genoma(pool, config, HOY, solo=cliente_a.id) == []  # sin activar
    await RepositorioGenoma(pool).configurar(cliente_a.id, activo=True)
    [r] = await correr_genoma(pool, config, HOY, solo=cliente_a.id)
    assert r.clasificadas == 20 and r.informe
    [r] = await correr_genoma(pool, config, HOY + timedelta(days=1), solo=cliente_a.id)
    assert not r.informe


async def test_sin_clasificar_casi_todo_no_hay_informe(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    await _publicar(pool, cliente_a.id, 20)
    await RepositorioGenoma(pool).configurar(cliente_a.id, activo=True)
    ia["respuesta"] = RuntimeError("sin clave")
    [r] = await correr_genoma(pool, config, HOY, solo=cliente_a.id)
    assert not r.informe and r.detenido


def test_atributo_con_acuerdo_menor_a_80_no_se_usa() -> None:
    acuerdos = {"tema": 0.79, "tono": 0.8, "tiene_rostro": 1.0}
    con_todo = atributos_usables(30, acuerdos)
    assert "tema" not in con_todo and {"tono", "tiene_rostro", "formato", "dia"} <= con_todo
    assert "tema" in atributos_usables(29, acuerdos)  # aún sin revisión suficiente


# ---- quién lo ve ---------------------------------------------------------------------


def _auth(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_para(email)}"}


@pytest.fixture
async def http(config) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    app = crear_app(config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            yield c


@pytest.fixture
async def reporte(pool, cliente_a) -> AsyncIterator[tuple[int, int]]:  # type: ignore[no-untyped-def]
    plantilla = await pool.fetchval("SELECT id FROM reporte_plantillas WHERE nombre='RRSS Full'")
    bloque = await pool.fetchval("SELECT id FROM reporte_bloques WHERE tipo = 'genoma'")
    inst = await pool.fetchval(
        "INSERT INTO reporte_instancias (cliente_id, plantilla_id, slug_publico) "
        "VALUES ($1, $2, $3) RETURNING id",
        cliente_a.id,
        plantilla,
        cliente_a.slug,
    )
    yield int(inst), int(bloque)
    await pool.execute("DELETE FROM reporte_visitas WHERE instancia_id = $1", inst)


async def _ver(http, slug, reporte, cabeceras) -> tuple[bool, int]:  # type: ignore[no-untyped-def]
    """(la página aparece en el reporte, código de /consulta)"""
    inst, bloque = reporte
    e = await http.get(f"/reportes/{slug}", headers=cabeceras)
    assert e.status_code == 200
    c = await http.post(
        "/consulta",
        json={
            "instancia_id": inst,
            "bloque_id": bloque,
            "desde": "2026-12-01",
            "hasta": "2026-12-22",
        },
        headers=cabeceras,
    )
    return any(p["slug"] == "genoma" for p in e.json()["paginas"]), c.status_code


async def test_solo_el_equipo_lo_ve_hasta_completar_la_revision(
    pool, config, http, cliente_a, usuario_equipo, reporte, ia
) -> None:  # type: ignore[no-untyped-def]
    cliente, equipo = _auth(cliente_a.email), _auth(usuario_equipo)
    render = {"Authorization": f"Bearer {emitir_token_render(config, cliente_a.id, reporte[0])}"}
    repo = RepositorioGenoma(pool)
    assert await _ver(http, cliente_a.slug, reporte, equipo) == (False, 404)  # marca sin Genoma

    await repo.configurar(cliente_a.id, activo=True)
    await _etiquetar(pool, await _publicar(pool, cliente_a.id, 20), 10)
    ia["respuesta"] = RuntimeError("caída")
    await generar_informe(pool, config, cliente_a.id, HOY)
    # el equipo primero: si la respuesta quedara en caché, el cliente la recibiría
    assert await _ver(http, cliente_a.slug, reporte, equipo) == (True, 200)
    assert await _ver(http, cliente_a.slug, reporte, cliente) == (False, 404)
    assert await _ver(http, cliente_a.slug, reporte, render) == (False, 404)

    # visible, pero el informe se calculó sin la revisión: el cliente sigue sin verlo
    await repo.configurar(cliente_a.id, visible_cliente=True)
    assert await _ver(http, cliente_a.slug, reporte, cliente) == (False, 404)
    await pool.execute(
        "UPDATE genoma_informes SET con_revision = TRUE WHERE cliente_id = $1", cliente_a.id
    )
    assert await _ver(http, cliente_a.slug, reporte, cliente) == (True, 200)
    assert await _ver(http, cliente_a.slug, reporte, render) == (True, 200)


async def test_el_editor_no_marca_genoma_como_red_sin_conectar(
    pool, http, cliente_a, usuario_equipo, reporte
) -> None:  # type: ignore[no-untyped-def]
    await RepositorioGenoma(pool).configurar(cliente_a.id, activo=True)
    await _publicar(pool, cliente_a.id, 1)
    r = await http.get(f"/admin/clientes/{cliente_a.id}/reporte", headers=_auth(usuario_equipo))
    [pagina] = [p for p in r.json()["paginas"] if p["slug"] == "genoma"]
    assert pagina["cuentas"] > 0


async def test_otro_cliente_recibe_403(pool, http, cliente_a, cliente_b, reporte) -> None:  # type: ignore[no-untyped-def]
    await RepositorioGenoma(pool).configurar(cliente_a.id, activo=True)
    inst, bloque = reporte
    r = await http.post(
        "/consulta",
        json={
            "instancia_id": inst,
            "bloque_id": bloque,
            "desde": "2026-12-01",
            "hasta": "2026-12-22",
        },
        headers=_auth(cliente_b.email),
    )
    assert r.status_code == 403


# ---- revisión a mano -----------------------------------------------------------------


async def test_admin_del_genoma_es_solo_para_el_equipo(http, cliente_a) -> None:  # type: ignore[no-untyped-def]
    h, base = _auth(cliente_a.email), f"/admin/genoma/{cliente_a.id}"
    codigos = [
        (await http.get("/admin/genoma", headers=h)).status_code,
        (await http.put(base, json={"activo": True}, headers=h)).status_code,
        (await http.get(f"{base}/revision", headers=h)).status_code,
        (await http.put(f"{base}/publicaciones/1", json=ETIQUETA, headers=h)).status_code,
        (await http.post(f"{base}/recalcular", headers=h)).status_code,
    ]
    assert codigos == [403] * 5


async def test_revision_a_ciegas_y_acuerdo(pool, http, cliente_a, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    h, base = _auth(usuario_equipo), f"/admin/genoma/{cliente_a.id}"
    await http.put(base, json={"activo": True}, headers=h)
    [pid] = await _publicar(pool, cliente_a.id, 1)
    await _etiquetar(pool, [pid], 1)

    r = (await http.get(f"{base}/revision", headers=h)).json()
    assert r["siguiente"]["id"] == pid and r["revisadas"] == 0
    # si se mostrara la respuesta de la IA, la persona tendería a copiarla
    assert not set(ETIQUETA) & set(r["siguiente"]) and "etiqueta_ia" not in r["siguiente"]

    mano = {**ETIQUETA, "tema": "promocional"}
    g = await http.put(f"{base}/publicaciones/{pid}", json=mano, headers=h)
    assert g.status_code == 200 and g.json()["ia"] == ETIQUETA
    r = (await http.get(f"{base}/revision", headers=h)).json()
    assert r["siguiente"] is None and r["revisadas"] == 1
    assert r["acuerdos"]["tema"] == 0 and r["acuerdos"]["tono"] == 1
    fila = await pool.fetchrow("SELECT * FROM publicacion_atributos WHERE publicacion_id=$1", pid)
    assert (fila["tema"], fila["revisado_por"]) == ("promocional", usuario_equipo)


async def test_no_se_etiqueta_una_publicacion_de_otra_marca(
    pool, http, cliente_a, cliente_b, usuario_equipo
) -> None:  # type: ignore[no-untyped-def]
    [pid] = await _publicar(pool, cliente_b.id, 1)
    await _etiquetar(pool, [pid], 1)
    r = await http.put(
        f"/admin/genoma/{cliente_a.id}/publicaciones/{pid}",
        json=ETIQUETA,
        headers=_auth(usuario_equipo),
    )
    assert r.status_code == 404


async def test_no_se_muestra_al_cliente_sin_las_30_revisadas(
    http, cliente_a, usuario_equipo
) -> None:  # type: ignore[no-untyped-def]
    r = await http.put(
        f"/admin/genoma/{cliente_a.id}",
        json={"visible_cliente": True},
        headers=_auth(usuario_equipo),
    )
    assert r.status_code == 409
