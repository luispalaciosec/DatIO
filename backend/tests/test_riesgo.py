"""B · Cuentas en riesgo: reglas, corrida semanal con foto y correo interno al equipo."""

from datetime import UTC, date, datetime, timedelta

from api.config import Configuracion
from api.riesgo.correo import enviar_riesgo, renderizar_riesgo
from api.riesgo.repositorio import RepositorioRiesgo
from api.riesgo.servicio import (
    DatosMarca,
    EvaluacionRiesgo,
    Senal,
    correr_riesgo,
    evaluar,
    lunes_de,
    nivel_de,
    tendencia,
)
from tests.conftest import requiere_db

AHORA = datetime(2026, 12, 14, tzinfo=UTC)  # lunes


def _datos(**cambios) -> DatosMarca:  # type: ignore[no-untyped-def]
    base = DatosMarca(
        cliente_id=1,
        cliente="Banco",
        actual={"interacciones": (28_000.0, 28), "impresiones": (280_000.0, 28)},
        previa={"interacciones": (28_000.0, 28), "impresiones": (280_000.0, 28)},
        ultima_publicacion=AHORA - timedelta(days=2),
        alertas_operativas=0,
        usuarios_cliente=2,
        ultima_visita_cliente=AHORA - timedelta(days=3),
    )
    for k, v in cambios.items():
        setattr(base, k, v)
    return base


def test_marca_sana_queda_en_verde() -> None:
    ev = evaluar(_datos(), AHORA)
    assert ev.puntaje == 0 and ev.nivel == "verde" and ev.senales == []


def test_caida_de_interacciones_y_sin_publicar_es_rojo() -> None:
    ev = evaluar(
        _datos(
            actual={"interacciones": (14_000.0, 28), "impresiones": (280_000.0, 28)},
            ultima_publicacion=AHORA - timedelta(days=12),
        ),
        AHORA,
    )
    codigos = {s.codigo for s in ev.senales}
    assert codigos == {"interacciones_baja", "sin_publicar"}
    assert ev.puntaje == 6 and ev.nivel == "rojo"
    texto = next(s.texto for s in ev.senales if s.codigo == "interacciones_baja")
    assert "−50 %" in texto and "500/día vs 1.000/día" in texto


def test_promedio_diario_tolera_dias_faltantes_y_ignora_poca_historia() -> None:
    # 21 días con dato al mismo ritmo diario: no es caída.
    ev = evaluar(_datos(actual={"interacciones": (21_000.0, 21)}), AHORA)
    assert "interacciones_baja" not in {s.codigo for s in ev.senales}
    # Menos de 20 días con dato: no se evalúa (eso lo cubre "datos rotos").
    ev = evaluar(_datos(actual={"interacciones": (1_000.0, 10)}), AHORA)
    assert "interacciones_baja" not in {s.codigo for s in ev.senales}
    # Volumen previo mínimo: 280 interacciones en un mes no alarman aunque caigan.
    ev = evaluar(
        _datos(previa={"interacciones": (280.0, 28)}, actual={"interacciones": (10.0, 28)}),
        AHORA,
    )
    assert "interacciones_baja" not in {s.codigo for s in ev.senales}


def test_visibilidad_usa_alcance_si_no_hay_impresiones() -> None:
    ev = evaluar(
        _datos(previa={"alcance": (56_000.0, 28)}, actual={"alcance": (28_000.0, 28)}), AHORA
    )
    s = next(s for s in ev.senales if s.codigo == "visibilidad_baja")
    assert s.texto.startswith("Alcance −50 %") and ev.puntaje == 2 and ev.nivel == "amarillo"


def test_pauta_que_rinde_menos() -> None:
    previa = {"inversion": (280.0, 28), "clics_pauta": (2_800.0, 28)}  # 10 clics/USD
    actual = {"inversion": (280.0, 28), "clics_pauta": (1_400.0, 28)}  # 5 clics/USD
    ev = evaluar(_datos(previa=previa, actual=actual), AHORA)
    s = next(s for s in ev.senales if s.codigo == "pauta_rinde_menos")
    assert "5.0 clics por dólar vs 10.0" in s.texto
    # Sin inversión en la ventana actual no se evalúa.
    sin = {"inversion": (0.0, 28), "clics_pauta": (0.0, 28)}
    ev = evaluar(_datos(previa=previa, actual=sin), AHORA)
    assert "pauta_rinde_menos" not in {s.codigo for s in ev.senales}


def test_uso_del_reporte_y_datos_rotos() -> None:
    sin_invitados = evaluar(_datos(usuarios_cliente=0, ultima_visita_cliente=None), AHORA)
    assert "sin invitados" in sin_invitados.senales[0].texto
    nunca = evaluar(_datos(ultima_visita_cliente=None), AHORA)
    assert "todavía" in nunca.senales[0].texto
    viejo = evaluar(_datos(ultima_visita_cliente=AHORA - timedelta(days=45)), AHORA)
    assert "45 días" in viejo.senales[0].texto
    rotos = evaluar(_datos(alertas_operativas=2), AHORA)
    assert rotos.senales[0].codigo == "datos_rotos" and rotos.puntaje == 2


