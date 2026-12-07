"""Permisos sobre el dataset del piloto: MIGBD con Rodolfo (gerente), Juan (PM), Amilkar/Juliana (líderes), Santiago (dev)."""
from conftest import login

from app.permissions import check_write, effective_matrix, has


def get(c, key):
    r = c.get(f"/api/state/{key}")
    return r.json() if r.status_code == 200 else None


def put(c, key, value):
    return c.put(f"/api/state/{key}", json={"value": value})


TASK = {"id": "kt-1", "title": "Tarea piloto", "description": "", "priority": "Media", "startDate": "2026-09-13", "endDate": "2026-09-20",
        "status": "backlog", "assigneeIds": ["u-santiago"], "projectId": "MIGBD", "links": [], "comments": []}


# ─── globales ────────────────────────────────────────────────────────────────

def test_developer_cannot_edit_admin_users(client):
    login(client, "u-santiago")
    users = get(client, "timia_admin_users"); users[0]["name"] = "hack"
    r = put(client, "timia_admin_users", users)
    assert r.status_code == 403 and "team.manage" in r.json()["detail"]


def test_pm_and_account_manager_can_edit_admin_users(client):
    for uid in ("u-juan", "u-rodolfo"):
        client.post("/api/auth/logout"); login(client, uid)
        users = get(client, "timia_admin_users"); users[0]["areaLabel"] = f"cambio {uid}"
        assert put(client, "timia_admin_users", users).status_code == 200


def test_noop_write_is_allowed(client):
    login(client, "u-santiago")
    assert put(client, "timia_admin_users", get(client, "timia_admin_users")).status_code == 200


# ─── alcance por proyecto ─────────────────────────────────────────────────────

def test_developer_issue_in_own_project(client):
    login(client, "u-santiago")
    issues = get(client, "timia_plan_issues") or []
    issues.append({"id": "is-t1", "planKey": "MIGBD", "type": "bloqueante", "title": "t", "startDate": "2026-09-13", "createdBy": "x", "createdAt": "x"})
    assert put(client, "timia_plan_issues", issues).status_code == 200


def test_developer_issue_in_other_project_denied(client):
    login(client, "u-santiago")
    issues = get(client, "timia_plan_issues") or []
    issues.append({"id": "is-t2", "planKey": "OTRO", "type": "alerta", "title": "t", "startDate": "2026-09-13", "createdBy": "x", "createdAt": "x"})
    r = put(client, "timia_plan_issues", issues)
    assert r.status_code == 403 and "OTRO" in r.json()["detail"]


def test_developer_hilo_correo_in_own_project(client):
    login(client, "u-santiago")
    hilos = get(client, "timia_mail_hilos") or []
    hilos.append({"id": "h-t1", "planKey": "MIGBD", "projectId": "MIGBD", "asunto": "VoBo del mapeo",
                  "estado": "abierto", "responsable": {"lado": "BBVA", "nombre": "Juan Pablo"},
                  "desde": "2026-11-06", "abiertoEl": "2026-11-06", "seguimiento": [],
                  "creadoPor": "x", "creadoEn": "x"})
    assert put(client, "timia_mail_hilos", hilos).status_code == 200


def test_developer_hilo_correo_in_other_project_denied(client):
    login(client, "u-santiago")
    hilos = get(client, "timia_mail_hilos") or []
    hilos.append({"id": "h-t2", "planKey": "OTRO", "projectId": "OTRO", "asunto": "x",
                  "estado": "abierto", "responsable": {"lado": "TIMIA", "nombre": "y"},
                  "desde": "2026-11-06", "abiertoEl": "2026-11-06", "seguimiento": [],
                  "creadoPor": "x", "creadoEn": "x"})
    r = put(client, "timia_mail_hilos", hilos)
    assert r.status_code == 403 and "OTRO" in r.json()["detail"]


def test_progress_scoped(client):
    pcts = {}
    login(client, "u-santiago")
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 50}).status_code == 403   # dev sin plan.edit_progress
    client.post("/api/auth/logout"); login(client, "u-amilkar")                                    # líder técnico en MIGBD
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 50}).status_code == 200
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 50, "OTRO-doc-0": 10}).status_code == 403
    client.post("/api/auth/logout"); login(client, "u-juan")                                       # PM: solo sus proyectos
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 60, "OTRO-doc-0": 10}).status_code == 403
    client.post("/api/auth/logout"); login(client, "u-rodolfo")                                    # gerente: todos
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 60, "OTRO-doc-0": 10}).status_code == 200


# ─── kanban: cambios parciales ───────────────────────────────────────────────

