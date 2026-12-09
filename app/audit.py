"""Bitácora de accesos: quién pidió qué, cuándo y con qué resultado.

Hasta hoy no existía ningún registro de aplicación. Cuando se preguntó si una
cuenta había leído lo que no le tocaba, la respuesta honesta fue que no había
forma de saberlo —ni de las lecturas ni de las escrituras— y que la pantalla
«Registro de Auditoría» del front eran datos escritos a mano. Un incidente que
no se puede responder se tiene que responder construyendo esto.

Vive en su propia colección, fuera del almacén de estado. Una entrada que el
propio usuario pudiera reescribir con un `PUT /api/state/{key}` no sería una
auditoría: sería una sugerencia.

Dos cosas que esta bitácora no hace, a propósito:

  · No guarda lo que devolvió una respuesta, solo qué se pidió. Copiar el
    contenido multiplicaría por dos los sitios donde vive el dato sensible,
    que es justo lo que estamos tratando de reducir.
  · No es la verdad legal de nada. Es la memoria de la aplicación, y sirve
    para responder «quién tocó esto» sin tener que ir a CloudWatch.

Nunca interrumpe la petición que está registrando: si la bitácora falla, la
aplicación sigue. Un registro que puede tumbar el servicio se termina
desactivando, y entonces no hay registro.
"""
from __future__ import annotations

import logging
from typing import Any

from . import db

COLECCION = "_auditoria"
#  Medio año: suficiente para investigar algo que se notó tarde, y poco para
#  que la colección se convierta en otro depósito de datos personales.
DIAS_RETENCION = 180

log = logging.getLogger("timia.audit")

LECTURA_ESTADO = "leer_estado"
LECTURA_KEY = "leer_key"
ESCRITURA = "escribir_key"
BORRADO = "borrar_key"
SESION = "sesion"


async def preparar() -> None:
    """Índices de la bitácora. Si no se pueden crear, se sigue sin ellos."""
    try:
        col = db.db()[COLECCION]
        await col.create_index([("at", -1)])
        await col.create_index([("actorId", 1), ("at", -1)])
        await col.create_index("at", expireAfterSeconds=DIAS_RETENCION * 24 * 3600)
    except Exception as e:                       # noqa: BLE001 — ver docstring
        log.warning("No se pudieron crear los índices de la bitacora: %s", e)


async def registrar(*, accion: str, actor_id: str, actor_email: str = "", actor_role: str = "",
                    key: str | None = None, resultado: str = "ok", motivo: str = "",
                    ip: str = "", detalle: dict[str, Any] | None = None) -> None:
    """Anota un acceso. Nunca lanza: la petición manda sobre su propio registro."""
    try:
        await db.db()[COLECCION].insert_one({
            "at": db.now_iso(),
            "accion": accion,
            "actorId": actor_id,
            "actorEmail": actor_email,
            "actorRole": actor_role,
            "key": key,
            "resultado": resultado,
            "motivo": motivo,
            "ip": ip,
            **({"detalle": detalle} if detalle else {}),
        })
    except Exception as e:                       # noqa: BLE001 — ver docstring
        log.warning("No se pudo anotar en la bitacora (%s %s): %s", accion, key, e)


async def consultar(*, limite: int = 200, actor_id: str = "", accion: str = "",
                    desde: str = "", hasta: str = "") -> list[dict[str, Any]]:
    """Las entradas más recientes primero, con los filtros que se pidan."""
    filtro: dict[str, Any] = {}
    if actor_id:
        filtro["actorId"] = actor_id
    if accion:
        filtro["accion"] = accion
    if desde or hasta:
        rango: dict[str, str] = {}
        if desde:
            rango["$gte"] = desde
        if hasta:
            # El rango llega como día: se incluye el día entero de la fecha fin.
            rango["$lte"] = hasta if len(hasta) > 10 else f"{hasta}T23:59:59.999999+00:00"
        filtro["at"] = rango
    try:
        docs = await db.db()[COLECCION].find(filtro, {"_id": 0}).sort("at", -1).to_list(length=limite)
        return docs
    except Exception as e:                       # noqa: BLE001
        log.warning("No se pudo leer la bitacora: %s", e)
        return []
