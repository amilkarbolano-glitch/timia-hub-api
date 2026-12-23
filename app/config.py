"""Configuración por variables de entorno."""
import os
import secrets


def _env(name: str) -> str | None:
    """Valor de entorno; vacío (típico de un .env con `VAR=`) cuenta como no definido."""
    v = os.getenv(name)
    return None if v is None or not v.strip() else v.strip()


def _bool(name: str, default: bool) -> bool:
    v = _env(name)
    return default if v is None else v.lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    v = _env(name)
    try:
        return int(v) if v is not None else default
    except ValueError:
        return default


class Settings:
    MONGO_URL: str = _env("MONGO_URL") or "mongodb://mongo:27017"
    MONGO_DB: str = _env("MONGO_DB") or "timia"
    # Credenciales aparte de la URL (no hace falta codificar caracteres especiales de la clave). Vacías ⇒ las de la URL
    MONGO_USER: str = _env("MONGO_USER") or ""
    MONGO_PASSWORD: str = os.getenv("MONGO_PASSWORD", "")
    # Sesión
    SESSION_SECRET: str = os.getenv("SESSION_SECRET", "")
    SESSION_HOURS: int = _int("SESSION_HOURS", 8)
    COOKIE_NAME: str = _env("COOKIE_NAME") or "timia_session"
    COOKIE_SECURE: bool = _bool("COOKIE_SECURE", False)     # true detrás de HTTPS
    COOKIE_SAMESITE: str = _env("COOKIE_SAMESITE") or "lax"
    # Firebase Authentication (proveedor Google). Vacío ⇒ ver GOOGLE_CLIENT_ID / demo
    FIREBASE_PROJECT_ID: str = _env("FIREBASE_PROJECT_ID") or ""
    FIREBASE_API_KEY: str = _env("FIREBASE_API_KEY") or ""          # config pública del front
    FIREBASE_AUTH_DOMAIN: str = _env("FIREBASE_AUTH_DOMAIN") or ""
    FIREBASE_APP_ID: str = _env("FIREBASE_APP_ID") or ""
    # Google Sign-In directo (GIS/OIDC) — alternativa sin Firebase
    GOOGLE_CLIENT_ID: str = _env("GOOGLE_CLIENT_ID") or ""
    ALLOWED_EMAIL_DOMAINS: list[str] = [d.strip().lower() for d in os.getenv("ALLOWED_EMAIL_DOMAINS", "").split(",") if d.strip()]
    # Login demo (cuentas del panel sin contraseña). Por defecto solo si no hay Google configurado
    ALLOW_DEMO_LOGIN: bool = _bool("ALLOW_DEMO_LOGIN", _env("GOOGLE_CLIENT_ID") is None and _env("FIREBASE_PROJECT_ID") is None)
    # Primer administrador: si la base no tiene usuarios y entra este correo por Google,
    # se crea como gerente de cuenta. Después no vuelve a hacer nada (no reactiva ni cambia roles).
    # Lector de capturas de TR: Apps Script publicado como web app. Vacío ⇒ la
    # vista pública guarda la captura pero avisa de que nadie la ha leído.
    # Foto diaria del plan a las 18:00 (Bogotá). Apagarlo en pruebas y en
    # cualquier entorno que comparta base con producción: dos APIs tomando el
    # corte del mismo día no se estorban (es idempotente), pero ensucian el log.
    CORTE_DIARIO: bool = _bool("CORTE_DIARIO", True)
    TR_SCRIPT_URL: str = _env("TR_SCRIPT_URL") or ""
    TR_SCRIPT_TIMEOUT: int = _int("TR_SCRIPT_TIMEOUT", 45)
    BOOTSTRAP_ADMIN_EMAIL: str = (_env("BOOTSTRAP_ADMIN_EMAIL") or "").lower()
    BOOTSTRAP_ADMIN_NAME: str = _env("BOOTSTRAP_ADMIN_NAME") or ""
    # ── Entrar con código al correo (OTP) ──────────────────────────────────
    # La cuenta de correo de Timia vive en otro equipo, así que un enlace no
    # sirve: iniciaría sesión donde está el correo y no donde se trabaja. Un
    # código se lee allí y se teclea aquí. Pensado para una contraseña de
    # aplicación de Google Workspace; con SES solo cambiaría `correo.py`.
    SMTP_HOST: str = _env("SMTP_HOST") or ""
    SMTP_PORT: int = _int("SMTP_PORT", 587)
    SMTP_SSL: bool = _bool("SMTP_SSL", False)        # 587 + STARTTLS por defecto
    SMTP_USER: str = _env("SMTP_USER") or ""
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = _env("SMTP_FROM") or ""
    # Se ofrece la opción solo si hay con qué enviar: un botón que no puede
    # mandar el código es peor que no tener botón.
    ALLOW_OTP_LOGIN: bool = _bool("ALLOW_OTP_LOGIN", True)

    # Acceso servicio-a-servicio (scripts, integraciones)
    API_KEY: str = os.getenv("TIMIA_API_KEY", "")
    CORS_ORIGINS: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    SEED_ON_START: bool = _bool("SEED_ON_START", True)
    SEED_FILE: str = os.getenv("SEED_FILE", "")
    # Carpeta con datos de arranque que se fusionan sin pisar lo existente.
    # BOOTSTRAP_ON_START=0 lo desactiva.
    BOOTSTRAP_DIR: str = os.getenv("BOOTSTRAP_DIR", "")
    BOOTSTRAP_ON_START: bool = os.getenv("BOOTSTRAP_ON_START", "1") not in ("0", "false", "False")
    # Rate limit de /api/auth/* (peticiones por minuto por IP)
    AUTH_RATE_LIMIT: int = _int("AUTH_RATE_LIMIT", 30)

    def __init__(self) -> None:
        if not self.SESSION_SECRET:
            # Secreto efímero: las sesiones se invalidan al reiniciar. En producción define SESSION_SECRET.
            self.SESSION_SECRET = secrets.token_urlsafe(48)
            self._ephemeral_secret = True
        else:
            self._ephemeral_secret = False


settings = Settings()
