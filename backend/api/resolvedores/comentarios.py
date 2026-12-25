"""comentarios: sentimiento, temas y ejemplos del período. Quién puede pedirlo lo decide
/consulta. Sin caché: la caché no distingue usuarios y este bloque sí."""

from api.comentarios.repositorio import RepositorioComentarios
from api.config import obtener_config
from api.resolvedores import Contexto, Resultado, registrar


@registrar("comentarios")
async def resolver(ctx: Contexto) -> Resultado:
    informe = await RepositorioComentarios(ctx.repo.pool).informe(
        ctx.cliente_id,
        ctx.config.get("plataforma"),
        ctx.desde,
        ctx.hasta,
        (ctx.app or obtener_config()).zona_horaria,
    )
    return Resultado(informe, meta={"sin_datos": informe["total"] == 0}, cacheable=False)
