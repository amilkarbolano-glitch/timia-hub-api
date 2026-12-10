"""Rastro de accesos: toda petición que entra, quién la hizo y desde dónde.

Es una capa distinta de `audit.py`. Aquella anota operaciones sobre los datos
—leer una colección, escribir, un intento rechazado— y se enseña en pantalla.
Esta anota **peticiones**: método, ruta, resultado, cuenta, IP, navegador y una
huella de sesión, para poder reconstruir después quién entró, desde dónde y
cuándo. No se muestra en ninguna pantalla y no hay endpoint que la sirva: vive
en la base y se consulta con `scripts/accesos.py` o directamente con mongosh.

Por qué existe: el día que se preguntó si una cuenta había entrado desde otro
sitio, no había con qué responder. Los logs de uvicorn que llegan a CloudWatch
traen la ruta y el código, pero no la identidad, y detrás de CloudFront ni
siquiera la IP real.

Tres cuidados deliberados:

  · **No guarda cuerpos de petición ni cabeceras de autenticación.** Ahí viajan
    contraseñas, tokens de Firebase y cookies de sesión. Un rastro de accesos
    que almacene credenciales es un incidente esperando a ocurrir, no una
    defensa. Se guarda la ruta sin su query, por lo mismo.
  · **La huella de sesión es un hash, no la cookie.** Sirve para saber si dos
    peticiones vienen del mismo navegador sin que nadie pueda sacar de aquí una
    sesión utilizable.
  · **Nunca bloquea ni retrasa la respuesta.** Se escribe en segundo plano y,
    si falla, la petición ya se contestó.

Sobre a quién se le dice: registrar los accesos a una herramienta de trabajo es
práctica corriente y, después de lo de hoy, necesario. Que el equipo sepa que
existe no le quita utilidad —quien hace algo indebido igual queda registrado— y
sí evita la conversación incómoda de explicar por qué nadie lo sabía. En
Colombia, además, la Ley 1581 de 2012 pide informar sobre el tratamiento de
datos personales, y una IP asociada a una persona lo es.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any

from . import db
from .config import settings
from .security import decode_session_token

COLECCION = "_accesos"
DIAS_RETENCION = 365

#  Ruido puro, y de los que entierran lo que importa:
#    · el chequeo de salud lo llama el balanceador cada pocos segundos;
#    · /api/keys lo consulta cada pestaña abierta cada pocos segundos para
#      enterarse de qué cambió. Son metadatos, no datos, y a diez personas
#      conectadas serían más de un millón de registros al mes: el rastro
#      dejaría de servir para lo que se hizo.
#  Lo que esas sesiones hagan de verdad —leer, escribir— sí queda anotado.
RUTAS_IGNORADAS = {"/api/health", "/api/keys", "/favicon.ico"}

log = logging.getLogger("timia.accesos")

#  Las tareas en vuelo se guardan para que el recolector de basura no se las
#  lleve antes de que escriban.
_en_vuelo: set[asyncio.Task] = set()


async def preparar() -> None:
    """Índices del rastro. Si no se pueden crear, se sigue sin ellos."""
    try:
        col = db.db()[COLECCION]
        await col.create_index([("at", -1)])
        await col.create_index([("actorId", 1), ("at", -1)])
        await col.create_index([("ip", 1), ("at", -1)])
        await col.create_index("at", expireAfterSeconds=DIAS_RETENCION * 24 * 3600)
    except Exception as e:                       # noqa: BLE001 — el rastro no manda
        log.warning("No se pudieron crear los índices del rastro: %s", e)


def ip_de(request: Any) -> str:
    """La IP real. Detrás de CloudFront y el ALB, la del socket es la del edge."""
    if request is None:
        return ""
    reenviada = request.headers.get("x-forwarded-for", "")
    if reenviada:
        return reenviada.split(",")[0].strip()
    return request.client.host if request.client else ""


def huella_sesion(token: str | None) -> str:
    """Identifica un navegador entre peticiones sin guardar su cookie."""
    if not token:
        return ""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def identidad(request: Any) -> dict[str, str]:
    """Quién pide, leído de la cookie firmada. Sin tocar la base."""
    if request is None:
        return {"actorId": "", "actorEmail": "", "actorRole": "", "sesion": ""}
    token = request.cookies.get(settings.COOKIE_NAME)
    datos = decode_session_token(token) if token else None
    if not datos:
        # Una API key de servicio es anónima pero no es nadie: se distingue.
        if settings.API_KEY and request.headers.get("x-api-key") == settings.API_KEY:
            return {"actorId": "servicio", "actorEmail": "", "actorRole": "servicio", "sesion": ""}
        return {"actorId": "", "actorEmail": "", "actorRole": "", "sesion": huella_sesion(token)}
    return {
        "actorId": str(datos.get("sub", "")),
        "actorEmail": str(datos.get("email") or ""),
        "actorRole": str(datos.get("role") or ""),
        "sesion": huella_sesion(token),
    }


async def registrar(doc: dict[str, Any]) -> None:
    """Escribe una entrada. Nunca lanza."""
    try:
        await db.db()[COLECCION].insert_one({"at": db.now_iso(), **doc})
    except Exception as e:                       # noqa: BLE001 — ver docstring
        log.warning("No se pudo anotar el acceso: %s", e)


def en_segundo_plano(doc: dict[str, Any]) -> None:
    """Agenda la escritura sin hacer esperar a la respuesta."""
    try:
        tarea = asyncio.create_task(registrar(doc))
        _en_vuelo.add(tarea)
        tarea.add_done_callback(_en_vuelo.discard)
    except RuntimeError:
        pass                                     # sin bucle de eventos: no hay nada que anotar


def anotar_peticion(request: Any, estado: int, ms: float) -> None:
    """Una petición HTTP completa."""
    ruta = request.url.path
    if ruta in RUTAS_IGNORADAS:
        return
    en_segundo_plano({
        "tipo": "peticion",
        "metodo": request.method,
        # Sin query: ahí puede ir cualquier cosa que alguien pegue en una URL.
        "ruta": ruta,
        "estado": estado,
        "ms": round(ms, 1),
        "ip": ip_de(request),
        "ua": request.headers.get("user-agent", "")[:300],
        **identidad(request),
    })


def anotar_sesion(request: Any | None, *, evento: str, email: str = "", proveedor: str = "",
                  resultado: str = "ok", motivo: str = "", actor_id: str = "") -> None:
    """Un intento de entrar, salir o renovar sesión.

    El correo se guarda tal como vino aunque la cuenta no exista: un intento
    contra una cuenta que no existe es exactamente lo que interesa ver.
    """
    en_segundo_plano({
        "tipo": "sesion",
        "evento": evento,
        "email": email,
        "proveedor": proveedor,
        "resultado": resultado,
        "motivo": motivo,
        "actorId": actor_id,
        "ip": ip_de(request),
        "ua": (request.headers.get("user-agent", "")[:300] if request is not None else ""),
    })
