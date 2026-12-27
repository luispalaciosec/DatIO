"""Aplicación FastAPI (PT-01). Expone /health, auth (PT-07) y ETL (PT-03)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.admin.router import router as router_admin
from api.admin.router_conectar import router as router_conectar
from api.admin.router_datos import router as router_datos
from api.admin.router_puente import router as router_puente
from api.admin.router_reporte import router as router_reporte
from api.asistente.router import router as router_asistente
from api.auth.router import router as router_auth
from api.avisos_fallo import AvisadorFallos
from api.comentarios.router import router as router_comentarios
from api.config import Configuracion, obtener_config
from api.consulta.cache import CacheConsulta
from api.consulta.router import router as router_consulta
from api.db import crear_pool
from api.etl.router import router as router_etl
from api.gastos.router import router as router_gastos
from api.genoma.router import router as router_genoma
from api.llaves.router import router as router_llaves
from api.mcp.servidor import crear_mcp
from api.metas.router import router as router_metas
from api.notas.router import router as router_notas
from api.observabilidad import iniciar_sentry
from api.pdf.router import router as router_pdf
from api.propuestas.router import router as router_propuestas
from api.seguridad import CabecerasSeguridad, LimitePeticiones


def crear_app(config: Configuracion | None = None) -> FastAPI:
    cfg = config or obtener_config()
    iniciar_sentry(cfg, "api")
    avisador = AvisadorFallos(cfg)
    ruta_mcp, sesiones_mcp = crear_mcp(cfg)

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        app.state.config = cfg
        app.state.pool = await crear_pool(cfg.database_url)
        await avisador.cargar_destinatarios(app.state.pool)
        app.state.cache = CacheConsulta(ttl_seg=cfg.cache_ttl_seg)
        try:
            async with sesiones_mcp:
                yield
        finally:
            await app.state.pool.close()

    # Sin esquema tampoco existen /docs ni /redoc. En producción mostraría todas las rutas,
    # incluidas las de administración; sigue disponible en desarrollo.
    esquema = None if cfg.es_produccion else "/openapi.json"
    app = FastAPI(title="DatIO", version="0.1.0", lifespan=ciclo_de_vida, openapi_url=esquema)
    app.state.avisador = avisador
    app.include_router(router_auth)
    app.include_router(router_etl)
    app.include_router(router_consulta)
    app.include_router(router_pdf)
    app.include_router(router_admin)
    app.include_router(router_conectar)
    app.include_router(router_puente)
    app.include_router(router_datos)
    app.include_router(router_reporte)
    app.include_router(router_genoma)
    app.include_router(router_gastos)
    app.include_router(router_metas)
    app.include_router(router_comentarios)
    app.include_router(router_asistente)
    app.include_router(router_llaves)
    app.include_router(router_notas)
    app.include_router(router_propuestas)
    app.router.routes.append(ruta_mcp)
    # Orden: el último add_middleware es el más externo. CORS afuera para que las respuestas
    # 429 y las cabeceras también lleven Access-Control-*.
    app.add_middleware(CabecerasSeguridad)
    app.add_middleware(LimitePeticiones, maximo=cfg.limite_peticiones_min, segundos=60.0)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.origenes_permitidos,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Cron-Secret"],
    )

    @app.exception_handler(Exception)
    async def error_no_controlado(request: Request, error: Exception) -> JSONResponse:
        # Solo la plantilla de la ruta: los valores reales pueden traer datos o tokens.
        ruta = getattr(request.scope.get("route"), "path", "ruta desconocida")
        avisador.programar("la API", f"{request.method} {ruta}", error)
        return JSONResponse({"detail": "Error interno"}, status_code=500)

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        async with request.app.state.pool.acquire() as con:
            await con.fetchval("SELECT 1")
        return {"estado": "ok", "ambiente": cfg.ambiente, "base_de_datos": "ok"}

    return app


app = crear_app()
