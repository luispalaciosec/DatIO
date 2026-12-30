"""El cron: cada paso va aislado, y Railway lo ve en rojo si falla un paso o toda la captura."""

from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from api.alertas.servicio import ResumenAlertas
from api.config import Configuracion
from api.etl import cli
from api.etl.conector_base import ResultadoCorrida
from api.etl.radar import ResumenRadar
from api.etl.runner import ResumenCorrida
from api.puente.disparadores import ResumenPuente

DOMINGO = date(2026, 12, 27)
LUNES = date(2026, 12, 28)
OK = ResultadoCorrida(1, "ga4", 1, DOMINGO, DOMINGO, 5, "ok")
PASOS = {
    "correr_radar": "radar",
    "correr_alertas": "alertas",
    "correr_metas": "avisos de metas",
    "correr_comentarios": "comentarios",
    "enviar_resumen": "correo de alertas",
    "correr_riesgo": "ranking de riesgo",
    "correr_puente": "puente CRM",
    "evaluar_proyecciones": "proyecciones",
    "correr_genoma": "genoma",
    "enviar_mensuales": "reportes mensuales",
    "mantenimiento": "mantenimiento",
    "sincronizar_apify": "gastos de Apify",
}


class _Pool:
    async def close(self) -> None: ...

    async def fetch(self, *_: Any) -> list[Any]:
        return []


@pytest.fixture
def cron(monkeypatch: pytest.MonkeyPatch, config: Configuracion) -> Any:
    """El cron entero con cada paso sustituido; registra los que corrieron y los avisos."""

    class Cron:
        corridos: list[str] = []
        avisos: list[tuple[str, str, BaseException]] = []
        resumen = ResumenCorrida([OK], {}, [])
        hoy = DOMINGO

        def rompe(self, *nombres: str) -> None:
            for n in nombres:
                monkeypatch.setattr(cli, n, paso(n, error=ValueError(f"dato raro en {n}")))

    c = Cron()
    c.corridos, c.avisos = [], []

    def paso(nombre: str, valor: Any = None, error: Exception | None = None) -> Callable[..., Any]:
        async def f(*_: Any, **__: Any) -> Any:
            c.corridos.append(nombre)
            if error is not None:
                raise error
            return valor

        return f

    async def captura(*_: Any, **__: Any) -> ResumenCorrida:
        return c.resumen

    async def crear_pool(*_: Any) -> _Pool:
        return _Pool()

    async def avisar(self: Any, componente: str, donde: str, error: BaseException) -> bool:
        c.avisos.append((componente, donde, error))
        return True

    valores: dict[str, Any] = {
        "correr_radar": ResumenRadar(),
        "correr_alertas": ResumenAlertas(),
        "correr_metas": [],
        "correr_riesgo": [],
        "correr_puente": ResumenPuente(),
        "evaluar_proyecciones": 0,
        "correr_genoma": [],
        "enviar_mensuales": [],
    }
    for nombre in PASOS:
        monkeypatch.setattr(cli, nombre, paso(nombre, valores.get(nombre)))
    monkeypatch.setattr(cli, "correr_avisos", paso("correr_avisos", []))
    monkeypatch.setattr(cli, "enviar_riesgo", paso("enviar_riesgo"))
    monkeypatch.setattr(cli, "correr_todos", captura)
    monkeypatch.setattr(cli, "crear_pool", crear_pool)
    monkeypatch.setattr(cli, "hoy_en", lambda _: c.hoy)
    monkeypatch.setattr(cli.AvisadorFallos, "avisar", avisar)
    return c


def test_sin_fallos_sale_0_y_no_avisa(cron: Any) -> None:
    assert cli.main([]) == 0
    assert cron.avisos == []
    assert set(cron.corridos) == (set(PASOS) | {"correr_avisos"}) - {"correr_riesgo"}


@pytest.mark.parametrize("roto", list(PASOS))
def test_un_paso_roto_no_frena_a_los_demas(cron: Any, roto: str) -> None:
    cron.hoy = LUNES if roto == "correr_riesgo" else DOMINGO
    cron.rompe(roto)
    assert cli.main([]) == 1
    esperados = set(PASOS) - ({"mantenimiento"} if cron.hoy == LUNES else {"correr_riesgo"})
    assert esperados <= set(cron.corridos)
    ((componente, donde, error),) = cron.avisos
    assert PASOS[roto] in componente and donde == "cron"
    assert str(error) == f"dato raro en {roto}"


def test_varios_pasos_rotos_mandan_un_solo_aviso(cron: Any) -> None:
    cron.rompe("correr_radar", "correr_genoma")
    assert cli.main([]) == 1
    ((componente, _, error),) = cron.avisos
    assert componente == "el cron en 2 pasos: radar, genoma"
    assert "radar: ValueError" in str(error) and "genoma: ValueError" in str(error)


def test_una_cuenta_sin_permiso_no_marca_caida(cron: Any) -> None:
    cron.resumen = ResumenCorrida([OK], {7: "linkedin: permiso vencido"}, [])
    assert cli.main([]) == 0  # ya sale en Alertas
    assert cron.avisos == []


def test_si_fallan_todas_las_cuentas_si_marca_caida(cron: Any) -> None:
    cron.resumen = ResumenCorrida([], {7: "API caída", 8: "API caída"}, [])
    assert cli.main([]) == 1


def test_un_cliente_roto_en_el_puente_se_avisa(cron: Any, monkeypatch: Any) -> None:
    async def puente(*_: Any) -> ResumenPuente:
        return ResumenPuente(fallos=["Rival: KeyError"])

    monkeypatch.setattr(cli, "correr_puente", puente)
    assert cli.main([]) == 1
    assert "Rival: KeyError" in str(cron.avisos[0][2])


def test_live_solo_captura(cron: Any) -> None:
    assert cli.main(["--live"]) == 0
    assert cron.corridos == []


async def test_una_cuenta_que_no_se_puede_preparar_no_frena_a_las_demas(
    config: Configuracion, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.etl import runner
    from api.etl.repositorio import Cuenta

    class Repo:
        async def cuentas_activas(self, _: str | None) -> list[Cuenta]:
            return [Cuenta(n, 1, "ga4", f"ext-{n}", "x") for n in (1, 2)]

        async def mapeo_plataforma(self, _: str) -> dict[str, Any]:
            return {}

    class Conector:
        codigo = "ga4"

        def __init__(self, cuenta: Cuenta, *_: Any) -> None:
            if cuenta.id == 1:
                raise ValueError("credencial ilegible")

        async def correr(self, *_: Any) -> ResultadoCorrida:
            return OK

    monkeypatch.setattr(runner, "REGISTRO", {"ga4": Conector})
    monkeypatch.setattr(runner, "REGISTRO_PUBLICACIONES", {})
    r = await runner.correr_todos(Repo(), config)  # type: ignore[arg-type]
    assert list(r.errores) == [1] and r.resultados == [OK]
