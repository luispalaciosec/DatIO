"""Botones "Conectar con Meta / Google" del admin.

Flujo:
  1. GET /admin/conectar/{proveedor}/iniciar?cliente_id → URL del proveedor con `state` firmado.
  2. El proveedor vuelve a GET /admin/conectar/{proveedor}/retorno?code&state (sin cabecera de
     autorización: es el navegador quien llega). Se valida el state, se cambia el código por
     token, se listan los activos visibles y se guarda todo cifrado en conexiones_oauth.
  3. El navegador vuelve al admin con ?conexion=ID; el equipo elige activos y
     POST /admin/conexiones/{id}/activar crea las cuentas_conectadas con el token cifrado.

Los tokens jamás salen al navegador. El `state` va firmado con PDF_SECRET (HS256, 10 min)
y ata la conexión al cliente y al usuario que la inició.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from api.config import Configuracion

DURACION_ESTADO = timedelta(minutes=10)
PROVEEDORES = ("meta", "google", "linkedin", "tiktok")

# LinkedIn, Community Management API (S-3). DatIO solo LEE:
# - r_organization_social: publicaciones de la página y sus estadísticas.
# - rw_organization_admin: listar las páginas que administra quien conecta
#   (GET /rest/organizationAcls) y leer seguidores/visitas de la página. Es imprescindible
#   porque LinkedIn rechazó para esta app la variante de solo lectura (r_organization_admin)
#   y estos endpoints exigen uno de los dos. El permiso técnicamente permite administrar, pero
#   el código solo hace GET con él (lo fija tests/test_conectar.py). Si LinkedIn aprueba
#   r_organization_admin, reemplazarlo aquí y en LINKEDIN_SCOPES_PERMITIDOS sigue valiendo.
# LINKEDIN_SCOPES en el entorno los sobreescribe, solo dentro de la lista blanca (N-2,
# ver api/config.py LINKEDIN_SCOPES_PERMITIDOS).
SCOPES_LINKEDIN = ("r_organization_social", "rw_organization_admin")

# TikTok for Developers (Login Kit + Display API). Solo lectura: perfil, estadísticas de la
# cuenta y lista de videos públicos con sus métricas. Nada de publicar (Content Posting).
SCOPES_TIKTOK = ("user.info.basic", "user.info.profile", "user.info.stats", "video.list")
TIKTOK_AUTH = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_USUARIO = "https://open.tiktokapis.com/v2/user/info/"
TIKTOK_REVOCAR = "https://open.tiktokapis.com/v2/oauth/revoke/"

SCOPES_GOOGLE = (
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/business.manage",
)


class ConexionError(Exception):
    pass


@dataclass(frozen=True)
class Activo:
    """Algo que se puede convertir en una cuenta_conectada."""

    plataforma: str
    id_externo: str
    nombre: str
    extra: dict[str, Any]

    def como_dict(self) -> dict[str, Any]:
        return {
            "plataforma": self.plataforma,
            "id_externo": self.id_externo,
            "nombre": self.nombre,
            "extra": self.extra,
        }


# ---- state ------------------------------------------------------------------


def emitir_estado(config: Configuracion, proveedor: str, cliente_id: int, email: str) -> str:
    if not config.pdf_secret:
        raise ConexionError("PDF_SECRET no configurado (firma del state)")
    ahora = datetime.now(UTC)
    return jwt.encode(
        {
            "tipo": "oauth",
            "proveedor": proveedor,
            "cliente_id": cliente_id,
            "email": email,
            "iat": ahora,
            "exp": ahora + DURACION_ESTADO,
        },
        config.pdf_secret,
        algorithm="HS256",
    )


def verificar_estado(config: Configuracion, estado: str, proveedor: str) -> tuple[int, str]:
    try:
        claims: dict[str, Any] = jwt.decode(estado, config.pdf_secret, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise ConexionError(f"state inválido o vencido: {e}") from e
    if claims.get("tipo") != "oauth" or claims.get("proveedor") != proveedor:
        raise ConexionError("state no corresponde a este proveedor")
    return int(claims["cliente_id"]), str(claims["email"])


def url_retorno(config: Configuracion, proveedor: str) -> str:
    return f"{config.api_url.rstrip('/')}/admin/conectar/{proveedor}/retorno"


# ---- URLs de inicio ------------------------------------------------------------


def url_inicio(config: Configuracion, proveedor: str, estado: str) -> str:
    if proveedor == "meta":
        if not config.meta_app_id or not config.meta_login_config_id:
            raise ConexionError("META_APP_ID o META_LOGIN_CONFIG_ID no configurados")
        return (
            "https://www.facebook.com/"
            + config.meta_api_version
            + "/dialog/oauth?"
            + urlencode(
                {
                    "client_id": config.meta_app_id,
                    "config_id": config.meta_login_config_id,
                    "redirect_uri": url_retorno(config, "meta"),
                    "state": estado,
                    "response_type": "code",
                    "override_default_response_type": "true",
                }
            )
        )
    if proveedor == "google":
        if not config.google_oauth_client_id:
            raise ConexionError("GOOGLE_OAUTH_CLIENT_ID no configurado")
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": config.google_oauth_client_id,
                "redirect_uri": url_retorno(config, "google"),
                "response_type": "code",
                "scope": " ".join(SCOPES_GOOGLE),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": estado,
            }
        )
    if proveedor == "linkedin":
        if not config.linkedin_client_id:
            raise ConexionError("LINKEDIN_CLIENT_ID no configurado")
        return "https://www.linkedin.com/oauth/v2/authorization?" + urlencode(
            {
                "response_type": "code",
                "client_id": config.linkedin_client_id,
                "redirect_uri": url_retorno(config, "linkedin"),
                "state": estado,
                "scope": " ".join(config.linkedin_scopes or SCOPES_LINKEDIN),
            }
        )
    if proveedor == "tiktok":
        if not config.tiktok_client_key:
            raise ConexionError("TIKTOK_CLIENT_KEY no configurado")
        return (
            TIKTOK_AUTH
            + "?"
            + urlencode(
                {
                    "client_key": config.tiktok_client_key,
                    "response_type": "code",
                    "scope": ",".join(SCOPES_TIKTOK),  # TikTok separa los scopes con coma
                    "redirect_uri": url_retorno(config, "tiktok"),
                    "state": estado,
                }
            )
        )
    raise ConexionError(f"Proveedor desconocido: {proveedor}")


# ---- intercambio de código y listado de activos ---------------------------------


async def intercambiar_codigo(config: Configuracion, proveedor: str, codigo: str) -> dict[str, Any]:
    """Devuelve el token tal como lo entrega el proveedor (dict con access_token, etc.)."""
    async with httpx.AsyncClient(timeout=30) as http:
        if proveedor == "meta":
            r = await http.get(
                f"https://graph.facebook.com/{config.meta_api_version}/oauth/access_token",
                params={
                    "client_id": config.meta_app_id,
                    "client_secret": config.meta_app_secret,
                    "redirect_uri": url_retorno(config, "meta"),
                    "code": codigo,
                },
            )
        elif proveedor == "tiktok":
            r = await http.post(
                TIKTOK_TOKEN,
                data={
                    "client_key": config.tiktok_client_key,
                    "client_secret": config.tiktok_client_secret,
                    "code": codigo,
                    "grant_type": "authorization_code",
                    "redirect_uri": url_retorno(config, "tiktok"),
                },
            )
        elif proveedor == "linkedin":
            r = await http.post(
                "https://www.linkedin.com/oauth/v2/accessToken",
                data={
                    "grant_type": "authorization_code",
                    "code": codigo,
                    "client_id": config.linkedin_client_id,
                    "client_secret": config.linkedin_client_secret,
                    "redirect_uri": url_retorno(config, "linkedin"),
                },
            )
        else:
            r = await http.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": config.google_oauth_client_id,
                    "client_secret": config.google_oauth_client_secret,
                    "redirect_uri": url_retorno(config, "google"),
                    "grant_type": "authorization_code",
                    "code": codigo,
                },
            )
    datos: dict[str, Any] = r.json()
    if r.status_code >= 400 or "access_token" not in datos:
        raise ConexionError(f"{proveedor} rechazó el código: {json.dumps(datos)[:300]}")
    return datos


async def listar_activos(
    config: Configuracion, proveedor: str, token: dict[str, Any]
) -> list[Activo]:
    acceso = str(token["access_token"])
    if proveedor == "meta":
        return await _activos_meta(config, acceso)
    if proveedor == "linkedin":
        return await _activos_linkedin(config, acceso)
    if proveedor == "tiktok":
        return await _activos_tiktok(acceso)
    return await _activos_google(acceso)


async def _activos_tiktok(acceso: str) -> list[Activo]:
    """Login Kit autoriza UNA cuenta: la de quien inició sesión. id_externo = open_id."""
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(
            TIKTOK_USUARIO,
            params={"fields": "open_id,display_name,username"},
            headers={"Authorization": f"Bearer {acceso}"},
        )
    try:
        usuario = (r.json().get("data") or {}).get("user") or {}
    except ValueError:
        usuario = {}
    if r.status_code >= 400 or not usuario.get("open_id"):
        return [_aviso("Cuenta de TikTok", r)]
    nombre = usuario.get("display_name") or usuario["open_id"]
    extra: dict[str, Any] = {}
    if usuario.get("username"):
        nombre = f"@{usuario['username']} · {nombre}"
        # El open_id cambia con cada client key (sandbox → producción); el @usuario no.
        # Con él la reconexión reutiliza la cuenta existente y conserva su histórico.
        extra["username"] = str(usuario["username"])
    return [Activo("tiktok", str(usuario["open_id"]), nombre, extra)]


async def _activos_linkedin(config: Configuracion, acceso: str) -> list[Activo]:
    """Páginas de empresa donde el usuario es administrador (organizationAcls)."""
    cab = {
        "Authorization": f"Bearer {acceso}",
        "LinkedIn-Version": config.linkedin_api_version,
        "X-Restli-Protocol-Version": "2.0.0",
    }
    activos: list[Activo] = []
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(
            "https://api.linkedin.com/rest/organizationAcls",
            params={"q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED"},
            headers=cab,
        )
        if r.status_code >= 400:
            raise ConexionError(f"LinkedIn no permitió listar páginas: {r.text[:200]}")
        urns = [e["organization"] for e in r.json().get("elements", []) if e.get("organization")]
        # Las versiones recientes de la API no aceptan `projection`: el nombre de cada página
        # se resuelve con una llamada por organización (son pocas).
        for urn in urns:
            nombre = urn
            org_id = urn.rsplit(":", 1)[-1]
            ro = await http.get(
                f"https://api.linkedin.com/rest/organizations/{org_id}", headers=cab
            )
            if ro.status_code < 400:
                nombre = ro.json().get("localizedName") or urn
            activos.append(Activo("linkedin", urn, nombre, {"id": org_id}))
    return activos


async def _activos_meta(config: Configuracion, acceso: str) -> list[Activo]:
    base = f"https://graph.facebook.com/{config.meta_api_version}"
    activos: list[Activo] = []
    async with httpx.AsyncClient(timeout=30) as http:
        paginas = (
            await http.get(
                f"{base}/me/accounts",
                params={
                    "access_token": acceso,
                    "limit": 100,
                    "fields": "id,name,instagram_business_account{id,username}",
                },
            )
        ).json()
        for p in paginas.get("data", []):
            activos.append(Activo("meta_fb", p["id"], p["name"], {}))
            ig = p.get("instagram_business_account")
            if ig:
                activos.append(
                    Activo(
                        "meta_ig", ig["id"], f"@{ig.get('username', ig['id'])}", {"pagina": p["id"]}
                    )
                )
        anuncios = (
            await http.get(
                f"{base}/me/adaccounts",
                params={"access_token": acceso, "limit": 100, "fields": "id,name"},
            )
        ).json()
        for a in anuncios.get("data", []):
            activos.append(Activo("meta_ads", a["id"], a.get("name", a["id"]), {}))
    return activos


async def activos_business_manager(
    config: Configuracion, acceso: str, business_id: str
) -> list[Activo]:
    """Páginas, cuentas de Instagram y cuentas publicitarias que administra un Business Manager,
    vistas con el token del System User de la agencia. Atajo cuando el diálogo OAuth no aplica."""
    base = f"https://graph.facebook.com/{config.meta_api_version}"
    activos: list[Activo] = []
    async with httpx.AsyncClient(timeout=30) as http:
        for edge in ("owned_pages", "client_pages"):
            r = await http.get(
                f"{base}/{business_id}/{edge}",
                params={
                    "access_token": acceso,
                    "limit": 200,
                    "fields": "id,name,instagram_business_account{id,username}",
                },
            )
            for p in r.json().get("data", []):
                activos.append(Activo("meta_fb", p["id"], p["name"], {"origen": edge}))
                ig = p.get("instagram_business_account")
                if ig:
                    activos.append(
                        Activo(
                            "meta_ig",
                            ig["id"],
                            f"@{ig.get('username', ig['id'])}",
                            {"pagina": p["id"]},
                        )
                    )
        for edge in ("owned_ad_accounts", "client_ad_accounts"):
            r = await http.get(
                f"{base}/{business_id}/{edge}",
                params={"access_token": acceso, "limit": 200, "fields": "id,name"},
            )
            for a in r.json().get("data", []):
                activos.append(
                    Activo("meta_ads", a["id"], a.get("name", a["id"]), {"origen": edge})
                )
    return activos


AVISO = "aviso"  # pseudo-plataforma: una API que no pudo listarse; nunca se activa


def _aviso(api: str, r: httpx.Response) -> Activo:
    """Convierte un error de listado en un aviso visible en el selector (antes se perdía)."""
    try:
        mensaje = str(r.json().get("error", {}).get("message", r.text[:200]))
    except ValueError:
        mensaje = r.text[:200]
    return Activo(AVISO, api, f"{api}: {mensaje}", {"codigo": r.status_code})


async def _activos_google(acceso: str) -> list[Activo]:
    cab = {"Authorization": f"Bearer {acceso}"}
    activos: list[Activo] = []
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(
            "https://analyticsadmin.googleapis.com/v1beta/accountSummaries", headers=cab
        )
        if r.status_code >= 400:
            activos.append(_aviso("Google Analytics", r))
        for cuenta in r.json().get("accountSummaries", []):
            for prop in cuenta.get("propertySummaries", []):
                activos.append(
                    Activo(
                        "ga4",
                        prop["property"].split("/")[-1],
                        f"{prop.get('displayName')} ({cuenta.get('displayName')})",
                        {},
                    )
                )
        r = await http.get("https://www.googleapis.com/webmasters/v3/sites", headers=cab)
        if r.status_code >= 400:
            activos.append(_aviso("Search Console", r))
        for sitio in r.json().get("siteEntry", []):
            if sitio.get("permissionLevel") != "siteUnverifiedUser":
                activos.append(Activo("gsc", sitio["siteUrl"], sitio["siteUrl"], {}))
        r = await http.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet", "mine": "true"},
            headers=cab,
        )
        if r.status_code >= 400:
            activos.append(_aviso("YouTube", r))
        for canal in r.json().get("items", []):
            activos.append(Activo("youtube", canal["id"], canal["snippet"]["title"], {}))
        # Google Business Profile: cuentas → fichas. Google exige aprobar el acceso a estas
        # APIs por proyecto; hasta entonces responde 403 y se muestra como aviso.
        r = await http.get(
            "https://mybusinessaccountmanagement.googleapis.com/v1/accounts", headers=cab
        )
        if r.status_code >= 400:
            activos.append(_aviso("Google Business Profile", r))
        for cuenta in r.json().get("accounts", []) if r.status_code < 400 else []:
            rl = await http.get(
                f"https://mybusinessbusinessinformation.googleapis.com/v1/{cuenta['name']}/locations",
                params={"readMask": "name,title,storefrontAddress", "pageSize": 100},
                headers=cab,
            )
            if rl.status_code >= 400:
                activos.append(_aviso(f"Fichas de {cuenta.get('accountName', cuenta['name'])}", rl))
                continue
            for ficha in rl.json().get("locations", []):
                direccion = (ficha.get("storefrontAddress") or {}).get("locality")
                activos.append(
                    Activo(
                        "google_negocio",
                        f"{cuenta['name']}/{ficha['name']}",
                        f"{ficha.get('title')}{' · ' + direccion if direccion else ''}",
                        {"cuenta": cuenta.get("accountName")},
                    )
                )
    return activos


def credencial_para_guardar(proveedor: str, token: dict[str, Any]) -> str:
    """Lo que se cifra en cuentas_conectadas. Meta: el token. Google: JSON con refresh_token."""
    if proveedor == "meta":
        return str(token["access_token"])
    if proveedor == "linkedin":
        if token.get("refresh_token"):  # app con renovación programática
            return json.dumps(
                {"access_token": token["access_token"], "refresh_token": token["refresh_token"]}
            )
        return str(token["access_token"])
    if proveedor == "tiktok":
        # El access token dura 24 h: el conector lo renueva con el refresh token (365 días)
        if not token.get("refresh_token"):
            raise ConexionError("TikTok no devolvió refresh_token; repite la conexión")
        return json.dumps(credencial_tiktok(token))
    if not token.get("refresh_token"):
        raise ConexionError("Google no devolvió refresh_token; repite la conexión")
    return json.dumps({"tipo": "oauth", "refresh_token": token["refresh_token"]})


def credencial_tiktok(token: dict[str, Any]) -> dict[str, Any]:
    """Forma que se cifra para TikTok; la usan la conexión y la renovación del conector."""
    ahora = datetime.now(UTC)
    return {
        "access_token": token["access_token"],
        "refresh_token": token["refresh_token"],
        "access_expira_en": (
            ahora + timedelta(seconds=int(token.get("expires_in", 0)))
        ).isoformat(),
        "open_id": token.get("open_id"),
        "scope": token.get("scope"),
    }


def expiracion(proveedor: str, token: dict[str, Any]) -> datetime | None:
    if proveedor == "tiktok":
        # Lo que vence de verdad es el refresh token (el access se renueva solo cada día)
        seg_refresh = token.get("refresh_expires_in")
        return datetime.now(UTC) + timedelta(seconds=int(seg_refresh)) if seg_refresh else None
    seg = token.get("expires_in")
    if proveedor == "google" or not seg:
        return None  # refresh token: no expira; Meta business token: según respuesta
    return datetime.now(UTC) + timedelta(seconds=int(seg))


async def revocar_en_proveedor(
    config: Configuracion, plataforma: str, credencial: str | None
) -> bool:
    """Retira el permiso de DatIO en la plataforma, si la plataforma lo permite.

    Hoy solo TikTok (su token es propio de la cuenta). Meta, Google y LinkedIn usan tokens de
    la agencia o del usuario que conectó varias cuentas: revocarlos cortaría las demás.
    Devuelve True si la plataforma confirmó la revocación."""
    if plataforma != "tiktok" or not credencial or not credencial.startswith("{"):
        return False
    token = json.loads(credencial).get("access_token")
    if not token or not config.tiktok_client_key or not config.tiktok_client_secret:
        return False
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(
            TIKTOK_REVOCAR,
            data={
                "client_key": config.tiktok_client_key,
                "client_secret": config.tiktok_client_secret,
                "token": token,
            },
        )
    return r.status_code < 400
