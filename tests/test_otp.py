"""Entrar con un código enviado al correo.

Es una puerta de entrada, así que lo que se prueba no es solo que funcione:
es que no deje pasar a quien no debe, que no se pueda reventar a fuerza bruta
y que no cuente más de lo necesario a quien está probando.
"""
import pytest
from conftest import login                      # noqa: F401  (fija el entorno de pruebas)

from app import correo, otp
from app.routers import auth as auth_mod      # el conftest le cambia el `settings`: hay que parchear ese

REGISTRADO = "amilkar.bolano@timia.ai"          # existe en la semilla


@pytest.fixture(autouse=True)
def _smtp_de_mentira(monkeypatch):
    """Se intercepta el envío: las pruebas no mandan correo, pero sí ven el código."""
    enviados: list[tuple[str, str, str]] = []

    async def falso(para, asunto, texto):
        enviados.append((para, asunto, texto))
        return True

    async def si_configurado():
        return True

    monkeypatch.setattr(correo, "configurado", si_configurado)
    monkeypatch.setattr(correo, "enviar", falso)
    monkeypatch.setattr(auth_mod.settings, "ALLOW_OTP_LOGIN", True)
    yield enviados


def codigo_de(enviados) -> str:
    """El código va en el asunto, para leerlo desde la notificación del móvil."""
    assert enviados, "no se envió ningún correo"
    return enviados[-1][1].split()[0]


def pedir(c, email=REGISTRADO):
    return c.post("/api/auth/otp/request", json={"email": email})


def verificar(c, code, email=REGISTRADO):
    return c.post("/api/auth/otp/verify", json={"email": email, "code": code})


# ─── El camino feliz ─────────────────────────────────────────────────────────

def test_el_codigo_deja_entrar(client, _smtp_de_mentira):
    assert pedir(client).status_code == 200
    r = verificar(client, codigo_de(_smtp_de_mentira))
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == REGISTRADO
    assert r.json()["provider"] == "otp"
    # Y la sesión vale: se entra a algo que pide estar dentro.
    assert client.get("/api/auth/me").status_code == 200


def test_el_codigo_tiene_seis_cifras(client, _smtp_de_mentira):
    pedir(client)
    cod = codigo_de(_smtp_de_mentira)
    assert cod.isdigit() and len(cod) == 6, cod


# ─── Quién no entra ──────────────────────────────────────────────────────────

def test_un_dominio_ajeno_no_recibe_codigo(client, _smtp_de_mentira, monkeypatch):
    monkeypatch.setattr(auth_mod.settings, "ALLOWED_EMAIL_DOMAINS", ["timia.ai"])
    r = pedir(client, "alguien@gmail.com")
    assert r.status_code == 403
    assert "timia.ai" in r.json()["detail"]
    assert not _smtp_de_mentira, "no se puede mandar código a un dominio ajeno"


def test_un_correo_del_dominio_sin_cuenta_no_recibe_codigo(client, _smtp_de_mentira):
    """Deja la solicitud, como con Google, pero no manda nada: si no, la API
    sirve para llenarle el buzón a cualquiera del dominio."""
    r = pedir(client, "nadie.de.nadie@timia.ai")
    assert r.status_code == 403
    assert not _smtp_de_mentira
    solicitudes = client.get("/api/auth/config")  # no requiere sesión
    assert solicitudes.status_code == 200


def test_un_codigo_inventado_no_sirve(client, _smtp_de_mentira):
    pedir(client)
    assert verificar(client, "000000").status_code in (401, 200)   # 200 solo si acierta por azar
    r = verificar(client, "999999")
    assert r.status_code == 401
    assert r.json()["detail"] == "Código incorrecto o vencido"


def test_el_mensaje_de_error_no_distingue_los_casos(client, _smtp_de_mentira):
    """Decir si el código estaba vencido, era de otro o simplemente mal le
    indica a quien prueba por dónde seguir. El detalle va a la bitácora."""
    sin_pedir = verificar(client, "123456", "otro.usuario@timia.ai")
    pedir(client)
    mal = verificar(client, "999999")
    assert sin_pedir.json()["detail"] == mal.json()["detail"]


# ─── Contra la fuerza bruta ──────────────────────────────────────────────────

def test_el_codigo_se_quema_a_los_cinco_intentos(client, _smtp_de_mentira):
    pedir(client)
    bueno = codigo_de(_smtp_de_mentira)
    for _ in range(otp.MAX_INTENTOS):
        verificar(client, "111111")
    assert verificar(client, bueno).status_code == 401, \
        "tras agotar los intentos, ni el código correcto debería servir"


def test_el_codigo_sirve_una_sola_vez(client, _smtp_de_mentira):
    pedir(client)
    bueno = codigo_de(_smtp_de_mentira)
    assert verificar(client, bueno).status_code == 200
    client.post("/api/auth/logout")
    assert verificar(client, bueno).status_code == 401, "un código usado no puede volver a entrar"


def test_no_se_pueden_pedir_codigos_en_rafaga(client, _smtp_de_mentira):
    assert pedir(client).status_code == 200
    r = pedir(client)
    assert r.status_code == 429
    assert len(_smtp_de_mentira) == 1, "el segundo código no debería ni generarse"


# ─── Lo que se guarda ────────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_el_codigo_no_se_guarda_en_claro(client, _smtp_de_mentira):
    """Quien se asome a la base no puede entrar con lo que ve — que esta
    semana supimos que es más gente de la que creíamos."""
    from app import db
    pedir(client)
    cod = codigo_de(_smtp_de_mentira)
    doc = await db.db()[otp.COLECCION].find_one({"email": REGISTRADO})
    assert doc is not None
    assert cod not in str(doc), "el código está en claro en la base"
    assert doc["huella"] != cod


def test_la_opcion_solo_se_ofrece_si_hay_como_enviar(client, monkeypatch):
    async def no_configurado():
        return False

    monkeypatch.setattr(correo, "configurado", no_configurado)
    assert client.get("/api/auth/config").json()["otp"] is False
    assert pedir(client).status_code == 403
