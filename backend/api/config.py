"""Configuración por variables de entorno (PT-01). Nunca credenciales en el código."""

import json
from functools import lru_cache
from typing import Annotated, Any

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

MODELOS_LLM_POR_DEFECTO: dict[str, dict[str, Any]] = {
    # spec/07 §5, con Anthropic para todo (decisión del 2026-12-23).
    # Se sobreescribe con LLM_MODELOS (JSON) en el ambiente.
    "clasificacion": {"proveedor": "anthropic", "modelo": "claude-haiku-5-5"},
    "narrativa": {"proveedor": "anthropic", "modelo": "claude-sonnet-5-6"},
    "agente": {"proveedor": "anthropic", "modelo": "claude-sonnet-5-6"},
    "narrativa_regulado": {"proveedor": "anthropic", "modelo": "claude-sonnet-5-6"},
    "agente_regulado": {"proveedor": "anthropic", "modelo": "claude-sonnet-5-6"},
}


# Valores de AMBIENTE que cuentan como producción (S-6).
AMBIENTES_PRODUCCION = frozenset({"produccion", "producción", "production"})

# N-2: permisos de LinkedIn que DatIO puede pedir (todos de lectura de páginas de empresa;
# rw_organization_admin se justifica en api/admin/conectar.py SCOPES_LINKEDIN).
LINKEDIN_SCOPES_PERMITIDOS = frozenset(
    {"r_organization_social", "r_organization_admin", "rw_organization_admin"}
)


class Configuracion(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    ambiente: str = "desarrollo"
    zona_horaria: str = "America/Guayaquil"
    ventana_resync_dias: int = 28

    # CORS del frontend. ORIGENES_PERMITIDOS acepta lista JSON o URLs separadas por coma.
    origenes_permitidos: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:5174"]
    )

    @field_validator("origenes_permitidos", mode="before")
    @classmethod
    def _parsear_origenes(cls, valor: Any) -> list[str]:
        if isinstance(valor, list):
            return [str(v).strip().rstrip("/") for v in valor if str(v).strip()]
        texto = str(valor).strip()
        if texto.startswith("["):
            try:
                return [str(v).strip().rstrip("/") for v in json.loads(texto)]
            except json.JSONDecodeError:
                texto = texto.strip("[]")
        return [
            v.strip().strip("\"'").rstrip("/")
            for v in texto.replace(";", ",").split(",")
            if v.strip().strip("\"'")
        ]

    # Supabase Auth (errata E-05)
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    # Admin API de Supabase Auth (#12): crear usuarios invitados. Solo en el servidor.
    supabase_service_role_key: str = ""

    # pgcrypto para cuentas_conectadas.credencial_cifrada
    clave_cifrado: str = ""

    # Railway Cron → POST /etl/correr
    cron_secret: str = ""

    # Export PDF (PT-11): URL pública del frontend y secreto para los tokens de render
    frontend_url: str = "http://localhost:5174"
    pdf_secret: str = ""

    # Botones "Conectar con ..." del admin (OAuth por red)
    api_url: str = "http://localhost:8000"  # a dónde vuelve el proveedor con el código
    meta_login_config_id: str = ""  # Facebook Login for Business, configuración
    meta_business_id: str = ""  # Business Manager (portfolio) de la agencia
    # Se aceptan ambos nombres: GOOGLE_OAUTH_CLIENT_ID (documentado) o GOOGLE_CLIENT_ID.
    google_oauth_client_id: str = Field(
        default="", validation_alias=AliasChoices("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_CLIENT_ID")
    )
    google_oauth_client_secret: str = Field(
        default="",
        validation_alias=AliasChoices("GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_CLIENT_SECRET"),
    )
    # TikTok for Developers (Login Kit + Display API). Sandbox o producción según la app.
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    # Versión mensual de la API REST de LinkedIn (caducan al año). Ej: 202609
    linkedin_api_version: str = "202609"
    # Permisos OAuth de LinkedIn (separados por espacio o coma). Vacío = los de conectar.py.
    linkedin_scopes: Annotated[list[str], NoDecode] = Field(default_factory=list)

    @field_validator("linkedin_scopes", mode="before")
    @classmethod
    def _parsear_scopes(cls, valor: Any) -> list[str]:
        if not valor:
            return []
        scopes = (
            [s for s in valor.replace(",", " ").split() if s]
            if isinstance(valor, str)
            else [str(s) for s in valor]
        )
        # N-2: solo permisos conocidos y justificados; cualquier otro detiene el arranque.
        fuera = sorted(set(scopes) - LINKEDIN_SCOPES_PERMITIDOS)
        if fuera:
            raise ValueError(
                f"LINKEDIN_SCOPES contiene permisos no permitidos: {', '.join(fuera)}. "
                f"Permitidos: {', '.join(sorted(LINKEDIN_SCOPES_PERMITIDOS))}"
            )
        return scopes

    @property
    def es_produccion(self) -> bool:
        return self.ambiente.strip().lower() in AMBIENTES_PRODUCCION

    @model_validator(mode="after")
    def _https_en_produccion(self) -> "Configuracion":
        """S-6/#19: en producción la API no arranca si sus URLs públicas no son https (el
        redirect_uri de OAuth y CORS dependen de ellas)."""
        if not self.es_produccion:
            return self
        malas = [
            f"{nombre}={valor}"
            for nombre, valor in (
                ("API_URL", self.api_url),
                ("FRONTEND_URL", self.frontend_url),
                *(("ORIGENES_PERMITIDOS", o) for o in self.origenes_permitidos),
            )
            if not valor.startswith("https://")
        ]
        if malas:
            raise ValueError(f"En producción estas URLs deben empezar con https://: {malas}")
        return self

    # Alertas por correo (PT-14) vía Resend. Sin clave, las alertas solo se ven en el admin.
    resend_api_key: str = ""
    correo_remitente: str = "DatIO <alertas@datio.app>"
    alertas_destinatarios_extra: list[str] = Field(default_factory=list)

    # Cache de /consulta (PT-12). 0 = desactivada.
    cache_ttl_seg: int = 900

    # Sentry (errores). Vacío = apagado. Ver api/observabilidad.py
    sentry_dsn: str = ""

    # Seguridad: peticiones por IP y minuto antes de responder 429
    limite_peticiones_min: int = 600

    # Google Play Console: bucket de informes por defecto (pubsite_prod_rev_...)
    google_play_bucket: str = ""

    # Puente CRM (PT-16): PrometIO con usuario de servicio de la agencia. HubSpot va por cliente.
    prometio_url: str = ""
    prometio_frontend_url: str = ""
    prometio_supabase_url: str = ""
    prometio_supabase_anon_key: str = ""
    prometio_email: str = ""
    prometio_password: str = ""

    # Radar competitivo (PT-15)
    apify_token: str = ""
    radar_dias_minimos: int = 7

    # Service Account de Google (GA4 + Search Console). JSON completo.
    google_service_account_json: str = ""

    # Meta (PT-05 / PT-06). El token del System User se cifra en cuentas_conectadas;
    # esta variable es solo el respaldo si la cuenta no tiene credencial propia.
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_system_user_token: str = ""
    meta_api_version: str = "v21.0"

    # Router LLM
    llm_modelos: dict[str, dict[str, Any]] = Field(
        default_factory=lambda: dict(MODELOS_LLM_POR_DEFECTO)
    )


@lru_cache
def obtener_config() -> Configuracion:
    return Configuracion()  # type: ignore[call-arg]
