"""La lectura del estado va acotada por rol y proyecto.

Hasta que esto existió, `GET /api/state` devolvía la base entera a cualquier
sesión válida: bastaba con tener cuenta para bajarse los planes, la bitácora y
las imputaciones de proyectos ajenos, y el front lo dejaba todo escrito en el
navegador de quien preguntara.
"""
from conftest import login

OTRO = {"id": "OTRO", "name": "Proyecto ajeno", "client": "Banco X"}
ISSUE_OTRO = {"id": "iss-otro", "projectId": "OTRO", "titulo": "Bloqueante ajeno",
              "tipo": "bloqueante", "estado": "abierto"}
ISSUE_MIO = {"id": "iss-mio", "projectId": "MIGBD", "titulo": "Bloqueante propio",
             "tipo": "bloqueante", "estado": "abierto"}


def estado(c):
    r = c.get("/api/state")
    assert r.status_code == 200, r.text
    return r.json()


def put(c, key, value):
    return c.put(f"/api/state/{key}", json={"value": value})


def sembrar_dos_proyectos(client):
    """Rodolfo (gerente, ve todo) deja un proyecto ajeno con su bloqueante."""
    login(client, "u-rodolfo")
    proyectos = estado(client)["timia_admin_projects"]
    assert put(client, "timia_admin_projects", proyectos + [OTRO]).status_code == 200
    assert put(client, "timia_plan_issues", [ISSUE_MIO, ISSUE_OTRO]).status_code == 200
    client.post("/api/auth/logout")


# ─── recorte por proyecto ────────────────────────────────────────────────────

def test_developer_no_ve_proyectos_ajenos(client):
    sembrar_dos_proyectos(client)
    login(client, "u-santiago")                      # developer, solo MIGBD
    s = estado(client)
    ids = {i["id"] for i in s["timia_plan_issues"]}
    assert ids == {"iss-mio"}, "un developer recibió el bloqueante de un proyecto ajeno"
    assert {p["id"] for p in s["timia_admin_projects"]} == {"MIGBD"}


def test_gerente_de_cuenta_sigue_viendo_todo(client):
    sembrar_dos_proyectos(client)
    login(client, "u-rodolfo")                       # account_manager: projects.view_all
    s = estado(client)
    assert {i["id"] for i in s["timia_plan_issues"]} == {"iss-mio", "iss-otro"}
    assert {p["id"] for p in s["timia_admin_projects"]} == {"MIGBD", "OTRO"}


def test_lider_tecnico_solo_sus_proyectos(client):
    sembrar_dos_proyectos(client)
    login(client, "u-amilkar")                       # tech_lead, sin projects.view_all
    assert {i["id"] for i in estado(client)["timia_plan_issues"]} == {"iss-mio"}


def test_key_suelta_tambien_va_acotada(client):
    """`GET /api/state/{key}` tenía el mismo agujero que el estado completo."""
    sembrar_dos_proyectos(client)
    login(client, "u-santiago")
    r = client.get("/api/state/timia_plan_issues")
    assert r.status_code == 200
    assert {i["id"] for i in r.json()} == {"iss-mio"}


# ─── el recorte no puede volverse pérdida de datos ───────────────────────────

def test_escribir_no_borra_lo_que_no_se_vio(client):
    """El front manda la colección entera en cada PUT.

    Si el servidor aplicara tal cual lo que manda un developer —que es solo su
    parte—, los proyectos ajenos desaparecerían de la base sin que nadie los
    tocara. Esta es la prueba que vigila esa trampa.
    """
    sembrar_dos_proyectos(client)

    login(client, "u-santiago")
    mios = estado(client)["timia_plan_issues"]
    assert {i["id"] for i in mios} == {"iss-mio"}
    editado = [{**mios[0], "titulo": "Bloqueante propio, editado"}]
    assert put(client, "timia_plan_issues", editado).status_code == 200
    client.post("/api/auth/logout")

    login(client, "u-rodolfo")
    todos = {i["id"]: i for i in estado(client)["timia_plan_issues"]}
    assert "iss-otro" in todos, "la escritura de un developer borró el proyecto ajeno"
    assert todos["iss-otro"]["titulo"] == "Bloqueante ajeno"
    assert todos["iss-mio"]["titulo"] == "Bloqueante propio, editado"


