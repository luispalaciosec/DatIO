"""Genoma (PT-17): reglas de cálculo y de redacción. Sin base de datos ni IA."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from api.genoma.atributos import EtiquetasInvalidasError, atributos_de_datos, leer_etiquetas
from api.genoma.calculo import Post, calcular, estado_hallazgo, seleccionar
from api.genoma.miniaturas import miniatura_vencida
from api.genoma.redaccion import ideas_por_reglas, leer_redaccion, texto_por_reglas

HOY = date(2026, 12, 23)
BUENAS = {
    "tema": "educativo",
    "tono": "informativo",
    "tiene_rostro": True,
    "tiene_texto_img": False,
    "tipo_cta": "suave",
}


def _posts(con: list[float], sin: list[float], **cambios) -> list[Post]:  # type: ignore[no-untyped-def]
    salida = []
    for i, (valor, rostro) in enumerate([(v, True) for v in con] + [(v, False) for v in sin]):
        base = {
            "id": i + 1,
            "plataforma": "meta_ig",
            "formato": "reel",
            "publicado_en": datetime(2026, 11, 1, 15, tzinfo=UTC) + timedelta(days=i % 20),
            "interacciones": valor,
            "atributos": {"tiene_rostro": rostro},
        }
        salida.append(Post(**{**base, **cambios}))
    return salida


def _rostro(posts: list[Post], usables: set[str] | None = None):  # type: ignore[no-untyped-def]
    encontrados = calcular(posts, HOY, usables if usables is not None else {"tiene_rostro"})
    return [h for h in encontrados if h.atributo == "tiene_rostro"]


def test_encuentra_una_diferencia_clara() -> None:
    [h] = _rostro(_posts([40.0 + i for i in range(10)], [20.0 + i for i in range(10)]))
    assert (h.valor, h.direccion, h.n_con, h.n_sin) == ("si", "funciona", 10, 10)
    assert 1.7 < h.veces < 1.9
    assert h.ic_inf > 1
    assert set(h.publicaciones) == set(range(1, 11))


def test_una_diferencia_en_contra_es_no_funciona() -> None:
    [h] = _rostro(_posts([20.0 + i for i in range(10)], [40.0 + i for i in range(10)]))
    assert h.direccion == "no_funciona"
    assert h.veces < 0.75


@pytest.mark.parametrize("n_con,n_sin", [(7, 20), (20, 7)])
def test_menos_de_ocho_publicaciones_no_es_hallazgo(n_con: int, n_sin: int) -> None:
    assert _rostro(_posts([60.0] * n_con, [20.0] * n_sin)) == []


def test_diferencia_de_25_por_ciento_o_menos_no_es_hallazgo() -> None:
    assert _rostro(_posts([25.0] * 12, [20.0] * 12)) == []


def test_diferencia_grande_pero_inestable_no_es_hallazgo() -> None:
    con = [5.0, 5.0, 6.0, 7.0, 90.0, 95.0, 99.0, 100.0]
    assert _rostro(_posts(con, [40.0 + i for i in range(10)])) == []


def test_red_con_mediana_menor_a_diez_no_se_analiza() -> None:
    assert _rostro(_posts([12.0] * 10, [4.0] * 12)) == []


def test_ignora_publicaciones_de_menos_de_siete_dias() -> None:
    reciente = datetime(2026, 12, 20, 15, tzinfo=UTC)
    assert _rostro(_posts([60.0] * 10, [20.0] * 10, publicado_en=reciente)) == []


def test_compara_dentro_del_mismo_formato() -> None:
    """Rostro solo aparece en reels, que siempre rinden más: el mérito es del formato."""
    reels = _posts([60.0 + i for i in range(10)], [60.0 + i for i in range(2)])
    imagenes = [
        Post(100 + i, "meta_ig", "imagen", p.publicado_en, 20.0 + i, {"tiene_rostro": False})
        for i, p in enumerate(reels[:10])
    ]
    assert _rostro(reels + imagenes) == []


def test_atributo_no_confiable_no_se_usa() -> None:
    posts = _posts([60.0] * 10, [20.0] * 10)
    assert _rostro(posts, set()) == []


def test_seleccion_maximo_tres_y_dos_sin_repetir_atributo() -> None:
    [h] = _rostro(_posts([60.0] * 10, [20.0] * 10))
    varios = [
        h.con(atributo=a, valor=str(i), veces=2.0 + i, direccion=d)
        for d in ("funciona", "no_funciona")
        for i, a in enumerate(("tema", "tema", "tono", "dia", "franja"))
    ]
    elegidos = seleccionar(varios)
    assert [e.direccion for e in elegidos].count("funciona") == 3
    assert [e.direccion for e in elegidos].count("no_funciona") == 2
    funciona = [e.atributo for e in elegidos if e.direccion == "funciona"]
    assert len(set(funciona)) == 3


def test_patron_exige_repetirse_y_febrero_de_2027() -> None:
    assert estado_hallazgo(date(2027, 1, 1), repetido=True) == "indicio"
    assert estado_hallazgo(date(2027, 2, 1), repetido=False) == "indicio"
    assert estado_hallazgo(date(2027, 2, 1), repetido=True) == "patron"


def test_atributos_que_salen_de_los_datos_usan_hora_de_ecuador() -> None:
    # 02:00 UTC del martes son las 21:00 del lunes en Ecuador
    a = atributos_de_datos(datetime(2026, 12, 22, 2, tzinfo=UTC), "x" * 130, "America/Guayaquil")
    assert a == {"dia": "lunes", "franja": "noche", "largo": "medio"}


def test_lee_etiquetas_validas_aunque_vengan_en_un_bloque_de_codigo() -> None:
    assert leer_etiquetas(f"```json\n{json.dumps(BUENAS)}\n```").tema == "educativo"


@pytest.mark.parametrize(
    "texto", ["", "no puedo", json.dumps({**BUENAS, "tema": "chisme"}), json.dumps({"tema": "x"})]
)
def test_etiquetas_fuera_de_catalogo_se_rechazan(texto: str) -> None:
    with pytest.raises(EtiquetasInvalidasError):
        leer_etiquetas(texto)


def test_miniatura_vencida_segun_la_caducidad_del_enlace() -> None:
    ahora = datetime(2026, 12, 23, tzinfo=UTC)
    assert miniatura_vencida("https://a.cdninstagram.com/x.jpg?oh=1&oe=6AC41179", ahora)
    assert not miniatura_vencida("https://a.cdninstagram.com/x.jpg?oh=1&oe=6B31883B", ahora)
    assert miniatura_vencida("https://p.tiktokcdn.com/x?x-expires=1700000000", ahora)
    assert miniatura_vencida(None, ahora)
    assert not miniatura_vencida("https://sin-caducidad.test/x.jpg", ahora)


def _dos_hallazgos():  # type: ignore[no-untyped-def]
    [a] = _rostro(_posts([40.0 + i for i in range(10)], [20.0 + i for i in range(10)]))
    [b] = _rostro(_posts([20.0 + i for i in range(10)], [40.0 + i for i in range(10)]))
    return [a, b.con(atributo="tema", valor="promocional")]


def test_texto_por_reglas_dice_coincide_y_nunca_causa() -> None:
    a, b = (texto_por_reglas(h) for h in _dos_hallazgos())
    assert "Instagram" in a and "coincide" in a and "veces" in a and "10 publicaciones" in a
    assert "menos de interacciones" in b and "promocional" in b
    assert "causa" not in a + b


def test_ideas_por_reglas_solo_salen_de_hallazgos() -> None:
    assert ideas_por_reglas([]) == []
    assert 1 <= len(ideas_por_reglas(_dos_hallazgos())) <= 3


def _respuesta(textos: list[str], ideas: list[str] | None = None) -> str:
    return json.dumps({"hallazgos": textos, "ideas": ideas or ["Una", "Dos ideas", "Otra idea"]})


def test_redaccion_de_la_ia_valida_se_acepta() -> None:
    bases = [texto_por_reglas(h) for h in _dos_hallazgos()]
    assert leer_redaccion(_respuesta(bases), bases) == (bases, ["Una", "Dos ideas", "Otra idea"])


@pytest.mark.parametrize(
    "cola", [" Sube 95 %.", " Eso causa más ventas.", " Es el doble.", " Gracias a eso crece."]
)
def test_redaccion_con_cifra_ajena_o_causalidad_se_descarta(cola: str) -> None:
    bases = [texto_por_reglas(h) for h in _dos_hallazgos()]
    assert leer_redaccion(_respuesta([bases[0] + cola, bases[1]]), bases) is None


def test_redaccion_con_cifra_en_las_ideas_o_incompleta_se_descarta() -> None:
    bases = [texto_por_reglas(h) for h in _dos_hallazgos()]
    assert leer_redaccion(_respuesta(bases, ["Publica 9 reels", "b", "c"]), bases) is None
    assert leer_redaccion(_respuesta(bases[:1]), bases) is None
    assert leer_redaccion("no es json", bases) is None