def test_developer_can_move_task_but_not_create_or_edit(client):
    login(client, "u-juan"); assert put(client, "timia_kanban_tasks", [TASK]).status_code == 200
    client.post("/api/auth/logout"); login(client, "u-santiago")
    assert put(client, "timia_kanban_tasks", [{**TASK, "status": "in-progress"}]).status_code == 200
    r = put(client, "timia_kanban_tasks", [{**TASK, "status": "in-progress", "title": "otro"}])
    assert r.status_code == 403 and "status" in r.json()["detail"]
    assert put(client, "timia_kanban_tasks", [{**TASK, "status": "in-progress"}, {**TASK, "id": "kt-2"}]).status_code == 403


def test_developer_can_attach_links(client):
    """Un developer documenta su trabajo (PR, evidencia) sin poder editar la tarea."""
    login(client, "u-juan"); put(client, "timia_kanban_tasks", [TASK])
    client.post("/api/auth/logout"); login(client, "u-santiago")

    con_link = {**TASK, "links": [{"id": "l1", "title": "PR", "url": "https://github.com/x/y/pull/1"}]}
    assert put(client, "timia_kanban_tasks", [con_link]).status_code == 200
    # y quitarlo
    assert put(client, "timia_kanban_tasks", [{**con_link, "links": []}]).status_code == 200
    # pero el enlace no es una puerta trasera para editar lo demás
    r = put(client, "timia_kanban_tasks", [{**con_link, "endDate": "2027-01-01"}])
    assert r.status_code == 403
    # ni para crear tareas
    assert put(client, "timia_kanban_tasks", [con_link, {**TASK, "id": "kt-9"}]).status_code == 403


def test_tech_lead_can_create_task(client):
    login(client, "u-amilkar")
    assert put(client, "timia_kanban_tasks", [TASK]).status_code == 200


# ─── TR: propio vs cualquiera ────────────────────────────────────────────────

def test_developer_loads_only_own_tr(client):
    login(client, "u-santiago")
    e = {"id": "tr-x1", "userId": "u-santiago", "userName": "S", "date": "2026-09-13", "featureId": "DECIBCUMPL-727", "phase": "Pruebas", "hours": 8, "source": "manual", "createdAt": "x"}
    assert put(client, "timia_tr_entries", [e]).status_code == 200
    r = put(client, "timia_tr_entries", [e, {**e, "id": "tr-x2", "userId": "u-amilkar"}])
    assert r.status_code == 403 and "propios" in r.json()["detail"]


def test_tech_lead_loads_any_tr(client):
    login(client, "u-amilkar")
    e = {"id": "tr-x3", "userId": "u-santiago", "userName": "S", "date": "2026-09-13", "featureId": "DECIBCUMPL-727", "phase": "Pruebas", "hours": 8, "source": "manual", "createdAt": "x"}
    assert put(client, "timia_tr_entries", [e]).status_code == 200


# ─── matriz editable y aplicada al instante ──────────────────────────────────

def test_account_manager_edits_matrix_and_server_applies_it(client):
    login(client, "u-juan"); put(client, "timia_kanban_tasks", [TASK]); client.post("/api/auth/logout")
    login(client, "u-rodolfo")
    matrix = client.get("/api/permissions").json()["matrix"]
    matrix["developer"] = [p for p in matrix["developer"] if p != "tasks.update_status"]
    assert put(client, "timia_role_permissions", matrix).status_code == 200
    client.post("/api/auth/logout"); login(client, "u-santiago")
    assert put(client, "timia_kanban_tasks", [{**TASK, "status": "done"}]).status_code == 403
    hack = {**matrix, "developer": matrix["developer"] + ["team.manage"]}
    assert put(client, "timia_role_permissions", hack).status_code == 403


def test_account_manager_always_has_everything(client):
    login(client, "u-rodolfo")
    assert put(client, "timia_role_permissions", {"account_manager": []}).status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["user"]["role"] == "account_manager" and "team.manage" in me["permissions"]


def test_legacy_roles_normalized(client):
    login(client, "u-rodolfo")
    users = get(client, "timia_admin_users"); users[-1]["role"] = "tech_ref"
    assert put(client, "timia_admin_users", users).status_code == 200
    client.post("/api/auth/logout"); login(client, users[-1]["id"])
    assert client.get("/api/auth/me").json()["user"]["role"] == "tech_lead"


def test_pilot_project_seeded(client):
    login(client, "u-amilkar")
    me = client.get("/api/auth/me").json()
    assert me["user"]["role"] == "tech_lead" and "MIGBD" in me["user"]["projectIds"]
    projs = get(client, "timia_admin_projects")
    assert len(projs) == 1 and projs[0]["id"] == "MIGBD" and projs[0]["sda"] == "SDATOOL-54364"
    cfg = get(client, "timia_plan_configs")["MIGBD"]
    assert cfg["startDate"] == "2026-02-18" and len(cfg["entregables"]) == 9


