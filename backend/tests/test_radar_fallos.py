"""Radar: perfiles que fallan (motivo, pausa y aviso) y captura corta de Facebook y TikTok."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from api.admin.repositorio import RepositorioAdmin
from api.alertas.repositorio import RepositorioAlertas
from api.alertas.servicio import correr_alertas
from api.config import Configuracion
from api.etl import radar
from api.etl.radar import CorridaApifyError, correr_radar, entrada_actor, motivo_error
from api.etl.radar_estado import estado_radar
from tests.conftest import requiere_db, token_para


def cabecera(email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_para(email)}"}


def _error_http(codigo: int, texto: str) -> httpx.HTTPStatusError:
    peticion = httpx.Request("POST", "https://api.apify.com/v2/acts/x/runs")
    respuesta = httpx.Response(codigo, text=texto, request=peticion)
    return httpx.HTTPStatusError("error", request=peticion, response=respuesta)


def _video(handle: str, n: int, dias: int, compartidos: int = 1) -> dict[str, Any]:
    fecha = datetime.now(UTC) - timedelta(days=dias)
    return {
        "id": f"{handle}-{n}",
        "input": handle,
        "createTimeISO": fecha.isoformat(),
        "diggCount": 10,
        "commentCount": 1,
        "shareCount": compartidos,
        "authorMeta": {"name": handle, "fans": 1000, "video": 50},
    }


NO_EXISTE = {
    "error": "This profile/hashtag does not exist.",
    "errorCode": "NOT_FOUND",
    "url": "https://www.tiktok.com/@malo",
    "input": "malo",
}


class ApifyFalso:
    """Sustituye ejecutar_actor: respuestas por actor y registro de lo que se pidió."""

    def __init__(self) -> None:
        self.respuestas: dict[str, Any] = {}
        self.pedidos: list[tuple[str, dict[str, Any]]] = []

    async def __call__(
        self, config: Configuracion, actor: str, entrada: dict[str, Any], timeout_seg: int = 300
    ) -> tuple[list[dict[str, Any]], float, str]:
        self.pedidos.append((actor, entrada))
        r = self.respuestas.get(actor, [])
        if isinstance(r, Exception):
            raise r
        return (r(entrada) if callable(r) else r), 0.01, f"run-{len(self.pedidos)}"

    def de(self, red: str) -> list[dict[str, Any]]:
        return [e for a, e in self.pedidos if a == radar.ACTORES[red]]


@pytest.fixture
def apify(monkeypatch: pytest.MonkeyPatch) -> ApifyFalso:
    falso = ApifyFalso()
    monkeypatch.setattr(radar, "ejecutar_actor", falso)
    return falso


@pytest.fixture
def cfg(config: Configuracion) -> Configuracion:
    return config.model_copy(update={"apify_token": "token-de-prueba"})


@pytest.fixture
async def competidor(pool, cliente_a) -> AsyncIterator[Any]:  # type: ignore[no-untyped-def]
    async def crear(plataforma: str, handle: str) -> int:
        return int(
            await pool.fetchval(
                "INSERT INTO cliente_competidores (cliente_id, plataforma, nombre, handle, orden) "
                "VALUES ($1, $2, $3, $4, 0) RETURNING id",
                cliente_a.id,
                plataforma,
                f"Rival {handle}",
                handle,
            )
        )

    yield crear
    await pool.execute(
        "DELETE FROM raw_payloads WHERE competidor_id IN "
        "(SELECT id FROM cliente_competidores WHERE cliente_id = $1)",
        cliente_a.id,
    )
    await pool.execute("DELETE FROM alertas WHERE cliente_id = $1", cliente_a.id)
    await pool.execute("DELETE FROM cliente_competidores WHERE cliente_id = $1", cliente_a.id)


async def _fila(pool, kid: int) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return dict(
        await pool.fetchrow(
            "SELECT fallos, fallo_motivo, fallo_en FROM cliente_competidores WHERE id = $1", kid
        )
    )


async def _envejecer(pool, kid: int, dias: int = 1) -> None:  # type: ignore[no-untyped-def]
    await pool.execute(
        "UPDATE cliente_competidores SET fallo_en = fallo_en - $2::int WHERE id = $1", kid, dias
    )


# ---- sin base --------------------------------------------------------------------------


def test_captura_corta_pide_seis_y_sin_fijados() -> None:
    corta = entrada_actor("tiktok", ["a"], 6)
    assert corta["resultsPerPage"] == 6 and corta["excludePinnedPosts"] is True
    completa = entrada_actor("tiktok", ["a"])
    assert completa["resultsPerPage"] == 12 and completa["excludePinnedPosts"] is False
    assert entrada_actor("meta_fb_publicaciones", ["a"], 6)["resultsLimit"] == 6


def test_motivo_distingue_credito_de_caida() -> None:
    assert motivo_error(_error_http(402, "")) == "sin_credito"
    assert motivo_error(_error_http(403, "Monthly usage hard limit exceeded")) == "sin_credito"
    assert motivo_error(_error_http(403, "insufficient permissions")) == "apify"
    assert motivo_error(_error_http(500, "")) == "apify"
    envuelto = CorridaApifyError("x", {"a": "1"})
    envuelto.__cause__ = _error_http(402, "")
    assert motivo_error(envuelto) == "sin_credito"
    assert motivo_error(TimeoutError()) == "apify"


def test_estado_radar() -> None:
    ayer = date(2026, 12, 29)
    assert estado_radar("youtube", 0, None, None) == "sin_soporte"
    assert estado_radar("tiktok", 0, None, None) == "pendiente"
    assert estado_radar("tiktok", 0, None, ayer) == "ok"
    assert estado_radar("tiktok", 1, "no_existe", ayer) == "fallo"
    assert estado_radar("tiktok", 2, "no_existe", ayer) == "pausado"
    assert estado_radar("tiktok", 0, "apify", ayer) == "sin_servicio"


# ---- fallos del perfil -----------------------------------------------------------------


@requiere_db
async def test_perfil_inexistente_se_pausa_al_segundo_dia(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("tiktok", "malo")
    apify.respuestas[radar.ACTORES["tiktok"]] = [NO_EXISTE]
    r = await correr_radar(repo, cfg, cliente_a.id)
    assert r.competidores == 0 and "no existe" in r.errores[kid]
    assert (await _fila(pool, kid))["fallo_motivo"] == "no_existe"
    # Otra corrida el mismo día no suma un segundo fallo.
    await correr_radar(repo, cfg, cliente_a.id)
    assert (await _fila(pool, kid))["fallos"] == 1
    await _envejecer(pool, kid)
    await correr_radar(repo, cfg, cliente_a.id)
    assert (await _fila(pool, kid))["fallos"] == 2
    # Pausado: ni siquiera forzando la captura se vuelve a pagar.
    antes = len(apify.pedidos)
    await correr_radar(repo, cfg, cliente_a.id, forzar=True)
    assert len(apify.pedidos) == antes


@requiere_db
async def test_una_captura_correcta_limpia_el_fallo(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("tiktok", "malo")
    apify.respuestas[radar.ACTORES["tiktok"]] = [NO_EXISTE]
    await correr_radar(repo, cfg, cliente_a.id)
    apify.respuestas[radar.ACTORES["tiktok"]] = [_video("malo", 1, 1)]
    r = await correr_radar(repo, cfg, cliente_a.id)
    assert r.competidores == 1
    assert await _fila(pool, kid) == {"fallos": 0, "fallo_motivo": None, "fallo_en": None}


@requiere_db
async def test_facebook_vacio_no_paga_anuncios(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    malo, bueno = await competidor("meta_fb", "profile.php"), await competidor("meta_fb", "buena")
    vacio = {"url": "https://www.facebook.com/profile.php", "error": "no_items"}
    pagina = {"pageUrl": "https://www.facebook.com/buena", "followers": 100}
    apify.respuestas[radar.ACTORES["meta_fb"]] = [vacio, pagina]
    apify.respuestas[radar.ACTORES["meta_fb_publicaciones"]] = [vacio]
    await correr_radar(repo, cfg, cliente_a.id)
    assert (await _fila(pool, malo))["fallo_motivo"] == "sin_datos"
    assert (await _fila(pool, bueno))["fallos"] == 0
    assert [u["url"] for u in apify.de("pauta")[0]["urls"]] == ["https://www.facebook.com/buena"]


@requiere_db
async def test_caida_de_apify_no_culpa_al_perfil(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("tiktok", "bueno")
    apify.respuestas[radar.ACTORES["tiktok"]] = _error_http(402, "")
    await correr_radar(repo, cfg, cliente_a.id)
    fila = await _fila(pool, kid)
    assert fila["fallos"] == 0 and fila["fallo_motivo"] == "sin_credito"


@requiere_db
async def test_si_todos_vienen_vacios_es_apify(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    ids = [await competidor("meta_ig", h) for h in ("uno", "dos", "tres")]
    apify.respuestas[radar.ACTORES["meta_ig"]] = []
    await correr_radar(repo, cfg, cliente_a.id)
    for kid in ids:
        fila = await _fila(pool, kid)
        assert fila["fallos"] == 0 and fila["fallo_motivo"] == "apify"


@requiere_db
async def test_costo_de_la_primera_corrida_de_facebook_no_se_pierde(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("meta_fb", "buena")
    apify.respuestas[radar.ACTORES["meta_fb"]] = [
        {"pageUrl": "https://www.facebook.com/buena", "followers": 100}
    ]
    apify.respuestas[radar.ACTORES["meta_fb_publicaciones"]] = _error_http(402, "")
    await correr_radar(repo, cfg, cliente_a.id)
    params = await pool.fetchval("SELECT params FROM raw_payloads WHERE competidor_id = $1", kid)
    params = json.loads(params) if isinstance(params, str) else params
    assert params["runs"] == {radar.ACTORES["meta_fb"]: "run-1"}
    assert (await _fila(pool, kid))["fallo_motivo"] == "sin_credito"


# ---- captura corta ---------------------------------------------------------------------


@requiere_db
async def test_semana_siguiente_pide_seis_y_promedia_doce(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("tiktok", "activo")
    actor = radar.ACTORES["tiktok"]
    # Primera vez: 12, uno cada 3 días.
    apify.respuestas[actor] = [_video("activo", n, 3 * n + 7, compartidos=4) for n in range(12)]
    await correr_radar(repo, cfg, cliente_a.id)
    assert apify.de("tiktok")[0]["resultsPerPage"] == 12
    await pool.execute(
        "UPDATE fct_competidor_snapshot SET fecha_snapshot = fecha_snapshot - 7 "
        "WHERE competidor_id = $1",
        kid,
    )
    # Una semana después: 6 (dos nuevas y cuatro ya conocidas).
    nuevas = [_video("activo", 100 + n, n, compartidos=4) for n in range(2)]
    apify.respuestas[actor] = nuevas + [
        _video("activo", n, 3 * n + 7, compartidos=4) for n in range(4)
    ]
    await correr_radar(repo, cfg, cliente_a.id)
    assert apify.de("tiktok")[1]["resultsPerPage"] == 6
    valores = {
        f["metrica_codigo"]: f["valor"]
        for f in await pool.fetch(
            "SELECT DISTINCT ON (metrica_codigo) metrica_codigo, valor "
            "FROM fct_competidor_snapshot WHERE competidor_id = $1 "
            "ORDER BY metrica_codigo, fecha_snapshot DESC",
            kid,
        )
    }
    # 12 publicaciones x (10 me gusta + 1 comentario + 4 compartidos)
    assert valores["interacciones"] == Decimal(180)
    assert valores["interacciones_promedio"] == Decimal(15)


@requiere_db
@pytest.mark.parametrize("caso", ["pocas", "atrasado", "muy_activo", "sin_compartidos"])
async def test_pide_doce_cuando_el_historial_no_alcanza(  # type: ignore[no-untyped-def]
    repo, pool, cliente_a, competidor, caso
) -> None:
    kid = await competidor("tiktok", "x")
    hoy = date.today()
    ultimo = hoy - timedelta(days=30 if caso == "atrasado" else 7)
    await repo.upsert_snapshot_competidor(kid, ultimo, {"seguidores": Decimal(1)})
    cuantas = 5 if caso == "pocas" else 14
    await repo.upsert_publicaciones_competidor(
        kid,
        ultimo,
        [
            {
                "id_externo": str(n),
                "publicado_en": datetime.combine(ultimo, datetime.min.time(), UTC)
                - timedelta(days=0 if caso == "muy_activo" else 3 * n),
                **({} if caso == "sin_compartidos" else {"compartidos": Decimal(0)}),
            }
            for n in range(cuantas)
        ],
    )
    (c,) = await repo.competidores_para_radar(7, cliente_a.id)
    assert c["al_dia"] is False
    if caso == "atrasado":  # el mismo historial, visto a tiempo, sí alcanza
        await repo.upsert_snapshot_competidor(kid, hoy - timedelta(days=7), {"seguidores": 1})
        assert (await repo.competidores_para_radar(7, cliente_a.id))[0]["al_dia"] is True


# ---- avisos y corrección ---------------------------------------------------------------


@requiere_db
async def test_alerta_dice_que_perfil_corregir_y_se_cierra(  # type: ignore[no-untyped-def]
    pool, cliente_a, competidor
) -> None:
    kid = await competidor("tiktok", "malo")
    await pool.execute(
        "UPDATE cliente_competidores SET fallos = 2, fallo_motivo = 'no_existe', "
        "fallo_en = current_date WHERE id = $1",
        kid,
    )
    repo = RepositorioAlertas(pool)
    await correr_alertas(repo, date.today())
    consulta = "SELECT titulo FROM alertas WHERE detalle->>'clave' = $1 AND NOT resuelta"
    titulo = await pool.fetchval(consulta, f"radar_perfil:{kid}")
    assert "TikTok" in titulo and "«malo»" in titulo and "no existe" in titulo
    # Con el único perfil pausado no se culpa además al token de Apify.
    assert await pool.fetchval(consulta, f"radar_atrasado:{cliente_a.id}") is None
    await RepositorioAdmin(pool).actualizar_competidor(kid, {"handle": "bueno"})
    await correr_alertas(repo, date.today())
    assert await pool.fetchval(consulta, f"radar_perfil:{kid}") is None


@requiere_db
async def test_alerta_de_credito_es_una_por_cliente(  # type: ignore[no-untyped-def]
    pool, cliente_a, competidor
) -> None:
    for h in ("uno", "dos"):
        kid = await competidor("tiktok", h)
        await pool.execute(
            "UPDATE cliente_competidores SET fallo_motivo = 'sin_credito', "
            "fallo_en = current_date WHERE id = $1",
            kid,
        )
    await correr_alertas(RepositorioAlertas(pool), date.today())
    titulos = await pool.fetch(
        "SELECT titulo FROM alertas WHERE detalle->>'clave' = $1", f"radar_apify:{cliente_a.id}"
    )
    assert len(titulos) == 1 and "crédito" in titulos[0]["titulo"]


@requiere_db
async def test_corregir_el_usuario_reanuda_la_captura(  # type: ignore[no-untyped-def]
    pool, http, usuario_equipo, cliente_a, competidor
) -> None:
    kid, otro = await competidor("tiktok", "malo"), await competidor("tiktok", "ocupado")
    await competidor("youtube", "@canal")
    await pool.execute(
        "UPDATE cliente_competidores SET fallos = 2, fallo_motivo = 'no_existe', "
        "fallo_en = current_date WHERE id = $1",
        kid,
    )
    ficha = await http.get(
        f"/admin/clientes/{cliente_a.id}/competidores", headers=cabecera(usuario_equipo)
    )
    por_handle = {c["handle"]: c for c in ficha.json()}
    assert por_handle["malo"]["estado_radar"] == "pausado"
    assert por_handle["malo"]["fallo_motivo"] == "no_existe"
    assert por_handle["@canal"]["estado_radar"] == "sin_soporte"
    ruta = f"/admin/competidores/{kid}"
    repetido = await http.patch(ruta, json={"handle": "ocupado"}, headers=cabecera(usuario_equipo))
    assert repetido.status_code == 409
    # Cambiar el nombre no reanuda; guardar el usuario, aunque sea el mismo, sí.
    await http.patch(ruta, json={"nombre": "Otro nombre"}, headers=cabecera(usuario_equipo))
    assert (await _fila(pool, kid))["fallos"] == 2
    ok = await http.patch(
        ruta, json={"handle": "https://www.tiktok.com/@malo"}, headers=cabecera(usuario_equipo)
    )
    assert ok.status_code == 200
    assert (await _fila(pool, kid))["fallos"] == 0
    assert otro != kid


@requiere_db
async def test_un_cliente_no_corrige_competidores(  # type: ignore[no-untyped-def]
    http, cliente_a, competidor
) -> None:
    kid = await competidor("tiktok", "malo")
    r = await http.patch(
        f"/admin/competidores/{kid}", json={"handle": "x"}, headers=cabecera(cliente_a.email)
    )
    assert r.status_code == 403


@requiere_db
async def test_usuario_cambiado_se_captura_de_nuevo_sin_mezclar_cuentas(  # type: ignore[no-untyped-def]
    repo, pool, cfg, cliente_a, competidor, apify
) -> None:
    kid = await competidor("tiktok", "equivocado")
    admin = RepositorioAdmin(pool)
    actor = radar.ACTORES["tiktok"]
    apify.respuestas[actor] = [_video("equivocado", n, n * 3) for n in range(12)]
    await correr_radar(repo, cfg, cliente_a.id)
    # Guardar el mismo usuario sin fallos no paga otra captura.
    await admin.actualizar_competidor(kid, {"handle": "equivocado"})
    assert await repo.competidores_para_radar(7, cliente_a.id) == []

    await admin.actualizar_competidor(kid, {"handle": "correcto"})
    assert (await admin.competidores(cliente_a.id))[0]["estado_radar"] == "pendiente"
    (c,) = await repo.competidores_para_radar(7, cliente_a.id)
    assert c["al_dia"] is False  # se piden 12: el historial es de otra cuenta
    apify.respuestas[actor] = [_video("correcto", 1, 1)]
    await correr_radar(repo, cfg, cliente_a.id)
    assert (await admin.competidores(cliente_a.id))[0]["estado_radar"] == "ok"
    assert await repo.competidores_para_radar(7, cliente_a.id) == []
    historial = await repo.ultimas_publicaciones_competidor(kid, 12)
    assert [p["id_externo"] for p in historial] == ["correcto-1"]
