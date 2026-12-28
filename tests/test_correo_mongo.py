"""La config SMTP puede venir de un documento en Mongo (_config/smtp), para
habilitar el login por código sin tocar AWS. Aquí se prueba ese camino: que sin
nada no se ofrece, que con el documento sí, y que el endpoint lo refleja.
"""
import pytest
from conftest import client                      # noqa: F401  (fija el entorno de pruebas)

from app import correo, db

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _cache_limpia():
    correo._olvidar_cache()
    yield
    correo._olvidar_cache()


async def _poner_doc(**campos):
    await db.db()["_config"].replace_one({"_id": "smtp"}, {"_id": "smtp", **campos}, upsert=True)


async def test_sin_doc_ni_entorno_no_esta_configurado(client):
    assert await correo.configurado() is False


async def test_con_doc_en_mongo_queda_configurado(client):
    await _poner_doc(host="smtp.gmail.com", user="a@timia.ai", password="clave-app",
                     **{"from": "Timia Hub <a@timia.ai>"})
    correo._olvidar_cache()
    c = await correo.config()
    assert c["host"] == "smtp.gmail.com"
    assert c["user"] == "a@timia.ai"
    assert c["from"] == "Timia Hub <a@timia.ai>"
    assert c["password"] == "clave-app"
    assert await correo.configurado() is True


async def test_doc_a_medias_no_basta(client):
    # host y user pero sin contraseña: no se puede enviar, así que no se ofrece.
    await _poner_doc(host="smtp.gmail.com", user="a@timia.ai")
    correo._olvidar_cache()
    assert await correo.configurado() is False


async def test_el_endpoint_refleja_el_doc(client):
    assert client.get("/api/auth/config").json()["otp"] is False
    await _poner_doc(host="smtp.gmail.com", user="a@timia.ai", password="clave-app")
    correo._olvidar_cache()
    assert client.get("/api/auth/config").json()["otp"] is True