# ─── rol por proyecto ─────────────────────────────────────────────────────────

def test_role_override_per_project(client):
    """Amilkar es líder técnico base; si el gerente lo marca developer en MIGBD, en MIGBD pierde plan.edit_progress."""
    login(client, "u-rodolfo")
    assert put(client, "timia_project_roles", {"u-amilkar:MIGBD": "developer"}).status_code == 200
    client.post("/api/auth/logout"); login(client, "u-amilkar")
    r = put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 40})
    assert r.status_code == 403 and "MIGBD" in r.json()["detail"]
    issues = get(client, "timia_plan_issues") or []
    issues.append({"id": "is-ov", "planKey": "MIGBD", "type": "bloqueante", "title": "t", "startDate": "2026-09-13", "createdBy": "x", "createdAt": "x"})
    assert put(client, "timia_plan_issues", issues).status_code == 200          # dev sí reporta bloqueantes
    client.post("/api/auth/logout"); login(client, "u-rodolfo")
    assert put(client, "timia_project_roles", {}).status_code == 200
    client.post("/api/auth/logout"); login(client, "u-amilkar")
    assert put(client, "timia_plan_pcts", {"MIGBD-documentacion-y-0": 40}).status_code == 200


def test_developer_has_no_plan_view(client):
    login(client, "u-santiago")
    me = client.get("/api/auth/me").json()
    assert "plan.view" not in me["permissions"] and "plan.manage_issues" in me["permissions"]


# ─── platform_admin: administra la herramienta, sin rango operativo ──────────
# Administra usuarios, accesos, permisos y configuración de cualquier proyecto,
# pero DENTRO de un proyecto vale el rol que tenga asignado allí. Sin override,
# opera como developer. Es lo que lo distingue de account_manager.

def _matrix():
    from app.permissions import DEFAULT_ROLE_PERMISSIONS
    return dict(DEFAULT_ROLE_PERMISSIONS)


def test_platform_admin_administra_la_herramienta():
    from app.permissions import has
    m = _matrix()
    for perm in ("team.manage", "roles.manage", "config.manage", "projects.manage", "audit.view"):
        assert has(m, "platform_admin", perm), perm


def test_platform_admin_no_tiene_permisos_operativos():
    from app.permissions import has
    m = _matrix()
    for perm in ("plan.edit_progress", "estimaciones.edit", "tasks.manage", "tr.load_any"):
        assert not has(m, "platform_admin", perm), perm


def test_platform_admin_sin_override_opera_como_developer():
    """Sin rol asignado en el proyecto no puede tocar el avance del plan."""
    from app.permissions import check_write
    motivo = check_write(
        "timia_plan_pcts", {"MIGBD__gob__0": 0}, {"MIGBD__gob__0": 50},
        role="platform_admin", user_id="u-amilkar", project_ids=["MIGBD"],
        matrix=_matrix(), project_roles={},
    )
    assert motivo is not None


def test_platform_admin_con_override_usa_ese_rol():
    """Con tech_lead asignado en MIGBD sí puede marcar avance allí."""
    from app.permissions import check_write
    motivo = check_write(
        "timia_plan_pcts", {"MIGBD__gob__0": 0}, {"MIGBD__gob__0": 50},
        role="platform_admin", user_id="u-amilkar", project_ids=["MIGBD"],
        matrix=_matrix(), project_roles={"u-amilkar:MIGBD": "tech_lead"},
    )
    assert motivo is None


def test_account_manager_ignora_los_overrides():
    """El gerente de cuenta manda igual aunque se le baje el rol en un proyecto."""
    from app.permissions import check_write
    motivo = check_write(
        "timia_plan_pcts", {"MIGBD__gob__0": 0}, {"MIGBD__gob__0": 50},
        role="account_manager", user_id="u-rodolfo", project_ids=["MIGBD"],
        matrix=_matrix(), project_roles={"u-rodolfo:MIGBD": "developer"},
    )
    assert motivo is None


# ─── Roles personalizados ────────────────────────────────────────────────────
# Se crean desde la app combinando permisos que ya existen. Nunca inventan
# permisos, así que no pueden habilitar nada que el código no controle.

CUSTOM = [
    {"id": "auditor", "name": "Auditor", "permissions": ["plan.view", "audit.view", "analytics.view"]},
    {"id": "pm", "name": "Intento de pisar un rol de fábrica", "permissions": []},
    {"id": "roto", "name": "Permisos inventados", "permissions": ["no.existe", "plan.view"]},
    {"id": "nombre con espacios", "name": "Id inválido", "permissions": ["plan.view"]},
    "basura",
]


