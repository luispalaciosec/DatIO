"""Estado de una meta mensual a partir del pacing. Sin SQL ni IA."""

from api.prediccion.pacing import Pacing

UMBRAL_RIESGO = 0.9  # cierre proyectado por debajo del 90 % de la meta
DIAS_MINIMOS = 9  # el día 10 del mes hay 9 días con dato


def estado_meta(p: Pacing, valor: float, cerrado: bool) -> str:
    if p.dias_transcurridos == 0:
        return "sin_proyeccion"
    if p.acumulado >= valor:
        return "cumplida"
    if cerrado:
        # Con días sin dato al final del mes no se puede afirmar que no se cumplió.
        return "sin_proyeccion" if p.dias_restantes else "no_cumplida"
    if p.proyeccion_p50 is None:
        return "sin_proyeccion"
    if p.proyeccion_p50 >= UMBRAL_RIESGO * valor:
        return "en_camino"
    return "en_riesgo" if p.dias_transcurridos >= DIAS_MINIMOS else "pronto"
