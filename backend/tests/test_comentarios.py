"""Sentimiento de comentarios: captura sin autor, clasificación, avisos, admin y quién lo ve."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from api.comentarios import captura as mod_captura
from api.comentarios import clasificar as mod_clasificar
from api.comentarios.captura import capturar
from api.comentarios.clasificar import clasificar_pendientes
from api.comentarios.repositorio import RepositorioComentarios
from api.comentarios.servicio import correr_avisos, correr_comentarios
from api.comentarios.texto import enmascarar
from api.etl.mantenimiento import mantenimiento
from api.etl.repositorio import Cuenta
from api.main import crear_app
from tests.conftest import requiere_db, token_para

HOY = date(2026, 12, 24)
AYER = datetime(2026, 12, 23, 17, tzinfo=UTC)
ETIQUETA = {"sentimiento": "negativo", "tema": "queja", "requiere_respuesta": True}


@pytest.mark.parametrize(
    ("entrada", "salida"),
    [
        ("Mi cédula es 0912345678", "Mi cédula es [número]"),
        ("Llámame al +593 99-123-4567 ya", "Llámame al [número] ya"),
        ("escribe a ana.p@mail.com", "escribe a [correo]"),
        ("@juan.perez mira esto", "@usuario mira esto"),
        ("Gané 500 dólares en 2026", "Gané 500 dólares en 2026"),
    ],
)
def test_enmascara_datos_personales(entrada: str, salida: str) -> None:
    assert enmascarar(entrada) == salida


async def _publicacion(pool, cliente_id: int, red: str = "meta_ig") -> tuple[Cuenta, int]:  # type: ignore[no-untyped-def]
    ext = uuid.uuid4().hex
    cuenta = await pool.fetchval(
        "INSERT INTO cuentas_conectadas (cliente_id, plataforma, id_externo) "
        "VALUES ($1, $2, $3) RETURNING id",
        cliente_id,
        red,
        ext,
    )
    pid = await pool.fetchval(
        "INSERT INTO dim_publicacion (cuenta_id, id_externo, tipo, publicado_en, caption, "
        "permalink) VALUES ($1, 'p1', 'reel', $2, 'Ahorra hoy', 'https://red.test/p1') "
        "RETURNING id",
        cuenta,
        AYER - timedelta(days=5),
    )
    await pool.execute(
        "INSERT INTO fct_publicacion_diaria VALUES ($1, $2, 'comentarios', 3)", pid, HOY
    )
    return Cuenta(int(cuenta), cliente_id, red, ext, None), int(pid)


async def _comentar(pool, pid: int, n: int, cuando: datetime = AYER, **campos) -> list[int]:  # type: ignore[no-untyped-def]
    ids = []
    for _ in range(n):
        ids.append(
            await pool.fetchval(
                "INSERT INTO comentarios (publicacion_id, id_externo, publicado_en, texto) "
                "VALUES ($1, $2, $3, 'No sirve la app del banco') RETURNING id",
                pid,
                uuid.uuid4().hex,
                cuando,
            )
        )
    if campos:
        e = {**ETIQUETA, **campos}
        await pool.execute(
            "UPDATE comentarios SET sentimiento=$2, tema=$3, requiere_respuesta=$4, "
            "etiqueta_ia=$5::jsonb WHERE id = ANY($1::bigint[])",
            ids,
            e["sentimiento"],
            e["tema"],
            e["requiere_respuesta"],
            json.dumps(e),
        )
    return ids


@pytest.fixture
def red(monkeypatch):  # type: ignore[no-untyped-def]
    """Graph API falsa: `estado['comentarios']` es la lista cruda o una excepción."""
    estado: dict = {"comentarios": [], "pedidos": []}

    async def token(self) -> str:  # type: ignore[no-untyped-def]
        return "t"

    async def get(self, ruta, token, **params):  # type: ignore[no-untyped-def]
        return {"username": "banco", "access_token": "tp"}

    async def paginado(self, ruta, token, **params):  # type: ignore[no-untyped-def]
        estado["pedidos"].append((ruta, token))
        if isinstance(estado["comentarios"], Exception):
            raise estado["comentarios"]
        return estado["comentarios"]

    for clase in (
        mod_captura.ConectorMetaIGPublicaciones,
        mod_captura.ConectorMetaFBPublicaciones,
    ):
        monkeypatch.setattr(clase, "token_acceso", token)
        monkeypatch.setattr(clase, "get", get)
        monkeypatch.setattr(clase, "get_paginado", paginado)
    return estado


@pytest.fixture
def ia(monkeypatch):  # type: ignore[no-untyped-def]
    estado: dict = {"etiqueta": dict(ETIQUETA), "omitir": set(), "llamadas": [], "error": None}

    async def completar(tarea, mensajes, config, repo, cliente_id=None, max_tokens=None):  # type: ignore[no-untyped-def]
        estado["llamadas"].append((tarea, mensajes, cliente_id))
        if estado["error"]:
            raise estado["error"]
        lote = json.loads(mensajes[1]["content"])
        return json.dumps(
            [{"n": c["n"], **estado["etiqueta"]} for c in lote if c["n"] not in estado["omitir"]]
        )

    monkeypatch.setattr(mod_clasificar, "completar", completar)
    return estado


def _ig(id_: str, texto: str, autor: str = "ana.lopez", respuestas: tuple[str, ...] = ()) -> dict:  # type: ignore[type-arg]
    return {
        "id": id_,
        "text": texto,
        "username": autor,
        "timestamp": "2026-12-23T17:00:00+0000",
        "replies": {"data": [{"username": r} for r in respuestas]},
    }


# ---- captura -------------------------------------------------------------------------


@requiere_db
async def test_captura_sin_autor_ni_datos_personales(pool, config, cliente_a, red) -> None:  # type: ignore[no-untyped-def]
    cuenta, pid = await _publicacion(pool, cliente_a.id)
    red["comentarios"] = [
        _ig("c1", "Mi cédula 0912345678, ayuda"),
        _ig("c2", "Gracias por escribir", autor="banco"),
        _ig("c3", "¿Horario?", respuestas=("banco",)),
        _ig("c4", ""),
    ]
    assert await capturar(pool, config, cuenta, HOY) == 2
    filas = await pool.fetch(
        "SELECT id_externo, texto, respondido FROM comentarios WHERE publicacion_id=$1 "
        "ORDER BY id_externo",
        pid,
    )
    assert [tuple(f) for f in filas] == [
        ("c1", "Mi cédula [número], ayuda", False),
        ("c3", "¿Horario?", True),
    ]
    raw = await pool.fetchval(
        "SELECT payload::text FROM raw_payloads WHERE cuenta_id=$1 AND endpoint='comentarios'",
        cuenta.id,
    )
    assert "Horario" in raw
    for privado in ("ana.lopez", "0912345678", "username"):
        assert privado not in raw


@requiere_db
async def test_captura_facebook_reconoce_a_la_pagina(pool, config, cliente_a, red) -> None:  # type: ignore[no-untyped-def]
    cuenta, pid = await _publicacion(pool, cliente_a.id, "meta_fb")
    fecha = {"created_time": "2026-12-23T17:00:00+0000"}
    red["comentarios"] = [
        {"id": "f1", "message": "Hola", "from": {"id": "9", "name": "Ana"}, **fecha},
        {"id": "f2", "message": "Hola Ana", "from": {"id": cuenta.id_externo}, **fecha},
        {
            "id": "f3",
            "message": "Sin autor",
            "comments": {"data": [{"from": {"id": cuenta.id_externo}}]},
            **fecha,
        },
    ]
    assert await capturar(pool, config, cuenta, HOY) == 2
    assert red["pedidos"] == [("p1/comments", "tp")]
    assert await pool.fetchval(
        "SELECT respondido FROM comentarios WHERE publicacion_id=$1 AND id_externo='f3'", pid
    )


@requiere_db
async def test_borrado_y_editado_en_la_red(pool, config, cliente_a, red) -> None:  # type: ignore[no-untyped-def]
    cuenta, pid = await _publicacion(pool, cliente_a.id)
    red["comentarios"] = [_ig("c1", "Mal"), _ig("c2", "Bien"), _ig("c3", "Regular")]
    await capturar(pool, config, cuenta, HOY)
    await pool.execute(
        "UPDATE comentarios SET sentimiento='neutro', tema='otro', requiere_respuesta=FALSE "
        "WHERE publicacion_id=$1",
        pid,
    )
    await pool.execute(
        "UPDATE comentarios SET revisado_en=now() WHERE publicacion_id=$1 AND id_externo='c3'", pid
    )
    red["comentarios"] = [_ig("c1", "Ahora muy bien"), _ig("c3", "Regular, creo")]
    await capturar(pool, config, cuenta, HOY)
    filas = await pool.fetch(
        "SELECT id_externo, sentimiento FROM comentarios WHERE publicacion_id=$1 "
        "ORDER BY id_externo",
        pid,
    )
    assert [tuple(f) for f in filas] == [("c1", None), ("c3", "neutro")]


@requiere_db
async def test_si_la_red_falla_no_borra_y_el_job_queda_en_error(
    pool, config, cliente_a, red
) -> None:  # type: ignore[no-untyped-def]
    cuenta, pid = await _publicacion(pool, cliente_a.id)
    red["comentarios"] = [_ig("c1", "Hola")]
    await capturar(pool, config, cuenta, HOY)
    red["comentarios"] = RuntimeError("access_token=SECRETO caído")
    await capturar(pool, config, cuenta, HOY)
    assert await pool.fetchval("SELECT count(*) FROM comentarios WHERE publicacion_id=$1", pid) == 1
    job = await pool.fetchrow(
        "SELECT conector, estado::text, error_detalle FROM jobs_ejecucion WHERE cuenta_id=$1 "
        "ORDER BY id DESC LIMIT 1",
        cuenta.id,
    )
    assert (job["conector"], job["estado"]) == ("meta_ig_comentarios", "error")
    assert "SECRETO" not in job["error_detalle"]


# ---- clasificación ---------------------------------------------------------------------


@requiere_db
async def test_clasifica_en_lotes_y_no_repite(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    await _comentar(pool, pid, 25)
    assert await clasificar_pendientes(pool, config, cliente_a.id) == 25
    assert len(ia["llamadas"]) == 2
    assert {(t, c) for t, _, c in ia["llamadas"]} == {("clasificacion", cliente_a.id)}
    fila = await pool.fetchrow("SELECT * FROM comentarios WHERE publicacion_id=$1 LIMIT 1", pid)
    assert (fila["sentimiento"], fila["tema"], fila["requiere_respuesta"]) == (
        "negativo",
        "queja",
        True,
    )
    assert json.loads(fila["etiqueta_ia"]) == ETIQUETA
    assert await clasificar_pendientes(pool, config, cliente_a.id) == 0


@requiere_db
async def test_lo_que_la_ia_omite_o_inventa_queda_pendiente(pool, config, cliente_a, ia) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    await _comentar(pool, pid, 3)
    ia["omitir"] = {2}
    assert await clasificar_pendientes(pool, config, cliente_a.id) == 2
    ia.update(omitir=set(), etiqueta={**ETIQUETA, "sentimiento": "furioso"})
    assert await clasificar_pendientes(pool, config, cliente_a.id) == 0
    ia["error"] = RuntimeError("sin saldo")
    assert await clasificar_pendientes(pool, config, cliente_a.id) == 0
    sin = "SELECT count(*) FROM comentarios WHERE publicacion_id=$1 AND sentimiento IS NULL"
    assert await pool.fetchval(sin, pid) == 1


# ---- corrida y avisos --------------------------------------------------------------------


@requiere_db
async def test_corrida_solo_de_marcas_activas(pool, config, cliente_a, cliente_b, red, ia) -> None:  # type: ignore[no-untyped-def]
    await _publicacion(pool, cliente_a.id)
    await _publicacion(pool, cliente_b.id)
    await RepositorioComentarios(pool).configurar(cliente_a.id, activo=True)
    red["comentarios"] = [_ig("c1", "Hola")]
    await correr_comentarios(pool, config, HOY)
    contar = (
        "SELECT count(*) FROM comentarios m JOIN dim_publicacion p ON p.id=m.publicacion_id "
        "JOIN cuentas_conectadas c ON c.id=p.cuenta_id WHERE c.cliente_id=$1"
    )
    assert await pool.fetchval(contar + " AND m.sentimiento IS NOT NULL", cliente_a.id) == 1
    assert await pool.fetchval(contar, cliente_b.id) == 0


@requiere_db
async def test_aviso_por_varios_negativos_una_sola_vez(pool, config, cliente_a) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    await RepositorioComentarios(pool).configurar(cliente_a.id, activo=True)
    await _comentar(pool, pid, 2, sentimiento="negativo")
    await _comentar(pool, pid, 4, sentimiento="negativo", tema="spam")

    async def avisos() -> list:  # type: ignore[type-arg]
        todos = await correr_avisos(pool, HOY, config.zona_horaria)
        return [a for a in todos if a.cliente_id == cliente_a.id]

    assert await avisos() == []
    await _comentar(pool, pid, 1, sentimiento="negativo")
    [a] = await avisos()
    assert a.tipo == "comentarios" and "3 comentarios negativos el 23/12" in a.titulo
    await pool.execute("UPDATE alertas SET resuelta=TRUE WHERE id=$1", a.id)
    assert await avisos() == []


@requiere_db
async def test_mantenimiento_borra_lo_vencido(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    cuenta, pid = await _publicacion(pool, cliente_a.id)
    ahora = datetime.now(UTC)
    await _comentar(pool, pid, 1, ahora - timedelta(days=420))
    await _comentar(pool, pid, 1, ahora - timedelta(days=300))
    for endpoint, dias in (("comentarios", 40), ("comentarios", 10), ("insights", 40)):
        await pool.execute(
            "INSERT INTO raw_payloads (cuenta_id, endpoint, payload, capturado_en) "
            "VALUES ($1, $2, '[]', $3)",
            cuenta.id,
            endpoint,
            ahora - timedelta(days=dias),
        )
    await mantenimiento(pool)
    assert await pool.fetchval("SELECT count(*) FROM comentarios WHERE publicacion_id=$1", pid) == 1
    raws = await pool.fetch("SELECT endpoint FROM raw_payloads WHERE cuenta_id=$1", cuenta.id)
    assert sorted(r["endpoint"] for r in raws) == ["comentarios", "insights"]


# ---- admin y reporte -----------------------------------------------------------------------


@pytest.fixture
async def http(config) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    app = crear_app(config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as cliente:
            yield cliente


def _auth(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_para(email)}"}


@requiere_db
async def test_pendientes_atender_corregir_y_aislamiento(
    pool, http, cliente_a, cliente_b, usuario_equipo
) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    hace_poco = datetime.now(UTC) - timedelta(days=2)
    uno, dos, tres = await _comentar(pool, pid, 3, hace_poco, sentimiento="negativo")
    await _comentar(pool, pid, 1, hace_poco, tema="spam")
    await pool.execute("UPDATE comentarios SET respondido=TRUE WHERE id=$1", tres)
    base, eq = f"/admin/comentarios/{cliente_a.id}", _auth(usuario_equipo)

    assert (await http.get(f"{base}/pendientes", headers=_auth(cliente_a.email))).status_code == 403
    r = (await http.get(f"{base}/pendientes", headers=eq)).json()
    assert {c["id"] for c in r["comentarios"]} == {uno, dos}
    assert r["total"] == 2

    ajeno = f"/admin/comentarios/{cliente_b.id}/{uno}"
    assert (await http.put(f"{ajeno}/atendido", json={}, headers=eq)).status_code == 404
    etiqueta = {"sentimiento": "neutro", "tema": "otro", "requiere_respuesta": False}
    assert (await http.put(f"{ajeno}/etiquetas", json=etiqueta, headers=eq)).status_code == 404

    assert (await http.put(f"{base}/{uno}/atendido", json={}, headers=eq)).status_code == 200
    r2 = await http.put(f"{base}/{dos}/etiquetas", json=etiqueta, headers=eq)
    assert r2.json()["ia"]["sentimiento"] == "negativo"
    assert (await http.get(f"{base}/pendientes", headers=eq)).json()["total"] == 0
    # Corregir viendo la respuesta de la IA no mide el acuerdo.
    assert (await http.get(f"{base}/revision", headers=eq)).json()["revisados"] == 0
    # …pero sigue en la muestra: si no, los errores conocidos inflarían el acuerdo.
    await pool.execute("DELETE FROM comentarios WHERE publicacion_id=$1 AND id<>$2", pid, dos)
    r3 = (await http.get(f"{base}/revision", headers=eq)).json()
    assert r3["siguiente"]["id"] == dos
    await http.put(f"{base}/{dos}/etiquetas?ciega=true", json=etiqueta, headers=eq)
    r3 = (await http.get(f"{base}/revision", headers=eq)).json()
    assert (r3["siguiente"], r3["revisados"], r3["acuerdos"]["sentimiento"]) == (None, 1, 0)


@requiere_db
async def test_deshacer_atendido_lo_devuelve_a_pendientes(
    pool, http, cliente_a, usuario_equipo
) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    [uno] = await _comentar(pool, pid, 1, datetime.now(UTC), sentimiento="negativo")
    base, eq = f"/admin/comentarios/{cliente_a.id}", _auth(usuario_equipo)
    await http.put(f"{base}/{uno}/atendido", json={}, headers=eq)
    assert (await http.get(f"{base}/pendientes", headers=eq)).json()["total"] == 0
    await http.put(f"{base}/{uno}/atendido", json={"atendido": False}, headers=eq)
    assert (await http.get(f"{base}/pendientes", headers=eq)).json()["total"] == 1


@requiere_db
async def test_visible_exige_revision_y_acuerdo(pool, http, cliente_a, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    ids = await _comentar(pool, pid, 50, sentimiento="negativo")
    url, eq = f"/admin/comentarios/{cliente_a.id}", _auth(usuario_equipo)
    assert (await http.put(url, json={"activo": True}, headers=eq)).status_code == 200
    r = await http.put(url, json={"visible_cliente": True}, headers=eq)
    assert r.status_code == 409 and "50" in r.json()["detail"]
    revisar = (
        "UPDATE comentarios SET revisado_en=now(), revision_ciega=TRUE, sentimiento=$2 "
        "WHERE id = ANY($1::bigint[])"
    )
    await pool.execute(revisar, ids, "neutro")
    r = await http.put(url, json={"visible_cliente": True}, headers=eq)
    assert r.status_code == 409 and "80" in r.json()["detail"]
    await pool.execute(revisar, ids, "negativo")
    assert (await http.put(url, json={"visible_cliente": True}, headers=eq)).status_code == 200


@requiere_db
async def test_bloque_del_reporte(pool, http, cliente_a, cliente_b, usuario_equipo) -> None:  # type: ignore[no-untyped-def]
    _, pid = await _publicacion(pool, cliente_a.id)
    plantilla = await pool.fetchval(
        "INSERT INTO reporte_plantillas (nombre) VALUES ($1) RETURNING id", uuid.uuid4().hex
    )
    pagina = await pool.fetchval(
        "INSERT INTO reporte_paginas (plantilla_id, plataforma, slug, titulo, orden) "
        "VALUES ($1, 'meta_ig', 'publicaciones', 'P', 1) RETURNING id",
        plantilla,
    )
    bloque = await pool.fetchval(
        "INSERT INTO reporte_bloques (pagina_id, tipo, orden, ancho) "
        "VALUES ($1, 'comentarios', 1, 12) RETURNING id",
        pagina,
    )
    slug = uuid.uuid4().hex
    instancia = await pool.fetchval(
        "INSERT INTO reporte_instancias (cliente_id, plantilla_id, nombre_publico, slug_publico) "
        "VALUES ($1, $2, 'R', $3) RETURNING id",
        cliente_a.id,
        plantilla,
        slug,
    )
    cuerpo = {
        "instancia_id": instancia,
        "bloque_id": bloque,
        "desde": "2026-12-01",
        "hasta": "2026-12-24",
    }

    async def pedir(email: str) -> httpx.Response:
        return await http.post("/consulta", json=cuerpo, headers=_auth(email))

    async def en_estructura(email: str) -> bool:
        r = (await http.get(f"/reportes/{slug}", headers=_auth(email))).json()
        return any(b["tipo"] == "comentarios" for p in r["paginas"] for b in p["bloques"])

    assert (await pedir(usuario_equipo)).status_code == 404  # marca sin activar
    repo = RepositorioComentarios(pool)
    await repo.configurar(cliente_a.id, activo=True)
    await _comentar(pool, pid, 15, sentimiento="negativo")
    await _comentar(pool, pid, 4, sentimiento="positivo", tema="elogio")
    await _comentar(pool, pid, 6, sentimiento="neutro", tema="spam")
    assert await en_estructura(usuario_equipo) and not await en_estructura(cliente_a.email)
    assert (await pedir(cliente_a.email)).status_code == 404
    assert (await pedir(cliente_b.email)).status_code == 403

    d = (await pedir(usuario_equipo)).json()["datos"]
    assert (d["total"], d["minimo"], d["spam"], d["sentimientos"]) == (19, 20, 6, [])
    await _comentar(pool, pid, 1, sentimiento="positivo", tema="elogio")
    await repo.configurar(cliente_a.id, visible_cliente=True)
    assert await en_estructura(cliente_a.email)
    d = (await pedir(cliente_a.email)).json()["datos"]
    assert [(s["sentimiento"], s["n"], s["porcentaje"]) for s in d["sentimientos"]] == [
        ("positivo", 5, 25),
        ("neutro", 0, 0),
        ("negativo", 15, 75),
    ]
    assert d["temas"] == [{"tema": "queja", "n": 15}, {"tema": "elogio", "n": 5}]
    assert {e["sentimiento"] for e in d["ejemplos"]} == {"positivo", "negativo"}
    await pool.execute(
        "UPDATE comentarios SET texto = repeat('muy mal ', 40) WHERE publicacion_id=$1", pid
    )
    largo = (await pedir(cliente_a.email)).json()["datos"]["ejemplos"][0]["texto"]
    assert largo.endswith("mal…") and len(largo) <= 241
    # Etiquetar a un amigo no es un ejemplo útil, y la fecha es la de Ecuador.
    noche = datetime(2026, 12, 24, 3, tzinfo=UTC)
    await _comentar(pool, pid, 1, noche, sentimiento="neutro", tema="otro")
    await _comentar(pool, pid, 1, noche, sentimiento="positivo", tema="elogio")
    ejemplos = (await pedir(cliente_a.email)).json()["datos"]["ejemplos"]
    assert [(e["sentimiento"], e["publicado_en"]) for e in ejemplos] == [
        ("positivo", "2026-12-23"),
        ("negativo", "2026-12-23"),
    ]