def test_rol_personalizado_entra_en_la_matriz():
    from app.permissions import effective_matrix
    m = effective_matrix(None, CUSTOM)
    assert m["auditor"] == ["plan.view", "audit.view", "analytics.view"]


def test_rol_personalizado_no_puede_pisar_uno_de_fabrica():
    from app.permissions import effective_matrix, DEFAULT_ROLE_PERMISSIONS
    m = effective_matrix(None, CUSTOM)
    assert m["pm"] == DEFAULT_ROLE_PERMISSIONS["pm"]


def test_rol_personalizado_descarta_permisos_inventados():
    from app.permissions import effective_matrix
    m = effective_matrix(None, CUSTOM)
    assert m["roto"] == ["plan.view"]


def test_ids_invalidos_y_basura_se_ignoran():
    from app.permissions import custom_roles
    ids = set(custom_roles(CUSTOM))
    assert "nombre con espacios" not in ids and ids == {"auditor", "roto"}


def test_rol_desconocido_cae_a_developer():
    """Si se borra un rol, sus usuarios quedan con el de menos permisos, no sueltos."""
    from app.permissions import normalize_role
    assert normalize_role("auditor") == "developer"                    # sin catálogo
    assert normalize_role("auditor", {"auditor"}) == "auditor"          # con catálogo
    assert normalize_role("inventado", {"auditor"}) == "developer"


def test_rol_personalizado_se_respeta_al_escribir():
    from app.permissions import check_write, effective_matrix
    m = effective_matrix(None, CUSTOM)
    # 'auditor' tiene plan.view pero no plan.edit_progress
    motivo = check_write(
        "timia_plan_pcts", {"MIGBD__gob__0": 0}, {"MIGBD__gob__0": 50},
        role="auditor", user_id="u-x", project_ids=["MIGBD"], matrix=m, project_roles={},
    )
    assert motivo is not None


# ─── Matriz guardada vs permisos nuevos ──────────────────────────────────────
# Un permiso añadido al catálogo después de que alguien guardara la matriz desde
# Roles y permisos nacía apagado para todos, sin ninguna señal. Así se perdió
# tasks.link: la matriz de producción tenía los 5 roles con listas explícitas.

from app.permissions import effective_matrix, catalogo_guardado, DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, check_write


def _guardada_sin(perm: str) -> dict:
    """Una matriz como la de producción: listas explícitas, sin el permiso nuevo."""
    return {rol: [p for p in perms if p != perm]
            for rol, perms in DEFAULT_ROLE_PERMISSIONS.items()}


def test_un_permiso_nuevo_llega_a_los_roles_que_lo_tienen_por_defecto():
    m = effective_matrix(_guardada_sin("tasks.link"))
    assert "tasks.link" in m["developer"]
    assert "tasks.link" in m["tech_lead"]


def test_lo_que_el_admin_quito_sigue_quitado():
    guardada = _guardada_sin("tasks.link")
    guardada["_catalog"] = list(PERMISSIONS)            # el catálogo ya incluía tasks.link
    m = effective_matrix(guardada)
    assert "tasks.link" not in m["developer"], "si existía al guardar, se respeta que lo quitaran"
    assert "tasks.link" not in m["tech_lead"]


def test_el_catalog_no_se_cuela_como_rol():
    m = effective_matrix({"_catalog": list(PERMISSIONS), "developer": ["tasks.view"]})
    assert "_catalog" not in m
    assert m["developer"] == ["tasks.view"]


def test_matriz_vieja_usa_el_catalogo_heredado():
    """Sin "_catalog" no se adivina: se usa la foto del catálogo anterior."""
    from app.permissions import CATALOGO_HEREDADO
    assert catalogo_guardado({"developer": ["tasks.view"]}) == set(CATALOGO_HEREDADO)
    assert "tasks.link" not in CATALOGO_HEREDADO, "tasks.link es el permiso nuevo"
    assert "tasks.comment" in CATALOGO_HEREDADO, "los viejos sí están"


def test_sin_matriz_guardada_mandan_los_defaults():
    m = effective_matrix(None)
    assert m["developer"] == DEFAULT_ROLE_PERMISSIONS["developer"]


def test_quitar_un_permiso_viejo_se_respeta():
    """Lo que ya existía y el admin quitó no vuelve."""
    guardada = _guardada_sin("tasks.comment")          # tasks.comment es viejo: está en otros roles
    m = effective_matrix(guardada)
    assert "tasks.comment" not in m["developer"]


# ─── fábrica ─────────────────────────────────────────────────────────────────
# El estatus de la fábrica lo lleva su dueño. Ni el líder técnico ni el dev lo
# tocan por su rol: hay que concedérselo a mano desde Admin → Permisos.

