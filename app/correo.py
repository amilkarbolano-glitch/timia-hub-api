"""Envío de correo por SMTP, para los códigos de acceso.

Se usa `smtplib` de la biblioteca estándar: no hace falta dependencia nueva, y
una dependencia menos en la ruta de autenticación es una superficie menos.

Pensado para una contraseña de aplicación de Google Workspace, que es lo que se
puede tener hoy sin verificar dominios ni esperar aprobaciones. Si algún día se
pasa a SES, lo único que cambia es este módulo.

Dos cuidados:

  · El envío va en un hilo aparte. `smtplib` es bloqueante y la API es async:
    llamarlo directo congelaría el bucle de eventos y, con él, a todo el que
    estuviera usando la aplicación en ese momento.
  · Los errores se registran sin el cuerpo del mensaje y sin la contraseña.
    Un log que escupe credenciales es el siguiente incidente.
"""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import time
from email.message import EmailMessage

from . import db
from .config import settings

log = logging.getLogger("timia.correo")


# La config SMTP puede venir de dos sitios: del entorno (Secrets Manager, cuando
# alguien con consola lo deje así) o de un documento en Mongo (_config/smtp).
# El de Mongo gana, porque es lo que se puede editar en caliente sin tocar AWS:
# se inserta el documento y, pasado el TTL, la opción aparece sin reiniciar.
#
# AVISO: la contraseña guardada en Mongo queda legible para quien tenga la
# credencial de la base. Es un compromiso a conciencia para poder habilitarlo
# sin consola; en cuanto el secreto viva en Secrets Manager, bórrese el campo
# del documento y esto vuelve a leer del entorno.
_CACHE: dict | None = None
_CACHE_T: float = 0.0
_TTL_S = 20.0


def _del_entorno() -> dict:
    return {
        "host": settings.SMTP_HOST, "port": settings.SMTP_PORT,
        "user": settings.SMTP_USER, "password": settings.SMTP_PASSWORD,
        "from": settings.SMTP_FROM, "ssl": settings.SMTP_SSL,
    }


async def config() -> dict:
    """La config SMTP efectiva: entorno como base, Mongo por encima."""
    global _CACHE, _CACHE_T
    ahora = time.monotonic()
    if _CACHE is not None and ahora - _CACHE_T < _TTL_S:
        return _CACHE
    cfg = _del_entorno()
    try:
        doc = await db.db()["_config"].find_one({"_id": "smtp"})
        if doc:
            for k in ("host", "user", "password", "from"):
                if doc.get(k):
                    cfg[k] = doc[k]
            if doc.get("port") is not None:
                cfg["port"] = int(doc["port"])
            if doc.get("ssl") is not None:
                cfg["ssl"] = bool(doc["ssl"])
    except Exception as e:                       # noqa: BLE001 — Mongo caído no tumba el login
        log.warning("No se pudo leer _config/smtp: %s", type(e).__name__)
    _CACHE, _CACHE_T = cfg, ahora
    return cfg


def _olvidar_cache() -> None:
    """Para que las pruebas no se contaminen entre sí."""
    global _CACHE
    _CACHE = None


async def configurado() -> bool:
    """Si hay con qué enviar. Sin esto, la opción no se ofrece en el login."""
    c = await config()
    return bool(c["host"] and c["user"] and c["password"])


def _enviar_sincrono(msg: EmailMessage, c: dict) -> None:
    contexto = ssl.create_default_context()
    if c["ssl"]:
        with smtplib.SMTP_SSL(c["host"], c["port"], context=contexto, timeout=20) as s:
            s.login(c["user"], c["password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(c["host"], c["port"], timeout=20) as s:
            s.starttls(context=contexto)
            s.login(c["user"], c["password"])
            s.send_message(msg)


async def enviar(para: str, asunto: str, texto: str) -> bool:
    """Manda un correo. Devuelve si salió; nunca lanza hacia la petición."""
    c = await config()
    if not (c["host"] and c["user"] and c["password"]):
        log.warning("SMTP sin configurar: no se envió «%s»", asunto)
        return False
    msg = EmailMessage()
    msg["From"] = c["from"] or c["user"]
    msg["To"] = para
    msg["Subject"] = asunto
    msg.set_content(texto)
    try:
        await asyncio.to_thread(_enviar_sincrono, msg, c)
        return True
    except Exception as e:                       # noqa: BLE001 — ver docstring
        log.warning("No se pudo enviar el correo a %s: %s", para, type(e).__name__)
        return False


def cuerpo_codigo(codigo: str, minutos: int) -> tuple[str, str]:
    """Asunto y cuerpo del correo con el código.

    El asunto lleva el código porque así se lee desde la notificación del
    teléfono sin abrir el correo, que es justo el caso de uso: leerlo en un
    equipo y teclearlo en otro.
    """
    asunto = f"{codigo} es tu código de acceso a Timia Hub"
    cuerpo = (
        f"Tu código de acceso es:\n\n    {codigo}\n\n"
        f"Caduca en {minutos} minutos y sirve una sola vez.\n\n"
        "Si no has intentado entrar en Timia Hub, puedes ignorar este correo: "
        "sin el código nadie entra con tu cuenta.\n"
    )
    return asunto, cuerpo
