"""Autenticación: Google Sign-In (OIDC), código al correo, sesión y modo demo."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import accesos, correo, db, otp
from ..config import settings
from ..permissions import effective_matrix, normalize_role
from ..security import (Principal, clear_session_cookie, create_session_token, current_principal, public_user,
                        rate_limit, set_session_cookie)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class GoogleBody(BaseModel):
    credential: str            # ID token que entrega el botón de Google


class FirebaseBody(BaseModel):
    idToken: str               # ID token de Firebase Auth (getIdToken()) tras signInWithPopup(Google)


class DemoBody(BaseModel):
    userId: str


class OtpPedir(BaseModel):
    email: str


class OtpVerificar(BaseModel):
    email: str
    code: str


@router.get("/config")
async def auth_config():
    """Público: le dice al front qué métodos de login están disponibles."""
    firebase = None
    if settings.FIREBASE_PROJECT_ID and settings.FIREBASE_API_KEY:
        firebase = {"apiKey": settings.FIREBASE_API_KEY, "authDomain": settings.FIREBASE_AUTH_DOMAIN or f"{settings.FIREBASE_PROJECT_ID}.firebaseapp.com",
                    "projectId": settings.FIREBASE_PROJECT_ID, "appId": settings.FIREBASE_APP_ID}
    return {"otp": settings.ALLOW_OTP_LOGIN and await correo.configurado(),
            "firebase": firebase, "google": bool(settings.GOOGLE_CLIENT_ID), "googleClientId": settings.GOOGLE_CLIENT_ID or None,
            "demo": settings.ALLOW_DEMO_LOGIN, "allowedDomains": settings.ALLOWED_EMAIL_DOMAINS}


async def _login_with_email(email: str, provider: str, response: Response, request: Request | None = None, name: str = ""):
    """Autenticado por Google ≠ autorizado: el correo debe existir y estar activo en timia_admin_users.
    Si es del dominio permitido pero no está registrado, queda como solicitud de acceso pendiente."""
    email = email.strip().lower()
    if settings.ALLOWED_EMAIL_DOMAINS and email.split("@")[-1] not in settings.ALLOWED_EMAIL_DOMAINS:
        accesos.anotar_sesion(request, evento="entrar", email=email, proveedor=provider,
                              resultado="denegado", motivo="dominio no permitido")
        raise HTTPException(status_code=403, detail=f"Solo se permiten cuentas de {', '.join(settings.ALLOWED_EMAIL_DOMAINS)}")
    user = await db.find_user_by_email(email)
    if not user and settings.BOOTSTRAP_ADMIN_EMAIL == email and await db.count_users() == 0:
        # Arranque en limpio: el primer administrador se crea a sí mismo al entrar
        user = await db.create_bootstrap_admin(email, name or settings.BOOTSTRAP_ADMIN_NAME)
        print(f"[bootstrap] usuario inicial creado: {email} (gerente de cuenta)")
    if not user:
        req = await db.upsert_access_request(email, name, provider)
        accesos.anotar_sesion(request, evento="entrar", email=email, proveedor=provider,
                              resultado="denegado", motivo="cuenta no registrada")
        raise HTTPException(status_code=403, detail={"code": "pending_approval", "email": email, "requestedAt": req.get("requestedAt"),
                                                     "message": f"{email} aún no tiene acceso a Timia Hub. Tu solicitud quedó registrada; un PM o el gerente de cuenta debe aprobarla en Administración › Solicitudes."})
    set_session_cookie(response, create_session_token(user, provider))
    accesos.anotar_sesion(request, evento="entrar", email=email, proveedor=provider, actor_id=str(user.get("id", "")))
    return {"user": public_user(user), "provider": provider}


@router.post("/firebase")
async def login_firebase(body: FirebaseBody, request: Request, response: Response):
    """Login con Firebase Authentication (proveedor Google): verifica el ID token de Firebase."""
    rate_limit(request)
    if not settings.FIREBASE_PROJECT_ID:
        raise HTTPException(status_code=400, detail="Firebase no está configurado (FIREBASE_PROJECT_ID)")
    try:
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token
        info = id_token.verify_firebase_token(body.idToken, g_requests.Request(), audience=settings.FIREBASE_PROJECT_ID, clock_skew_in_seconds=10)
    except Exception:
        accesos.anotar_sesion(request, evento="entrar", proveedor="firebase",
                              resultado="denegado", motivo="token inválido o expirado")
        raise HTTPException(status_code=401, detail="Token de Firebase inválido o expirado")
    email = str(info.get("email", "")).lower()
    if not email or not info.get("email_verified", False):
        raise HTTPException(status_code=401, detail="Correo no verificado por el proveedor")
    return await _login_with_email(email, "firebase", response, request, name=str(info.get("name", "")))


@router.post("/google")
async def login_google(body: GoogleBody, request: Request, response: Response):
    rate_limit(request)
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=400, detail="Google Sign-In no está configurado (GOOGLE_CLIENT_ID)")
    try:
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token
        info = id_token.verify_oauth2_token(body.credential, g_requests.Request(), settings.GOOGLE_CLIENT_ID, clock_skew_in_seconds=10)
    except Exception:
        accesos.anotar_sesion(request, evento="entrar", proveedor="google",
                              resultado="denegado", motivo="token inválido o expirado")
        raise HTTPException(status_code=401, detail="Token de Google inválido o expirado")
    email = str(info.get("email", "")).lower()
    if not info.get("email_verified", False) or not email:
        raise HTTPException(status_code=401, detail="Correo de Google no verificado")
    return await _login_with_email(email, "google", response, request, name=str(info.get("name", "")))


@router.get("/demo-accounts")
async def demo_accounts():
    """Cuentas disponibles para el login demo (solo si está activo). No expone nada sensible."""
    if not settings.ALLOW_DEMO_LOGIN:
        raise HTTPException(status_code=403, detail="El acceso demo está desactivado")
    users = [doc["item"] async for doc in db.db()[db.USERS_KEY].find({}, {"item": 1}).sort("_ord", 1)]
    active = [u for u in users if u.get("active", True)]
    demo = [u for u in active if u.get("demo")]          # si hay cuentas marcadas como demo, solo esas
    return [public_user(u) for u in (demo or active)]


@router.post("/demo")
async def login_demo(body: DemoBody, request: Request, response: Response):
    """Login sin contraseña con una cuenta del panel. Solo si ALLOW_DEMO_LOGIN (por defecto: cuando no hay Google)."""
    rate_limit(request)
    if not settings.ALLOW_DEMO_LOGIN:
        accesos.anotar_sesion(request, evento="entrar", proveedor="demo",
                              resultado="denegado", motivo="acceso demo desactivado")
        raise HTTPException(status_code=403, detail="El acceso demo está desactivado; inicia sesión con Google")
    user = await db.find_user_by_id(body.userId)
    if not user:
        accesos.anotar_sesion(request, evento="entrar", proveedor="demo", actor_id=str(body.userId),
                              resultado="denegado", motivo="usuario no encontrado o inactivo")
        raise HTTPException(status_code=404, detail="Usuario no encontrado o inactivo")
    set_session_cookie(response, create_session_token(user, "demo"))
    accesos.anotar_sesion(request, evento="entrar", email=str(user.get("email", "")), proveedor="demo",
                          actor_id=str(user.get("id", "")))
    return {"user": public_user(user), "provider": "demo"}


@router.get("/me")
async def me(p: Principal = Depends(current_principal)):
    if p.kind == "service":
        return {"user": None, "service": True}
    user = await db.find_user_by_id(p.id)
    if not user:
        raise HTTPException(status_code=401, detail="Sesión inválida (usuario eliminado o inactivo)")
    matrix = effective_matrix(await db.read_key("timia_role_permissions"))
    return {"user": public_user(user), "provider": p.user.get("prv"), "exp": p.user.get("exp"),
            "permissions": matrix.get(normalize_role(user.get("role")), [])}


@router.post("/logout")
async def logout(request: Request, response: Response):
    ident = accesos.identidad(request)
    clear_session_cookie(response)
    accesos.anotar_sesion(request, evento="salir", email=ident["actorEmail"], actor_id=ident["actorId"])
    return {"ok": True}


# ─── Entrar con un código enviado al correo ──────────────────────────────────
#
# Existe porque la cuenta de correo de Timia vive en otro equipo: un enlace
# iniciaría sesión allí y no donde se está trabajando. Un código cruza de
# máquina. Las comprobaciones son las mismas que para Google —dominio
# permitido y cuenta registrada en Mongo—, de modo que las dos puertas dejan
# pasar exactamente a la misma gente.

@router.post("/otp/request")
async def otp_request(body: OtpPedir, request: Request):
    rate_limit(request)
    if not (settings.ALLOW_OTP_LOGIN and await correo.configurado()):
        raise HTTPException(status_code=403, detail="El acceso con código no está disponible")

    email = (body.email or "").strip().lower()
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="Escribe un correo válido")

    dominios = settings.ALLOWED_EMAIL_DOMAINS
    if dominios and email.split("@")[-1] not in dominios:
        accesos.anotar_sesion(request, evento="codigo", email=email, proveedor="otp",
                              resultado="denegado", motivo="dominio no permitido")
        raise HTTPException(status_code=403, detail=f"Solo se permiten cuentas de {', '.join(dominios)}")

    user = await db.find_user_by_email(email)
    if not user:
        # Mismo trato que con Google: se deja la solicitud y no se manda código.
        # Mandarlo a quien no tiene cuenta no le sirve de nada y nos convierte
        # en una forma cómoda de molestar a cualquier buzón del dominio.
        await db.upsert_access_request(email, "", "otp")
        accesos.anotar_sesion(request, evento="codigo", email=email, proveedor="otp",
                              resultado="denegado", motivo="cuenta no registrada")
        raise HTTPException(status_code=403,
                            detail="Tu correo no tiene acceso todavía. Queda registrada la solicitud.")

    try:
        codigo = await otp.crear(email)
    except otp.LimiteAlcanzado as e:
        accesos.anotar_sesion(request, evento="codigo", email=email, proveedor="otp",
                              resultado="denegado", motivo=str(e))
        raise HTTPException(status_code=429, detail=str(e)) from e

    asunto, cuerpo = correo.cuerpo_codigo(codigo, otp.VIGENCIA_MIN)
    if not await correo.enviar(email, asunto, cuerpo):
        accesos.anotar_sesion(request, evento="codigo", email=email, proveedor="otp",
                              resultado="denegado", motivo="no se pudo enviar el correo")
        raise HTTPException(status_code=502, detail="No se pudo enviar el código. Inténtalo en un momento.")

    accesos.anotar_sesion(request, evento="codigo", email=email, proveedor="otp",
                          actor_id=str(user.get("id", "")))
    return {"sent": True, "expiresInMinutes": otp.VIGENCIA_MIN}


@router.post("/otp/verify")
async def otp_verify(body: OtpVerificar, request: Request, response: Response):
    rate_limit(request)
    if not (settings.ALLOW_OTP_LOGIN and await correo.configurado()):
        raise HTTPException(status_code=403, detail="El acceso con código no está disponible")

    email = (body.email or "").strip().lower()
    ok, motivo = await otp.verificar(email, body.code)
    if not ok:
        accesos.anotar_sesion(request, evento="entrar", email=email, proveedor="otp",
                              resultado="denegado", motivo=motivo)
        # Un solo mensaje para todos los casos: decir si el código era de otro,
        # estaba vencido o simplemente mal le indica a quien prueba por dónde
        # seguir. El detalle queda en la bitácora, que es donde sirve.
        raise HTTPException(status_code=401, detail="Código incorrecto o vencido")

    # De aquí en adelante es el mismo camino que Google: dominio, cuenta en
    # Mongo, cookie de sesión. Una sola puerta, para que no puedan divergir.
    return await _login_with_email(email, "otp", response, request)