OBJETO = {"id": "fab-x", "proyecto": "SDATOOL-99999 PRUEBA", "objetoInsumo": "t_prueba",
          "objeto": "", "responsable": "David Huaman", "contactoBanco": "", "periodicidad": "",
          "estado": "Por iniciar", "comentarios": "", "fechaRecepcion": "2026-10-21", "pasos": {}}


def test_lider_y_dev_no_editan_la_fabrica(client):
    for uid in ("u-amilkar", "u-santiago"):
        client.post("/api/auth/logout"); login(client, uid)
        r = put(client, "timia_fabrica_objetos", [OBJETO])
        assert r.status_code == 403 and "fabrica.edit" in r.json()["detail"]


def test_el_catalogo_de_pasos_pide_el_mismo_permiso(client):
    login(client, "u-santiago")
    r = put(client, "timia_fabrica_pasos", [{"id": "x", "label": "X", "fase": "Gobierno"}])
    assert r.status_code == 403 and "fabrica.edit" in r.json()["detail"]


def test_el_gerente_si_edita_la_fabrica(client):
    login(client, "u-rodolfo")
    assert put(client, "timia_fabrica_objetos", [OBJETO]).status_code == 200
    assert put(client, "timia_fabrica_pasos",
               [{"id": "x", "label": "X", "fase": "Gobierno"}]).status_code == 200


def test_los_proyectos_de_fabrica_no_son_los_de_la_plataforma(client):
    """Dar de alta un proyecto en la fábrica no toca timia_projects."""
    login(client, "u-rodolfo")
    antes = get(client, "timia_projects")
    assert put(client, "timia_fabrica_proyectos",
               [{"id": "SDATOOL-60001 SDM3", "nombre": "Prueba"}]).status_code == 200
    assert get(client, "timia_projects") == antes


def test_el_dev_no_registra_proyectos_de_fabrica(client):
    login(client, "u-santiago")
    r = put(client, "timia_fabrica_proyectos", [{"id": "X", "nombre": "X"}])
    assert r.status_code == 403 and "fabrica.edit" in r.json()["detail"]


# ─── Proyectos con guion en el id (REPORTE-RE) ────────────────────────────────
#
# Partir la key por el separador daba 'REPORTE' y la escritura se rechazaba a
# quien no tuviera projects.view_all: el gerente de cuenta movía los % y un
# líder técnico del proyecto, no.

def test_resuelve_proyecto_con_guion_en_el_id():
    from app.permissions import project_of_object_key as pok
    conocidos = ["MIGBD", "FICO", "REPORTE", "REPORTE-RE"]
    assert pok("REPORTE-RE-documentacion-3", conocidos) == "REPORTE-RE"
    assert pok("REPORTE-doc-1", conocidos) == "REPORTE"          # el corto sigue resolviendo
    assert pok("REPORTE-RE::v2-doc-1", conocidos) == "REPORTE-RE"
    assert pok("REPORTE-RE__doc__1__et", conocidos) == "REPORTE-RE"
    assert pok("MIGBD-documentaci-n--3", conocidos) == "MIGBD"
    assert pok("FICO::input-ent-2", conocidos) == "FICO"
    # Sin la lista, el comportamiento de antes: se parte por el separador.
    assert pok("REPORTE-RE-doc-3") == "REPORTE"
    assert pok("MIGBD-doc-3") == "MIGBD"


def test_tech_lead_mueve_pct_de_proyecto_con_guion(client):
    # El gerente de cuenta crea el proyecto y se lo asigna a la líder técnica.
    login(client, "u-rodolfo")
    proyectos = get(client, "timia_admin_projects") or []
    proyectos.append({"id": "REPORTE-RE", "name": "Reporte RE", "active": True})
    assert put(client, "timia_admin_projects", proyectos).status_code == 200
    usuarios = get(client, "timia_admin_users") or []
    for u in usuarios:
        if u["id"] == "u-juliana":
            u["projectIds"] = list(u.get("projectIds", [])) + ["REPORTE-RE"]
    assert put(client, "timia_admin_users", usuarios).status_code == 200

    # Ella mueve el % a mano y marca una etapa: las dos escrituras pasan.
    login(client, "u-juliana")
    pcts = get(client, "timia_plan_pcts") or {}
    pcts["REPORTE-RE-entregable-1"] = 40
    assert put(client, "timia_plan_pcts", pcts).status_code == 200

    etapas = get(client, "timia_etapa_states") or {}
    etapas["REPORTE-RE__entregable__1__spark-1"] = True
    assert put(client, "timia_etapa_states", etapas).status_code == 200


