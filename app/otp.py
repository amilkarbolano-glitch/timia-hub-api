"""Códigos de un solo uso para entrar sin Google.

Por qué un código y no un enlace: la cuenta de correo de Timia vive en otro
equipo. Un enlace inicia sesión en el navegador que lo abre, así que entraría
en la máquina donde está el correo y no en la que se está trabajando. Un código
de seis cifras se lee allí y se teclea aquí, que es lo que hacía falta.

Lo que se guarda y lo que no:

  · El código **nunca** se guarda tal cual. Se guarda su huella (SHA-256 con el
    secreto de sesión de pimienta). Quien se asome a la colección no puede
    entrar con lo que ve, y eso incluye a quien tenga la base entera —que esta
    semana supimos que es más gente de la que creíamos.
  · Se compara con `compare_digest`, no con `==`: el tiempo que tarda un `==`
    en fallar delata cuántas cifras acertaste.

Tres cercos contra la fuerza bruta, porque seis cifras son un millón de
combinaciones y una máquina las prueba en un rato:

  1. El código caduca a los 10 minutos.
  2. Cinco intentos y queda quemado, aunque no haya caducado.
  3. Un código nuevo por correo cada 60 s, y 5 por hora.

Un código usado se borra en el acto: sirve una vez.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from . import db
from .config import settings

COLECCION = "_otp"
DIGITOS = 6
VIGENCIA_MIN = 10
MAX_INTENTOS = 5
ESPERA_REENVIO_S = 60
MAX_POR_HORA = 5

log = logging.getLogger("timia.otp")


async def preparar() -> None:
    """Índices. El TTL limpia solo los códigos vencidos."""
    try:
        col = db.db()[COLECCION]
        await col.create_index("email")
        await col.create_index("expiraEn", expireAfterSeconds=0)
    except Exception as e:                       # noqa: BLE001 — no bloquea el arranque
        log.warning("No se pudieron crear los índices de OTP: %s", e)


def _huella(codigo: str, email: str) -> str:
    """Huella del código, atada al correo para que no valga en otra cuenta."""
    pimienta = settings.SESSION_SECRET or "timia"
    return hashlib.sha256(f"{pimienta}:{email.lower()}:{codigo}".encode()).hexdigest()


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(valor) -> datetime | None:
    """Las fechas vuelven de Mongo sin zona horaria, y comparar una ingenua con
    una consciente lanza TypeError. Se asume UTC, que es lo que se guardó."""
    if not isinstance(valor, datetime):
        return None
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


class LimiteAlcanzado(Exception):
    """Se pidieron códigos demasiado seguido o demasiados en una hora."""

    def __init__(self, mensaje: str, segundos: int = 0):
        super().__init__(mensaje)
        self.segundos = segundos


async def crear(email: str) -> str:
    """Genera un código, guarda su huella y lo devuelve para enviarlo por correo.

    El código devuelto es lo único en claro que existe, y solo vive el tiempo
    de componer el correo: a la base va la huella.
    """
    email = email.lower().strip()
    col = db.db()[COLECCION]
    ahora = _ahora()

    ultimo = await col.find_one({"email": email}, sort=[("creadoEn", -1)])
    creado = _utc(ultimo.get("creadoEn")) if ultimo else None
    if creado:
        faltan = ESPERA_REENVIO_S - (ahora - creado).total_seconds()
        if faltan > 0:
            raise LimiteAlcanzado("Espera un momento antes de pedir otro código", int(faltan) + 1)

    desde = ahora - timedelta(hours=1)
    if await col.count_documents({"email": email, "creadoEn": {"$gte": desde}}) >= MAX_POR_HORA:
        raise LimiteAlcanzado("Demasiados códigos en la última hora; inténtalo más tarde", 3600)

    # `randbelow` es criptográfico; `random` no, y aquí eso es la diferencia
    # entre un código y un número adivinable.
    codigo = f"{secrets.randbelow(10 ** DIGITOS):0{DIGITOS}d}"
    await col.insert_one({
        "email": email,
        "huella": _huella(codigo, email),
        "creadoEn": ahora,
        "expiraEn": ahora + timedelta(minutes=VIGENCIA_MIN),
        "intentos": 0,
    })
    return codigo


async def verificar(email: str, codigo: str) -> tuple[bool, str]:
    """(válido, motivo). El motivo es para la bitácora, no para la pantalla:
    decirle a quien prueba si el código era de otro o estaba vencido le dice
    por dónde seguir probando."""
    email = (email or "").lower().strip()
    codigo = (codigo or "").strip()
    if not email or not codigo.isdigit() or len(codigo) != DIGITOS:
        return False, "código con formato inválido"

    col = db.db()[COLECCION]
    doc = await col.find_one({"email": email}, sort=[("creadoEn", -1)])
    if not doc:
        return False, "no hay código pendiente para ese correo"
    expira = _utc(doc.get("expiraEn"))
    if expira and expira < _ahora():
        await col.delete_many({"email": email})
        return False, "código vencido"
    if doc.get("intentos", 0) >= MAX_INTENTOS:
        await col.delete_many({"email": email})
        return False, "demasiados intentos con ese código"

    if not hmac.compare_digest(str(doc.get("huella", "")), _huella(codigo, email)):
        await col.update_one({"_id": doc["_id"]}, {"$inc": {"intentos": 1}})
        return False, "código incorrecto"

    # Acertado: se borran todos los del correo para que no quede ninguno vivo.
    await col.delete_many({"email": email})
    return True, ""