def test_utilidades_de_semana() -> None:
    assert lunes_de(date(2026, 12, 17)) == date(2026, 12, 14)
    assert lunes_de(date(2026, 12, 14)) == date(2026, 12, 14)
    assert [nivel_de(x) for x in (0, 1, 2, 4, 5, 9)] == [
        "verde",
        "verde",
        "amarillo",
        "amarillo",
        "rojo",
        "rojo",
    ]
    assert tendencia(5, None) == "nuevo" and tendencia(5, 3) == "empeoró"
    assert tendencia(2, 3) == "mejoró" and tendencia(3, 3) == "igual"


def test_renderizar_riesgo_escapa_y_ordena() -> None:
    evs = [
        EvaluacionRiesgo(
            1,
            "Banco <b>",
            6,
            "rojo",
            [Senal("sin_publicar", 3, "12 días sin publicar en ninguna red")],
            "empeoró",
            3,
        ),
        EvaluacionRiesgo(2, "Geeks", 0, "verde", [], "igual", 0),
    ]
    h = renderizar_riesgo(evs, "2026-12-14")
    assert "Banco &lt;b&gt;" in h and "12 días sin publicar" in h and "(antes 3)" in h
    assert "1 en rojo y 0 en amarillo de 2 marcas" in h and "Sin señales." in h
    assert "no reenviar al cliente" in h


async def test_enviar_riesgo_sin_clave_no_envia(config: Configuracion) -> None:
    ev = [EvaluacionRiesgo(1, "Banco", 0, "verde")]
    assert await enviar_riesgo(config, ["a@b.c"], ev, "2026-12-14") is False
    assert await enviar_riesgo(config, ["a@b.c"], [], "2026-12-14") is False


@requiere_db
async def test_correr_riesgo_guarda_foto_y_compara(pool, cliente_a) -> None:  # type: ignore[no-untyped-def]
    """Cliente con interacciones a la mitad, sin publicar y sin visitas: rojo y queda la foto."""
    cuenta = await pool.fetchval(
        "INSERT INTO cuentas_conectadas (cliente_id, plataforma, id_externo, nombre_cuenta) "
        "VALUES ($1, 'meta_ig', $2, 'IG prueba') RETURNING id",
        cliente_a.id,
        f"ig-{cliente_a.slug}",
    )
    hoy = date(2026, 12, 14)
    filas = []
    for i in range(56):
        f = hoy - timedelta(days=56 - i)
        filas.append((cuenta, f, 500.0 if i < 28 else 250.0, hoy))
    await pool.executemany(
        "INSERT INTO fct_metrica_diaria "
        "(cuenta_id, fecha, metrica_codigo, valor, fecha_snapshot, estado) "
        "VALUES ($1, $2, 'interacciones', $3, $4, 'consolidado')",
        filas,
    )
    await pool.execute(
        "INSERT INTO dim_publicacion (cuenta_id, id_externo, tipo, publicado_en) "
        "VALUES ($1, 'p1', 'imagen', $2)",
        cuenta,
        datetime(2026, 11, 20, tzinfo=UTC),
    )
    repo = RepositorioRiesgo(pool)
    semana_pasada = date(2026, 12, 7)
    await repo.guardar(cliente_a.id, semana_pasada, 3, "amarillo", [])
    ranking = await correr_riesgo(repo, hoy)
    mio = next(e for e in ranking if e.cliente_id == cliente_a.id)
    codigos = {s.codigo for s in mio.senales}
    assert {"interacciones_baja", "sin_publicar", "reporte_sin_uso"} <= codigos
    assert mio.nivel == "rojo" and mio.tendencia == "empeoró" and mio.puntaje_anterior == 3
    foto = await pool.fetchrow(
        "SELECT puntaje, nivel, senales FROM riesgo_semanal WHERE cliente_id = $1 AND semana = $2",
        cliente_a.id,
        hoy,
    )
    assert foto["nivel"] == "rojo" and foto["puntaje"] == mio.puntaje
    # Re-correr la misma semana actualiza la foto en lugar de duplicarla.
    await correr_riesgo(repo, hoy)
    n = await pool.fetchval(
        "SELECT count(*) FROM riesgo_semanal WHERE cliente_id = $1", cliente_a.id
    )
    assert n == 2
    # Una visita reciente de alguien del cliente apaga la señal de uso; una del equipo no.
    inst = await pool.fetchval(
        "INSERT INTO reporte_instancias (cliente_id, plantilla_id) "
        "SELECT $1, id FROM reporte_plantillas LIMIT 1 RETURNING id",
        cliente_a.id,
    )
    if inst is not None:
        await pool.execute(
            "INSERT INTO reporte_visitas (instancia_id, usuario_email, visto_en) "
            "VALUES ($1, $2, $3)",
            inst,
            cliente_a.email,
            datetime(2026, 12, 12, tzinfo=UTC),
        )
        assert await repo.ultima_visita_cliente(cliente_a.id) is not None
        ranking = await correr_riesgo(repo, hoy)
        mio = next(e for e in ranking if e.cliente_id == cliente_a.id)
        assert "reporte_sin_uso" not in {s.codigo for s in mio.senales}