def test_sin_el_proyecto_sigue_rechazando(client):
    """La corrección no abre la mano: quien no tiene el proyecto sigue fuera."""
    login(client, "u-rodolfo")
    proyectos = get(client, "timia_admin_projects") or []
    proyectos.append({"id": "REPORTE-RE", "name": "Reporte RE", "active": True})
    assert put(client, "timia_admin_projects", proyectos).status_code == 200

    login(client, "u-amilkar")                      # tech_lead, pero sin REPORTE-RE
    pcts = get(client, "timia_plan_pcts") or {}
    pcts["REPORTE-RE-entregable-1"] = 40
    r = put(client, "timia_plan_pcts", pcts)
    assert r.status_code == 403 and "REPORTE-RE" in r.json()["detail"]


# ─── Renombrar un proyecto sin ser administrador ─────────────────────────────
# El lápiz pedía projects.manage, que abre el Panel Admin entero: un líder
# técnico no podía cambiarle el nombre ni a su propio proyecto. Ahora el
# renombrado tiene permiso propio y alcance de proyecto.

_PROYS = [{"id": "MIGBD", "name": "Migración BD", "color": "#111"},
          {"id": "FICO",  "name": "FICO",         "color": "#222"}]


def _con(nombre_de, **kw):
    """La misma lista con el nombre de un proyecto cambiado."""
    return [{**p, "name": nombre_de[p["id"]]} if p["id"] in nombre_de else p for p in _PROYS]


def _check(nuevo, **kw):
    base = dict(role="tech_lead", user_id="u1", project_ids=["MIGBD"],
                matrix=DEFAULT_ROLE_PERMISSIONS, project_roles={})
    base.update(kw)
    return check_write("timia_admin_projects", _PROYS, nuevo, **base)


def test_tech_lead_renombra_su_proyecto():
    assert _check(_con({"MIGBD": "Migración de BD"})) is None


def test_tech_lead_no_renombra_un_proyecto_ajeno():
    assert _check(_con({"FICO": "FICO II"})) is not None


def test_tech_lead_no_cambia_otro_campo():
    otro = [{**p, "color": "#999"} if p["id"] == "MIGBD" else p for p in _PROYS]
    assert _check(otro) is not None


def test_tech_lead_no_crea_ni_borra_proyectos():
    assert _check(_PROYS + [{"id": "NUEVO", "name": "Nuevo"}]) is not None
    assert _check([p for p in _PROYS if p["id"] != "MIGBD"]) is not None


def test_developer_no_renombra_nada():
    assert _check(_con({"MIGBD": "Otro"}), role="developer") is not None


def test_pm_sigue_pudiendo_todo():
    assert _check(_PROYS + [{"id": "NUEVO", "name": "Nuevo"}], role="pm") is None


def test_rol_por_proyecto_manda_sobre_el_base():
    # Developer de base, pero tech_lead asignado en MIGBD: puede renombrarlo.
    assert _check(_con({"MIGBD": "Migración de BD"}), role="developer",
                  project_roles={"u1:MIGBD": "tech_lead"}) is None


# ── Proyectos T&M ───────────────────────────────────────────────────────────
# Lo que se quiere comprobar: un rol de T&M entra a su módulo y a nada más, y
# el resto de la plataforma le sigue estando cerrado aunque comparta colección.

def _matriz():
    return effective_matrix(None)


def test_tym_developer_no_tiene_nada_fuera_de_tym():
    m = _matriz()
    assert has(m, "tym_developer", "tym.access")
    for perm in ("plan.view", "plan.edit_progress", "estimaciones.edit", "inventario.view",
                 "tr.view", "tasks.manage", "fabrica.view", "bitacora.view", "projects.manage"):
        assert not has(m, "tym_developer", perm), perm


def test_tym_lead_reasigna_y_borra_pero_sigue_sin_el_plan():
    m = _matriz()
    for perm in ("tym.access", "tym.assign", "tym.work.view_all", "tym.items.delete_any"):
        assert has(m, "tym_lead", perm), perm
    assert not has(m, "tym_lead", "plan.edit_progress")
    assert not has(m, "tym_lead", "estimaciones.edit")


