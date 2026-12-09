"""El rastro de accesos: toda petición, con cuenta, IP y navegador.

Es la capa que responde «quién entró, desde dónde y cuándo». No se enseña en
ninguna pantalla ni hay endpoint que la sirva: se lee de la base.
"""
import asyncio

import pytest
from conftest import login

from app import accesos


async def _esperar_escrituras():
    """El rastro se escribe en segundo plano: hay que dejarlo terminar."""
    for _ in range(50):
        if not accesos._en_vuelo:
            return
        await asyncio.sleep(0.01)


def rastro(client, **filtro):
    async def leer():
        await _esperar_escrituras()
        return await accesos.db.db()[accesos.COLECCION].find(filtro, {"_id": 0}).sort("at", -1).to_list(length=500)
    return asyncio.get_event_loop().run_until_complete(leer())


@pytest.fixture(autouse=True)
def _limpio():
    accesos._en_vuelo.clear()
    yield


def test_toda_peticion_queda_registrada_con_cuenta_e_ip(client):
    login(client, "u-santiago")
    client.get("/api/state", headers={"x-forwarded-for": "190.85.1.7, 10.0.0.1",
                                      "user-agent": "Mozilla/5.0 Prueba"})
    entradas = rastro(client, tipo="peticion", ruta="/api/state")
    assert entradas, "la petición no quedó en el rastro"
    e = entradas[0]
    assert e["actorId"] == "u-santiago"
    assert e["actorEmail"]
    assert e["ip"] == "190.85.1.7", "detrás del CDN hay que leer la IP real, no la del edge"
    assert e["ua"] == "Mozilla/5.0 Prueba"
    assert e["metodo"] == "GET" and e["estado"] == 200
    assert isinstance(e["ms"], float)


def test_la_huella_agrupa_las_peticiones_de_una_misma_sesion(client):
    login(client, "u-santiago")
    client.get("/api/state")
    client.get("/api/state/timia_holidays")
    huellas = {e["sesion"] for e in rastro(client, tipo="peticion", actorId="u-santiago")}
    assert len(huellas) == 1 and next(iter(huellas)), "la misma sesión debería tener una sola huella"


def test_la_huella_no_es_la_cookie(client):
    """Sirve para agrupar, no para suplantar: de aquí no sale una sesión usable."""
    user = login(client, "u-santiago")
    assert user
    cookie = client.cookies.get("timia_session") or ""
    client.get("/api/state")
    huella = rastro(client, tipo="peticion", actorId="u-santiago")[0]["sesion"]
    assert huella and huella not in cookie and cookie not in huella


def test_un_intento_de_entrar_que_falla_queda_registrado(client):
    r = client.post("/api/auth/demo", json={"userId": "u-que-no-existe"},
                    headers={"x-forwarded-for": "45.33.2.9"})
    assert r.status_code == 404
    fallos = rastro(client, tipo="sesion", resultado="denegado")
    assert fallos, "un intento fallido de entrar no quedó registrado"
    assert fallos[0]["ip"] == "45.33.2.9"
    assert fallos[0]["motivo"]


def test_entrar_y_salir_quedan_registrados(client):
    login(client, "u-juliana")
    client.post("/api/auth/logout")
    eventos = {e["evento"] for e in rastro(client, tipo="sesion", actorId="u-juliana")}
    assert {"entrar", "salir"} <= eventos


def test_una_peticion_sin_sesion_se_registra_sin_cuenta(client):
    """Lo que intenta alguien sin entrar es justo lo que interesa ver."""
    client.get("/api/state", headers={"x-forwarded-for": "8.8.8.8"})
    anonimas = [e for e in rastro(client, tipo="peticion", ruta="/api/state") if not e["actorId"]]
    assert anonimas and anonimas[0]["estado"] == 401
    assert anonimas[0]["ip"] == "8.8.8.8"


def test_el_chequeo_de_salud_no_ensucia_el_rastro(client):
    client.get("/api/health")
    assert not rastro(client, ruta="/api/health")


def test_el_rastro_no_se_ve_desde_la_aplicacion(client):
    """Es una capa de la base. Si se pudiera leer desde el front, no lo sería."""
    login(client, "u-rodolfo")                       # el rol con más permisos
    assert client.get("/api/state/_accesos").status_code == 400
    assert "_accesos" not in client.get("/api/state").json()
    # Y tampoco sale por la bitácora que sí tiene pantalla.
    assert all(e.get("key") != "_accesos" for e in client.get("/api/audit").json())
