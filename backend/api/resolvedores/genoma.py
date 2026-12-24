"""genoma: informe mensual de contenido. Quién puede pedirlo lo decide /consulta antes de llegar
aquí. No se guarda en caché: la caché no distingue usuarios y este bloque sí."""

from api.genoma.repositorio import RepositorioGenoma
from api.resolvedores import Contexto, Resultado, registrar


@registrar("genoma")
async def resolver(ctx: Contexto) -> Resultado:
    informe = await RepositorioGenoma(ctx.repo.pool).informe(
        ctx.cliente_id, ctx.hasta.replace(day=1), solo_revisado=not ctx.es_equipo
    )
    return Resultado(informe, meta={"sin_datos": informe is None}, cacheable=False)
