"""metas: metas mensuales de la red de la página, en el mes de ctx.hasta."""

from api.metas import servicio
from api.prediccion.pacing import limites_mes
from api.resolvedores import Contexto, Resultado, registrar


@registrar("metas")
async def resolver(ctx: Contexto) -> Resultado:
    hoy = servicio.hoy_en(str(ctx.config.get("zona_horaria", "America/Guayaquil")))
    metas = await servicio.avance_metas(
        ctx.repo.pool, ctx.cliente_id, ctx.hasta, hoy, ctx.config.get("plataforma")
    )
    inicio, fin = limites_mes(ctx.hasta)
    return Resultado({"mes": inicio.isoformat(), "cerrado": fin < hoy, "metas": metas})