def test_no_se_cuela_un_item_ajeno_al_escribir(client):
    """Reinyectar lo oculto repone lo de antes: no es una puerta para colarse.

    Lo oculto manda sobre lo que llega, así que mandar un ítem de otro proyecto
    —adivinando su id— no lo cambia ni lo duplica: vuelve como estaba.
    """
    sembrar_dos_proyectos(client)
    login(client, "u-santiago")
    intento = [ISSUE_MIO, {**ISSUE_OTRO, "titulo": "secuestrado"}]
    put(client, "timia_plan_issues", intento)
    client.post("/api/auth/logout")

    login(client, "u-rodolfo")
    issues = estado(client)["timia_plan_issues"]
    assert len(issues) == 2, "la reinyección duplicó un ítem"
    todos = {i["id"]: i for i in issues}
    assert todos["iss-otro"]["titulo"] == "Bloqueante ajeno"


# ─── colecciones que piden permiso para leerse ───────────────────────────────

def test_solicitudes_de_acceso_solo_para_quien_administra(client):
    login(client, "u-rodolfo")
    assert put(client, "timia_access_requests",
               [{"id": "sol-1", "email": "alguien@timia.ai", "estado": "pendiente"}]).status_code == 200
    assert "timia_access_requests" in estado(client)
    client.post("/api/auth/logout")

    login(client, "u-santiago")                      # developer: sin team.manage
    assert "timia_access_requests" not in estado(client)
    assert client.get("/api/state/timia_access_requests").status_code == 403


def test_reportes_de_tiempo_solo_los_propios(client):
    login(client, "u-rodolfo")                       # tr.load_any
    entries = [{"id": "tr-1", "userId": "u-santiago", "horas": 8},
               {"id": "tr-2", "userId": "u-juliana", "horas": 6}]
    assert put(client, "timia_tr_entries", entries).status_code == 200
    assert len(estado(client)["timia_tr_entries"]) == 2
    client.post("/api/auth/logout")

    login(client, "u-santiago")                      # sin tr.load_any
    mios = estado(client)["timia_tr_entries"]
    assert {e["id"] for e in mios} == {"tr-1"}


# ─── lo que no se toca ───────────────────────────────────────────────────────

def test_la_configuracion_comun_sigue_llegando(client):
    """Festivos, ANS y el catálogo de etapas los necesita todo el mundo."""
    sembrar_dos_proyectos(client)
    login(client, "u-santiago")
    s = estado(client)
    for k in ("timia_holidays", "timia_ans_config", "timia_bbva_ans_config", "timia_inv_stages"):
        assert s.get(k), f"{k} dejó de llegarle a un developer"


def test_el_equipo_sigue_visible_para_pintar_nombres(client):
    login(client, "u-santiago")
    assert len(estado(client)["timia_admin_users"]) == 5


# ─── los metadatos de sincronización también van acotados ────────────────────

def test_keys_no_delata_colecciones_que_no_se_pueden_leer(client):
    """`/api/keys` alimenta la reactividad, así que lo consulta todo el mundo
    cada pocos segundos. Si listara colecciones que a esa persona no se le
    pueden servir, sería la misma fuga por la puerta de al lado."""
    login(client, "u-rodolfo")
    assert put(client, "timia_access_requests",
               [{"id": "sol-9", "email": "x@timia.ai", "estado": "pendiente"}]).status_code == 200
    nombres = {m["_id"] for m in client.get("/api/keys").json()}
    assert "timia_access_requests" in nombres
    client.post("/api/auth/logout")

    login(client, "u-santiago")                      # developer: sin team.manage
    nombres = {m["_id"] for m in client.get("/api/keys").json()}
    assert "timia_access_requests" not in nombres
    assert "timia_holidays" in nombres, "la configuración común sí tiene que salir"


def test_keys_trae_cuando_cambio_cada_coleccion(client):
    """Es el dato del que vive el poller: sin traerse un solo valor."""
    login(client, "u-rodolfo")
    antes = {m["_id"]: m["updatedAt"] for m in client.get("/api/keys").json()}
    assert put(client, "timia_holidays", ["2027-01-01"]).status_code == 200
    despues = {m["_id"]: m for m in client.get("/api/keys").json()}
    assert despues["timia_holidays"]["updatedAt"] > antes["timia_holidays"]
    assert despues["timia_holidays"]["updatedBy"] == "u-rodolfo", \
        "hace falta saber quién escribió para no recargar lo que uno mismo acaba de guardar"
