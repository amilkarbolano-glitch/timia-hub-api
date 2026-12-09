"""La bitácora de accesos registra quién pidió qué.

Antes de esto no había ningún registro de aplicación: ni de lecturas ni de
escrituras. Cuando se preguntó si una cuenta había leído lo que no le tocaba,
no había forma de saberlo.
"""
from conftest import login


def auditoria(c, **params):
    r = c.get("/api/audit", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_una_lectura_del_estado_queda_anotada(client):
    login(client, "u-santiago")
    client.get("/api/state")
    client.post("/api/auth/logout")

    login(client, "u-rodolfo")                       # account_manager: tiene audit.view
    entradas = auditoria(client, accion="leer_estado")
    suyas = [e for e in entradas if e["actorId"] == "u-santiago"]
    assert suyas, "la lectura del estado no quedó registrada"
    assert suyas[0]["resultado"] == "ok"
    assert suyas[0]["actorRole"] == "developer"
    assert suyas[0]["at"]


def test_una_escritura_queda_anotada_con_su_key(client):
    login(client, "u-rodolfo")
    users = client.get("/api/state/timia_admin_users").json()
    users[0]["areaLabel"] = "cambio auditado"
    assert client.put("/api/state/timia_admin_users", json={"value": users}).status_code == 200

    escrituras = [e for e in auditoria(client, accion="escribir_key")
                  if e["key"] == "timia_admin_users"]
    assert escrituras and escrituras[0]["resultado"] == "ok"


def test_un_rechazo_queda_anotado_con_su_motivo(client):
    """Lo que alguien intentó y no pudo es la mitad interesante de una bitácora."""
    login(client, "u-santiago")                      # developer: sin team.manage
    users = client.get("/api/state/timia_admin_users").json()
    users[0]["name"] = "intento"
    assert client.put("/api/state/timia_admin_users", json={"value": users}).status_code == 403
    client.post("/api/auth/logout")

    login(client, "u-rodolfo")
    rechazos = [e for e in auditoria(client, accion="escribir_key")
                if e["resultado"] == "denegado" and e["actorId"] == "u-santiago"]
    assert rechazos, "un intento rechazado no quedó registrado"
    assert "team.manage" in rechazos[0]["motivo"]


def test_la_bitacora_pide_permiso(client):
    login(client, "u-santiago")                      # developer: sin audit.view
    assert client.get("/api/audit").status_code == 403


def test_consultar_la_bitacora_tambien_se_anota(client):
    """Quién mira la bitácora es justo la pregunta que tiene que poder responder."""
    login(client, "u-rodolfo")
    auditoria(client)
    miradas = [e for e in auditoria(client) if e["key"] == "_auditoria"]
    assert miradas and miradas[0]["actorId"] == "u-rodolfo"


def test_se_puede_filtrar_por_persona(client):
    login(client, "u-santiago")
    client.get("/api/state")
    client.post("/api/auth/logout")
    login(client, "u-juliana")
    client.get("/api/state")
    client.post("/api/auth/logout")

    login(client, "u-rodolfo")
    solo = auditoria(client, actor="u-juliana")
    assert solo, "el filtro por persona no devolvió nada"
    assert {e["actorId"] for e in solo} == {"u-juliana"}


def test_la_bitacora_no_es_una_key_del_estado(client):
    """Si se pudiera reescribir con un PUT no sería una auditoría."""
    login(client, "u-rodolfo")
    assert client.get("/api/state/_auditoria").status_code == 400
    assert "_auditoria" not in client.get("/api/state").json()