def test_el_seguimiento_tym_se_escribe_con_tym_access():
    m = _matriz()
    antes = {"P1": {"projectId": "P1", "bloques": [], "tareas": [], "historial": {}}}
    despues = {"P1": {"projectId": "P1", "bloques": ["b"], "tareas": [], "historial": {}}}
    assert check_write("timia_tym_planes", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P1"}, tym_projects={"P1"}) is None


def test_en_un_proyecto_tym_el_plan_se_escribe_con_tym_access():
    m = _matriz()
    antes = {"P1": {"projectId": "P1", "entregables": []}}
    despues = {"P1": {"projectId": "P1", "entregables": [{"id": "e1", "label": "Nuevo"}]}}
    # Dentro del proyecto T&M sí, porque manda tym.access…
    assert check_write("timia_plan_configs", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P1"}, tym_projects={"P1"}) is None
    # …y en un proyecto que no es T&M vuelve a pedir estimaciones.edit.
    assert check_write("timia_plan_configs", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P1"}, tym_projects=set()) is not None


def test_el_tablero_de_un_proyecto_tym_no_pide_tasks_manage():
    m = _matriz()
    antes = []
    despues = [{"id": "tym:P1:etapa:x", "projectId": "P1", "title": "Etapa", "status": "backlog"}]
    assert check_write("timia_kanban_tasks", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P1"}, tym_projects={"P1"}) is None
    # Fuera de un proyecto T&M, crear una tarea sigue pidiendo tasks.manage.
    assert check_write("timia_kanban_tasks", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P1"}, tym_projects=set()) is not None


def test_un_rol_tym_no_entra_a_un_proyecto_que_no_tiene_asignado():
    m = _matriz()
    antes = {"P9": {"projectId": "P9", "bloques": [], "tareas": [], "historial": {}}}
    despues = {"P9": {"projectId": "P9", "bloques": ["b"], "tareas": [], "historial": {}}}
    assert check_write("timia_tym_planes", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, known_projects={"P9"}, tym_projects={"P9"}) is not None


# ── El líder T&M monta sus propios frentes ──────────────────────────────────

def test_el_lider_tym_crea_frentes_pero_solo_de_su_tipo():
    m = _matriz()
    antes = [{"id": "P1", "name": "Uno", "tipo": "tym", "active": True}]
    nuevo_tym = antes + [{"id": "P2", "name": "Dos", "tipo": "tym", "active": True}]
    assert check_write("timia_admin_projects", antes, nuevo_tym, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is None
    # Un proyecto cerrado no: ese pide projects.manage.
    nuevo_cerrado = antes + [{"id": "P3", "name": "Tres", "tipo": "cerrado", "active": True}]
    assert check_write("timia_admin_projects", antes, nuevo_cerrado, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is not None
    # Y un proyecto sin tipo tampoco: sin `tipo` es cerrado, así estaban todos.
    nuevo_sin_tipo = antes + [{"id": "P4", "name": "Cuatro", "active": True}]
    assert check_write("timia_admin_projects", antes, nuevo_sin_tipo, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is not None


def test_el_lider_tym_no_edita_ni_archiva_proyectos_ajenos():
    m = _matriz()
    antes = [{"id": "P1", "name": "Uno", "tipo": "tym", "active": True}]
    despues = [{"id": "P1", "name": "Uno", "tipo": "tym", "active": False}]
    assert check_write("timia_admin_projects", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is not None


def test_el_lider_tym_reparte_su_equipo():
    m = _matriz()
    antes = [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": []}]
    despues = [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": ["P1"]}]
    assert check_write("timia_admin_users", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is None


def test_el_lider_tym_no_mete_gente_en_proyectos_que_no_son_suyos():
    m = _matriz()
    antes = [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": []}]
    # MIGBD no es T&M: ni de lejos.
    assert check_write("timia_admin_users", antes,
                       [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": ["MIGBD"]}],
                       role="tym_lead", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1"}) is not None
    # P9 es T&M pero no es suyo.
    assert check_write("timia_admin_users", antes,
                       [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": ["P9"]}],
                       role="tym_lead", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1", "P9"}) is not None


def test_el_lider_tym_no_toca_el_rol_ni_da_de_alta_a_nadie():
    m = _matriz()
    antes = [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": ["P1"]}]
    subir_rol = [{"id": "u2", "name": "Dos", "role": "account_manager", "projectIds": ["P1"]}]
    assert check_write("timia_admin_users", antes, subir_rol, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is not None
    alta = antes + [{"id": "u3", "name": "Tres", "role": "tym_developer", "projectIds": ["P1"]}]
    assert check_write("timia_admin_users", antes, alta, role="tym_lead", user_id="u1",
                       project_ids=["P1"], matrix=m, tym_projects={"P1"}) is not None


def test_el_lider_tym_se_suma_al_frente_que_acaba_de_crear():
    m = _matriz()
    antes = [{"id": "u1", "name": "Uno", "role": "tym_lead", "projectIds": []}]
    despues = [{"id": "u1", "name": "Uno", "role": "tym_lead", "projectIds": ["P2"]}]
    # Todavía no pertenece a P2, pero lo creó él.
    assert check_write("timia_admin_users", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m, tym_projects={"P2"}, tym_owned={"P2"}) is None
    # Sin haberlo creado, no.
    assert check_write("timia_admin_users", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m, tym_projects={"P2"}) is not None


def test_el_desarrollador_tym_no_crea_ni_reparte():
    m = _matriz()
    antes = [{"id": "P1", "name": "Uno", "tipo": "tym", "active": True}]
    assert check_write("timia_admin_projects", antes,
                       antes + [{"id": "P2", "name": "Dos", "tipo": "tym", "active": True}],
                       role="tym_developer", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1"}) is not None
    u_antes = [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": []}]
    assert check_write("timia_admin_users", u_antes,
                       [{"id": "u2", "name": "Dos", "role": "tym_developer", "projectIds": ["P1"]}],
                       role="tym_developer", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1"}) is not None


def test_el_referente_tecnico_monta_frentes_tym_pero_no_proyectos_cerrados():
    m = _matriz()
    assert has(m, "tech_lead", "tym.projects.create")
    assert has(m, "tech_lead", "tym.team.assign")
    assert not has(m, "tech_lead", "projects.create")
    antes = [{"id": "P1", "name": "Uno", "tipo": "tym", "active": True}]
    assert check_write("timia_admin_projects", antes,
                       antes + [{"id": "P2", "name": "Dos", "tipo": "tym", "active": True}],
                       role="tech_lead", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1"}) is None
    assert check_write("timia_admin_projects", antes,
                       antes + [{"id": "P3", "name": "Tres", "tipo": "cerrado", "active": True}],
                       role="tech_lead", user_id="u1", project_ids=["P1"], matrix=m,
                       tym_projects={"P1"}) is not None


def test_el_creador_del_frente_puede_trabajar_en_el_antes_de_pertenecer():
    m = _matriz()
    antes = {"P2": {"projectId": "P2", "bloques": [], "tareas": [], "historial": {}}}
    despues = {"P2": {"projectId": "P2", "bloques": ["b"], "tareas": [], "historial": {}}}
    # Lo acaba de crear: todavía no figura en sus projectIds.
    assert check_write("timia_tym_planes", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m, known_projects={"P2"},
                       tym_projects={"P2"}, tym_owned={"P2"}) is None
    # Un frente T&M que no creó él y al que no pertenece sigue cerrado.
    assert check_write("timia_tym_planes", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m, known_projects={"P2"},
                       tym_projects={"P2"}) is not None


# ── Los roles T&M se gestionan aparte ───────────────────────────────────────

def _matriz_guardada():
    return {"tym_lead": ["tym.access", "tym.assign"], "tym_developer": ["tym.access"],
            "developer": ["tasks.view"], "_catalog": ["tasks.view", "tym.access", "tym.assign"]}


def test_el_lider_tym_edita_los_roles_de_su_modulo():
    m = _matriz()
    antes = _matriz_guardada()
    despues = {**antes, "tym_developer": ["tym.access", "tym.assign"]}
    assert check_write("timia_role_permissions", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is None


def test_el_lider_tym_no_le_cuela_un_permiso_de_fuera_a_un_rol_tym():
    m = _matriz()
    antes = _matriz_guardada()
    despues = {**antes, "tym_lead": ["tym.access", "projects.manage"]}
    assert check_write("timia_role_permissions", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is not None


def test_el_lider_tym_no_toca_los_roles_de_siempre():
    m = _matriz()
    antes = _matriz_guardada()
    despues = {**antes, "developer": ["tasks.view", "projects.manage"]}
    assert check_write("timia_role_permissions", antes, despues, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is not None


def test_el_lider_tym_amplia_el_catalogo_pero_solo_con_permisos_tym():
    m = _matriz()
    antes = _matriz_guardada()
    # Añadir un permiso T&M al catálogo guardado: necesario para que quitar uno
    # de un rol T&M se mantenga en lugar de volver al defecto.
    ok = {**antes, "_catalog": antes["_catalog"] + ["tym.team.assign"]}
    assert check_write("timia_role_permissions", antes, ok, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is None
    # Meter uno ajeno, no.
    mal = {**antes, "_catalog": antes["_catalog"] + ["projects.manage"]}
    assert check_write("timia_role_permissions", antes, mal, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is not None
    # Y quitar del catálogo tampoco: cambiaría cómo resuelven otros roles.
    quitar = {**antes, "_catalog": ["tasks.view"]}
    assert check_write("timia_role_permissions", antes, quitar, role="tym_lead", user_id="u1",
                       project_ids=[], matrix=m) is not None


def test_el_desarrollador_tym_no_edita_roles():
    m = _matriz()
    antes = _matriz_guardada()
    despues = {**antes, "tym_developer": ["tym.access", "tym.assign"]}
    assert check_write("timia_role_permissions", antes, despues, role="tym_developer", user_id="u1",
                       project_ids=[], matrix=m) is not None
