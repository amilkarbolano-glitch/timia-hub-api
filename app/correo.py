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
from email.message import EmailMessage

from .config import settings

log = logging.getLogger("timia.correo")


def configurado() -> bool:
    """Si hay con qué enviar. Sin esto, la opción no se ofrece en el login."""
    return bool(settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD)


def _remitente() -> str:
    return settings.SMTP_FROM or settings.SMTP_USER


def _enviar_sincrono(msg: EmailMessage) -> None:
    contexto = ssl.create_default_context()
    if settings.SMTP_SSL:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=contexto, timeout=20) as s:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as s:
            s.starttls(context=contexto)
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)


async def enviar(para: str, asunto: str, texto: str) -> bool:
    """Manda un correo. Devuelve si salió; nunca lanza hacia la petición."""
    if not configurado():
        log.warning("SMTP sin configurar: no se envió «%s»", asunto)
        return False
    msg = EmailMessage()
    msg["From"] = _remitente()
    msg["To"] = para
    msg["Subject"] = asunto
    msg.set_content(texto)
    try:
        await asyncio.to_thread(_enviar_sincrono, msg)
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
