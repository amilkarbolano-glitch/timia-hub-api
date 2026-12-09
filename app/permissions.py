"""
Roles y permisos de Timia Hub — fuente de verdad del servidor.

· PERMISSIONS: catálogo de permisos (id → módulo, etiqueta).
· DEFAULT_ROLE_PERMISSIONS: matriz por rol. El PM puede ajustarla desde el front
  (Herramientas › Roles y permisos); se guarda en la key `timia_role_permissions`
  y el servidor la usa en cada petición (con estos defaults como base).
· KEY_RULES: qué permiso exige escribir cada colección `timia_*` y con qué alcance:
    - 'global'  : basta el permiso
    - 'project' : además, cada ítem creado/modificado/eliminado debe pertenecer a un
                  proyecto del usuario (salvo que tenga projects.view_all)
    - 'own'     : cada ítem creado/modificado/eliminado debe ser del propio usuario
                  (userId == yo), salvo que tenga el permiso "any" alternativo
"""
from __future__ import annotations

from typing import Any, Iterable

# tym_lead y tym_developer solo existen para el módulo de proyectos T&M: no
# llevan ningún permiso del resto de la plataforma, así que quien los tenga
# entra, ve su módulo y nada más.
ROLES = ("platform_admin", "account_manager", "pm", "tech_lead", "developer",
         "tym_lead", "tym_developer")

ROLE_LABELS = {
    "platform_admin": "Administrador de la plataforma",
    "account_manager": "Gerente de cuenta",
    "pm": "Project Manager",
    "tech_lead": "Líder / Referente técnico",
    "developer": "Desarrollador",
    "tym_lead": "Líder T&M",
    "tym_developer": "Desarrollador T&M",
}
# Roles antiguos → nuevos (migración de usuarios guardados)
LEGACY_ROLES = {"project_lead": "tech_lead", "tech_ref": "tech_lead"}


def normalize_role(role: str | None, known: set[str] | None = None) -> str:
    """Rol válido. `known` agrega los roles personalizados que existan en la base;
    sin él solo se aceptan los de fábrica. Un rol desconocido cae a developer, que
    es el de menos permisos: si alguien borra un rol, sus usuarios no quedan sueltos."""
    r = LEGACY_ROLES.get(role or "", role or "developer")
    if r in ROLES:
        return r
    return r if known and r in known else "developer"


# Roles creados desde la app (Herramientas › Roles y permisos). Se guardan en
# `timia_custom_roles` como {id, name, description, color, permissions[]} y solo
# pueden usar permisos del catálogo: no se inventan permisos nuevos, únicamente se
# combinan los existentes. Por eso agregar un rol no puede romper nada.
CUSTOM_ROLES_KEY = "timia_custom_roles"


def custom_roles(stored: Any) -> dict[str, list[str]]:
    """{id: permisos} de los roles personalizados válidos, ignorando basura."""
    out: dict[str, list[str]] = {}
    if not isinstance(stored, list):
        return out
    for r in stored:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id", "")).strip()
        # no puede pisar un rol de fábrica ni llamarse raro
        if not rid or rid in ROLES or not rid.replace("_", "").replace("-", "").isalnum():
            continue
        perms = r.get("permissions")
        out[rid] = [p for p in perms if p in PERMISSIONS] if isinstance(perms, list) else []
    return out

# id → (módulo, etiqueta)
PERMISSIONS: dict[str, tuple[str, str]] = {
    # Proyectos y equipo
    "projects.view_all":   ("Proyectos", "Ver todos los proyectos (no solo los asignados)"),
    "projects.create":     ("Proyectos", "Crear proyectos (wizard) y plantillas"),
    "projects.manage":     ("Proyectos", "Administrar proyectos (Panel Admin)"),
    "projects.rename":     ("Proyectos", "Renombrar un proyecto propio"),
    "team.manage":         ("Equipo",    "Gestionar usuarios y su asignación a proyectos"),
    "roles.manage":        ("Equipo",    "Editar la matriz de roles y permisos"),
    "config.manage":       ("Equipo",    "Configurar ANS, festivos y parámetros"),
    # Proyectos T&M
    "tym.access":          ("Proyectos T&M", "Acceder al módulo T&M"),
    "tym.assign":          ("Proyectos T&M", "Reasignar entregables, actividades y etapas"),
    "tym.work.view_all":   ("Proyectos T&M", "Ver el trabajo y los datos de cualquier integrante"),
    "tym.items.delete_any":("Proyectos T&M", "Eliminar entregables, actividades y etapas ajenos"),
    "tym.projects.create": ("Proyectos T&M", "Crear proyectos T&M (solo de ese tipo)"),
    "tym.team.assign":     ("Proyectos T&M", "Añadir y quitar personas ya registradas de sus proyectos T&M"),
    "tym.roles.manage":    ("Proyectos T&M", "Editar los permisos de los roles T&M"),
    # Plan de trabajo
    "plan.view":           ("Plan de trabajo", "Ver el plan de trabajo"),
    "plan.edit_progress":  ("Plan de trabajo", "Marcar etapas, % de avance, asignados y Jira de actividades"),
    "plan.manage_issues":  ("Plan de trabajo", "Registrar y resolver alertas y bloqueantes"),
    "plan.export":         ("Plan de trabajo", "Exportar/imprimir el plan"),
    # Estimaciones
    "estimaciones.view":   ("Estimaciones", "Ver estimaciones"),
    "estimaciones.edit":   ("Estimaciones", "Editar estimaciones y cronogramas"),
    "estimaciones.generate": ("Estimaciones", "Generar el plan de trabajo desde la estimación"),
    # Tablero
    "tasks.view":          ("Tablero", "Ver el tablero de tareas"),
    "tasks.manage":        ("Tablero", "Crear, editar y eliminar tareas"),
    "tasks.update_status": ("Tablero", "Mover tareas de estado"),
    "tasks.assign":        ("Tablero", "Asignar tareas"),
    "tasks.comment":       ("Tablero", "Comentar tareas"),
    "tasks.link":          ("Tablero", "Adjuntar enlaces a una tarea"),
    "fabrica.view":        ("Recursos", "Ver el estatus de la f\u00e1brica"),
    "fabrica.edit":        ("Recursos", "Actualizar el estatus de la f\u00e1brica"),
    # Tareas (cambios funcionales)
    "bitacora.view":       ("Tareas · cambios funcionales", "Ver cambios funcionales"),
    "bitacora.write":      ("Tareas · cambios funcionales", "Registrar cambios funcionales"),
    # Circuitos BBVA
    "circuitos.view":      ("Circuitos BBVA", "Ver circuitos"),
    "circuitos.edit":      ("Circuitos BBVA", "Mover y editar circuitos"),
    # Recursos
    "inventario.view":     ("Recursos", "Ver inventario"),
    "inventario.edit":     ("Recursos", "Agregar y editar objetos del inventario"),
    "inventario.configure":("Recursos", "Configurar columnas/etapas del inventario y borrar"),
    "links.edit":          ("Recursos", "Agregar y borrar links"),
    "imputaciones.edit":   ("Recursos", "Editar imputaciones Jira"),
    # Activity Report
    "tr.view":             ("Activity Report", "Ver cumplimiento del TR"),
    "tr.load_own":         ("Activity Report", "Cargar mi propio TR"),
    "tr.load_any":         ("Activity Report", "Cargar el TR de cualquier persona"),
    "tr.manage_features":  ("Activity Report", "Definir features y horas por fase"),
    # Dirección
    "analytics.view":      ("Dirección", "Dashboard ejecutivo"),
    "bank_status.view":    ("Dirección", "Estado con el banco"),
    "standup.generate":    ("Dirección", "Generar standup"),
    "audit.view":          ("Dirección", "Ver auditoría"),
}

ALL = list(PERMISSIONS.keys())

# Permisos de administración de la herramienta. No otorgan rango dentro de un proyecto.
ADMIN_PERMISSIONS = [
    "projects.view_all", "projects.create", "projects.manage",
    "team.manage", "roles.manage", "config.manage", "audit.view",
]
DEFAULT_ROLE_PERMISSIONS: dict[str, list[str]] = {
    # Gerente de cuenta: todo, sobre todos los proyectos del cliente (números globales, dirección)
    # Administra la herramienta; dentro de un proyecto vale su rol de project_roles.
    "platform_admin": ADMIN_PERMISSIONS,
    "account_manager": ALL,
    # PM: todo sobre sus proyectos (no ve los de otros PM salvo projects.view_all)
    "pm": [p for p in ALL if p not in ("projects.view_all",)],
    # Líder / Referente técnico: apoya al PM — plan, estimaciones, alertas, inventario, TR del equipo
    "tech_lead": [
        "tym.access", "tym.assign", "tym.work.view_all", "tym.items.delete_any",
        # No crea proyectos cerrados —eso sigue siendo del PM— pero sí monta sus
        # frentes T&M y reparte su equipo: un frente T&M es ligero y lo lleva
        # quien está en el día a día.
        "tym.projects.create", "tym.team.assign", "tym.roles.manage",
        "plan.view", "plan.edit_progress", "plan.manage_issues", "plan.export",
        "estimaciones.view", "estimaciones.edit",
        "tasks.view", "tasks.manage", "tasks.update_status", "tasks.assign", "tasks.comment", "tasks.link",
        "bitacora.view", "bitacora.write", "circuitos.view", "circuitos.edit",
        "inventario.view", "inventario.edit", "inventario.configure", "links.edit", "imputaciones.edit",
        # fabrica.view s\u00ed; fabrica.edit NO: el estatus de la f\u00e1brica lo lleva su
        # due\u00f1o (hoy David) y se concede a mano desde Admin \u2192 Permisos.
        "fabrica.view",
        "tr.view", "tr.load_own", "tr.load_any", "tr.manage_features",
        "bank_status.view", "standup.generate",
        # Cambiar el nombre visible de su proyecto. El id no cambia, y crear,
        # archivar o tocar cualquier otro campo sigue pidiendo projects.manage.
        "projects.rename",
    ],
    # Desarrollador: ve lo suyo, mueve sus tareas, reporta bloqueantes, carga su TR
    "developer": [
        "tym.access",
        "plan.manage_issues",                        # reporta bloqueantes; no ve el plan de trabajo
        "tasks.view", "tasks.update_status", "tasks.comment", "tasks.link",
        "bitacora.view", "bitacora.write", "circuitos.view",
        "inventario.view", "inventario.edit", "fabrica.view",
        "tr.view", "tr.load_own",
    ],
    # Solo T&M. Sin plan, sin estimaciones, sin inventario, sin TR: nada del
    # resto de la plataforma. El líder además reasigna, ve el trabajo de todos
    # y puede borrar lo ajeno dentro de sus proyectos.
    "tym_lead": ["tym.access", "tym.assign", "tym.work.view_all", "tym.items.delete_any",
                 "tym.projects.create", "tym.team.assign", "tym.roles.manage"],
    "tym_developer": ["tym.access"],
}

# Colección → (permiso para escribir, alcance, opciones)
KEY_RULES: dict[str, dict[str, Any]] = {
    # Con tym.team.assign se puede mover a gente ya registrada dentro de los
    # proyectos T&M propios, y nada más: ni crear usuarios, ni borrarlos, ni
    # tocarles el rol, ni meterlos en un proyecto que no sea T&M y suyo.
    "timia_admin_users":      {"perm": "team.manage",       "scope": "global",
                               "tym_team": "tym.team.assign"},
    "timia_access_requests":  {"perm": "team.manage",       "scope": "global"},
    "timia_project_roles":    {"perm": "team.manage",       "scope": "global"},
    # Administrar proyectos es global, pero renombrar el propio no debería serlo:
    # pedir projects.manage para cambiar un nombre obligaba a regalar el Panel
    # Admin entero. Con projects.rename EN ESE proyecto se puede cambiar su
    # "name" y nada más; crear, borrar o tocar cualquier otro campo sigue
    # pidiendo projects.manage. `item_is_project` dice que aquí el id de cada
    # ítem ES el proyecto, porque estos registros no llevan projectId.
    "timia_admin_projects":   {"perm": "projects.manage",   "scope": "global",
                               "partial": {"projects.rename": ["name"]},
                               # Un líder T&M puede dar de alta frentes suyos, pero solo de
                               # tipo "tym" y solo creándolos: ni editar ni archivar los ajenos.
                               "tym_create": "tym.projects.create",
                               "item_is_project": True},
    # Los roles T&M se gestionan aparte: quien tenga tym.roles.manage puede
    # tocar esos dos roles y nada más, ni siquiera para darles un permiso que
    # no sea del módulo.
    "timia_role_permissions": {"perm": "roles.manage",      "scope": "global",
                               "tym_roles": "tym.roles.manage"},
    "timia_custom_roles":     {"perm": "roles.manage",      "scope": "global"},
    "timia_ans_config":       {"perm": "config.manage",     "scope": "global"},
    "timia_bbva_ans_config":  {"perm": "config.manage",     "scope": "global"},
    "timia_holidays":         {"perm": "config.manage",     "scope": "global"},
    "timia_plan_configs":     {"perm": "estimaciones.edit", "scope": "project"},
    "timia_plan_startdates":  {"perm": "estimaciones.edit", "scope": "project"},
    "timia_plan_pcts":        {"perm": "plan.edit_progress","scope": "project"},
    "timia_etapa_states":     {"perm": "plan.edit_progress","scope": "project"},
    "timia_activity_done_dates": {"perm": "plan.edit_progress","scope": "project"},
    "timia_activity_assignees":  {"perm": "plan.edit_progress","scope": "project"},
    "timia_activity_jiras":   {"perm": "plan.edit_progress","scope": "project"},
    "timia_plan_historial":   {"perm": "plan.edit_progress","scope": "project"},
    "timia_plan_issues":      {"perm": "plan.manage_issues","scope": "project"},
    # Ajustes del correo de status (código SDA, asunto del alcance, responsables).
    # Con plan.export: quien puede sacar el reporte puede escribir su cabecera.
    # Antes esto vivía en timia_admin_projects y exigía projects.manage, así que
    # a un líder técnico le rechazaba el cambio por teclear un nombre.
    "timia_correo_config":   {"perm": "plan.export",       "scope": "project"},
    # Proyectos abiertos (T&M): un plan por proyecto, con sus tareas y su avance.
    # No se parte en estructura y progreso como el plan de un proyecto cerrado,
    # porque en un T&M el propio equipo crea sus tareas: pedir estimaciones.edit
    # para añadir una dejaría fuera a quien hace el trabajo. Con
    # plan.edit_progress, quien mueve un porcentaje puede también crear la tarea.
    # El seguimiento T&M es del módulo T&M: pedirle plan.edit_progress obligaba
    # a darle a un desarrollador de T&M el permiso de mover el plan clásico.
    "timia_tym_planes":       {"perm": "tym.access",        "scope": "project"},
    "timia_kanban_tasks":     {"perm": "tasks.manage",      "scope": "project",
                               # sin tasks.manage, se permite cambiar solo estos campos de tareas existentes
                               "partial": {"tasks.update_status": ["status"], "tasks.comment": ["comments"],
                                           "tasks.assign": ["assigneeIds"], "tasks.link": ["links"]}},
    "timia_bitacora":         {"perm": "bitacora.write",    "scope": "project"},
    "timia_circuitos":        {"perm": "circuitos.edit",    "scope": "project"},
    "timia_inv_v2":           {"perm": "inventario.edit",   "scope": "project"},
    "timia_fabrica_objetos":  {"perm": "fabrica.edit",     "scope": "global"},
    # El catálogo de pasos es uno solo para toda la fábrica: cambiarlo afecta
    # el avance de los 55 objetos, así que pide el mismo permiso.
    "timia_fabrica_pasos":    {"perm": "fabrica.edit",     "scope": "global"},
    # Los proyectos de la f\u00e1brica son suyos, no los de la plataforma: dar de alta
    # uno aqu\u00ed no le crea nada al resto del equipo, as\u00ed que pide fabrica.edit y
    # no projects.create.
    "timia_fabrica_proyectos":{"perm": "fabrica.edit",     "scope": "global"},
    "timia_inv_transmision":  {"perm": "inventario.edit",   "scope": "project"},
    "timia_inv_datax":        {"perm": "inventario.edit",   "scope": "project"},
    "timia_datax_config":     {"perm": "inventario.edit",   "scope": "project"},
    "timia_inv_stages":       {"perm": "inventario.configure", "scope": "global"},
    "timia_links":            {"perm": "links.edit",        "scope": "project"},
    "timia_imputaciones":     {"perm": "imputaciones.edit", "scope": "project"},
    "timia_tr_features":      {"perm": "tr.manage_features","scope": "project"},
    "timia_tr_entries":       {"perm": "tr.load_any",       "scope": "own", "own_perm": "tr.load_own"},
    # Hilos de correo con el banco. Mismo permiso que las alertas y los
    # bloqueantes: es la misma clase de objeto —algo que frena tareas y hay
    # que reportar— y asi quien reporta un bloqueante puede registrar el hilo.
    # Sin esta regla, rule_for devuelve None y cualquier usuario con sesion
    # podria borrar los hilos de todo el equipo.
    "timia_mail_hilos":       {"perm": "plan.manage_issues", "scope": "project"},
}
# Keys con prefijo (notas del plan por cronograma)
PREFIX_RULES: list[tuple[str, dict[str, Any]]] = [
    ("timia_notes_", {"perm": "plan.edit_progress", "scope": "project"}),
]


# Colecciones que el módulo T&M comparte con el resto de la plataforma. Dentro
# de un proyecto de tipo T&M el permiso que manda es tym.access; fuera de él,
# la regla normal de la colección sigue intacta.
# Los dos roles que viven enteros dentro del módulo T&M.
TYM_ROLES: tuple[str, ...] = ("tym_lead", "tym_developer")

TYM_SHARED_KEYS: dict[str, str] = {
    "timia_plan_configs": "tym.access",
    "timia_kanban_tasks": "tym.access",
}


def rule_for(key: str) -> dict[str, Any] | None:
    if key in KEY_RULES:
        return KEY_RULES[key]
    for prefix, rule in PREFIX_RULES:
        if key.startswith(prefix):
            return rule
    return None


# Catálogo anterior a que la matriz empezara a anotar el suyo en "_catalog".
# Las matrices guardadas antes de eso no dicen qué permisos existían al guardarse;
# esta lista lo zanja sin adivinar. Es una foto fija: no se le añade nada nuevo.
CATALOGO_HEREDADO: frozenset[str] = frozenset({
    "projects.view_all", "projects.create", "projects.manage", "team.manage",
    "roles.manage", "config.manage", "plan.view", "plan.edit_progress",
    "plan.manage_issues", "plan.export", "estimaciones.view", "estimaciones.edit",
    "estimaciones.generate", "tasks.view", "tasks.manage", "tasks.update_status",
    "tasks.assign", "tasks.comment", "bitacora.view", "bitacora.write", "circuitos.view",
    "circuitos.edit", "inventario.view", "inventario.edit", "inventario.configure",
    "links.edit", "imputaciones.edit", "tr.view", "tr.load_own", "tr.load_any",
    "tr.manage_features", "analytics.view", "bank_status.view", "standup.generate",
    "audit.view"
})


def catalogo_guardado(stored: dict) -> set[str]:
    """Qué permisos existían cuando se guardó la matriz.

    Se anota en "_catalog" al guardar. Las matrices guardadas antes de que eso
    existiera se resuelven con CATALOGO_HEREDADO: deducirlo de la unión de los
    roles no sirve, porque un permiso que el administrador quitó de todos los
    roles se vería igual que uno que todavía no existía.
    """
    guardado = stored.get("_catalog")
    if isinstance(guardado, list) and guardado:
        return {p for p in guardado if isinstance(p, str)}
    return set(CATALOGO_HEREDADO)


def effective_matrix(stored: dict | None, custom: Any = None) -> dict[str, list[str]]:
    """Matriz vigente: defaults + roles personalizados + ajustes guardados.
    Solo entran permisos del catálogo; los roles desconocidos se descartan.

    Lo guardado manda, pero solo sobre los permisos que existían cuando se
    guardó. Antes mandaba sobre todo, así que un permiso nuevo nacía apagado
    para todo el mundo en cuanto alguien hubiera pulsado Guardar alguna vez en
    Roles y permisos — y sin ninguna señal de por qué. Pasó con tasks.link.
    """
    out = {r: list(p) for r, p in DEFAULT_ROLE_PERMISSIONS.items()}
    out.update(custom_roles(custom))
    if isinstance(stored, dict):
        conocidos = catalogo_guardado(stored)
        nuevos = {p for p in PERMISSIONS if p not in conocidos}
        for role, perms in stored.items():
            if role.startswith("_"):
                continue
            if (role in ROLES or role in out) and isinstance(perms, list):
                elegidos = [p for p in perms if p in PERMISSIONS]
                # los que aún no existían se resuelven con el default del rol
                heredados = [p for p in out.get(role, []) if p in nuevos and p not in elegidos]
                out[role] = elegidos + heredados
    out["account_manager"] = ALL   # el gerente de cuenta siempre tiene todo (evita bloquearse a sí mismo)
    return out


def has(matrix: dict[str, list[str]], role: str, perm: str) -> bool:
    return perm in matrix.get(role, [])


# ─── Alcance: a qué proyecto pertenece un ítem / una key de objeto ────────────

def project_of_item(item: Any) -> str | None:
    if not isinstance(item, dict):
        return None
    if isinstance(item.get("projectId"), str):
        return item["projectId"]
    if isinstance(item.get("planKey"), str):
        return item["planKey"].split("::")[0]
    return None


def project_of_object_key(k: str, known: Iterable[str] | None = None) -> str | None:
    """Keys de objetos: 'FICO::input' · 'FICO-doc-2' · 'FICO__doc__2__et' · 'FICO' → 'FICO'.

    Partir por el separador se equivoca en cuanto el id del proyecto lleva un
    guion, que es un id perfectamente válido: la key 'REPORTE-RE-doc-3' daba
    'REPORTE', un proyecto que no existe, y entonces la escritura se rechazaba
    con «No tienes acceso al proyecto REPORTE» a todo el que no tuviera
    'projects.view_all' —que se salta esa comprobación—. Resultado: el gerente
    de cuenta podía mover los % y un líder técnico del proyecto no.

    Con `known` (los ids de proyecto que existen) se resuelve por el prefijo
    más largo que coincida, así que 'REPORTE-RE' gana sobre 'REPORTE'.
    """
    if known:
        cands = [p for p in known
                 if isinstance(p, str) and p and (k == p or any(k.startswith(p + sep) for sep in ("::", "__", "-")))]
        if cands:
            return max(cands, key=len)
    for sep in ("::", "__", "-"):
        if sep in k:
            return k.split(sep)[0]
    return k or None


def changed_items(old: Any, new: Any) -> list[tuple[str, Any, Any]]:
    """Diferencias entre dos valores (arrays por id / objetos por key). Devuelve (id, antes, después)."""
    out: list[tuple[str, Any, Any]] = []
    if isinstance(old, list) or isinstance(new, list):
        def by_id(v):
            d = {}
            for i, it in enumerate(v or []):
                _id = it.get("id") if isinstance(it, dict) and it.get("id") is not None else f"#{i}"
                d[str(_id)] = it
            return d
        o, n = by_id(old if isinstance(old, list) else []), by_id(new if isinstance(new, list) else [])
        for k in set(o) | set(n):
            if o.get(k) != n.get(k):
                out.append((k, o.get(k), n.get(k)))
    elif isinstance(old, dict) or isinstance(new, dict):
        o, n = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
        for k in set(o) | set(n):
            if o.get(k) != n.get(k):
                out.append((str(k), o.get(k), n.get(k)))
    else:
        if old != new:
            out.append(("", old, new))
    return out


def check_write(key: str, old: Any, new: Any, *, role: str, user_id: str, project_ids: list[str], matrix: dict[str, list[str]],
                project_roles: dict[str, str] | None = None, known_projects: Iterable[str] | None = None,
                tym_projects: Iterable[str] | None = None,
                tym_owned: Iterable[str] | None = None) -> str | None:
    """Devuelve None si la escritura está permitida; si no, el motivo.
    `role` es el rol base; `project_roles` ("userId:projectId" → rol) da el rol efectivo por proyecto.
    `known_projects` son los ids de proyecto que existen, para leer bien las keys
    de los proyectos cuyo id lleva un guion (ver project_of_object_key).
    `tym_projects` son los de tipo T&M: dentro de ellos las colecciones
    compartidas se piden con tym.access (ver TYM_SHARED_KEYS).
    `tym_owned` son los proyectos T&M que creó este mismo usuario: puede sumarse
    a ellos aunque todavía no figuren en su lista de proyectos."""
    rule = rule_for(key)
    if rule is None:
        return None                                   # colecciones sin regla: cualquier usuario autenticado
    perm, scope = rule["perm"], rule["scope"]
    diffs = changed_items(old, new)
    if not diffs:
        return None
    all_projects = has(matrix, role, "projects.view_all")
    tym = set(tym_projects or ())
    # Lo que un líder T&M puede repartir: sus proyectos T&M, más los que acaba
    # de crear y a los que todavía no pertenece.
    propios = set(tym_owned or ()) & tym
    tym_suyos = (tym & set(project_ids)) | propios

    def role_in(project: str | None) -> str:
        # El gerente de cuenta manda en todos los proyectos: no se le aplican overrides.
        if role == "account_manager":
            return role
        if not project:
            return role
        r = project_roles.get(f"{user_id}:{project}") if project_roles else None
        if r:
            return normalize_role(r)
        # El administrador de la plataforma no tiene rango operativo: sin override
        # explícito entra al proyecto como developer.
        return "developer" if role == "platform_admin" else role

    # Alcance por proyecto: evaluar cada ítem con el rol efectivo en su proyecto
    if scope == "project":
        for _id, before, after in diffs:
            projs = {p for it in (before, after) if (p := project_of_item(it))}
            if not projs and isinstance(new, dict):
                p = project_of_object_key(_id, known_projects)
                if p:
                    projs.add(p)
            for proj in (projs or {None}):
                r = role_in(proj)
                perm_item = TYM_SHARED_KEYS.get(key, perm) if proj in tym else perm
                if not has(matrix, r, perm_item):
                    # cambios parciales permitidos (ej. kanban: solo status/comments)
                    partial = rule.get("partial", {})
                    allowed_fields: set[str] = set()
                    for pp, fields in partial.items():
                        if has(matrix, r, pp):
                            allowed_fields.update(fields)
                    if not allowed_fields:
                        return f"Requiere el permiso '{perm_item}'" + (f" en {proj}" if proj else "")
                    if before is None or after is None or not isinstance(before, dict) or not isinstance(after, dict):
                        return f"Crear o eliminar requiere el permiso '{perm_item}'" + (f" en {proj}" if proj else "")
                    changed = {f for f in set(before) | set(after) if before.get(f) != after.get(f)}
                    if not changed <= allowed_fields:
                        return f"Solo puedes cambiar {', '.join(sorted(allowed_fields))} (requiere '{perm_item}' para más)"
                # Quien montó el frente T&M pertenece a él por definición: a un
                # proyecto recién creado todavía no pertenece nadie, y sin esto su
                # propio creador no podría ni escribir la primera tarea.
                if proj and not all_projects and proj not in project_ids and proj not in propios:
                    return f"No tienes acceso al proyecto {proj}"
        return None

    full = has(matrix, role, perm)

    if scope == "global":
        if full:
            return None

        # Alta de proyectos T&M: crear, de tipo "tym", y nada más.
        crear = rule.get("tym_create")
        if crear and has(matrix, role, crear):
            pendientes = []
            for _id, before, after in diffs:
                if before is None and isinstance(after, dict) and after.get("tipo") == "tym":
                    continue                      # alta de un frente T&M: permitida
                pendientes.append((_id, before, after))
            if not pendientes:
                return None
            diffs = pendientes

        # Los roles del módulo T&M: solo esos dos, y solo con permisos tym.*.
        roles_tym = rule.get("tym_roles")
        if roles_tym and has(matrix, role, roles_tym):
            for _id, before, after in diffs:
                if _id in TYM_ROLES:
                    lista = after if isinstance(after, list) else []
                    fuera = [str(x) for x in lista if not (isinstance(x, str) and x.startswith("tym."))]
                    if fuera:
                        return ("Un rol T&M solo puede llevar permisos del módulo "
                                f"(sobra: {', '.join(sorted(fuera))})")
                    continue
                if _id == "_catalog":
                    # El catálogo guardado decide qué permiso sigue su defecto y
                    # cuál no: quitar de ahí cambiaría roles ajenos sin tocarlos.
                    antes = set(before) if isinstance(before, list) else set()
                    despues = set(after) if isinstance(after, list) else set()
                    if antes - despues:
                        return "No puedes quitar permisos del catálogo guardado"
                    ajenos = [str(x) for x in (despues - antes)
                              if not (isinstance(x, str) and x.startswith("tym."))]
                    if ajenos:
                        return f"Solo puedes añadir permisos T&M al catálogo (sobra: {', '.join(sorted(ajenos))})"
                    continue
                return f"Solo puedes cambiar los roles de T&M (intentaste cambiar '{_id}')"
            return None

        # Reparto de equipo en los proyectos T&M propios: solo projectIds, y solo
        # con ids de proyectos T&M a los que este usuario pertenece o que creó.
        equipo = rule.get("tym_team")
        if equipo and has(matrix, role, equipo):
            for _id, before, after in diffs:
                if not isinstance(before, dict) or not isinstance(after, dict):
                    return "Dar de alta o eliminar personas requiere el permiso 'team.manage'"
                cambiados = {f for f in set(before) | set(after) if before.get(f) != after.get(f)}
                if cambiados - {"projectIds"}:
                    return "Solo puedes cambiar a qué proyectos pertenece cada persona"
                movidos = set(before.get("projectIds") or []) ^ set(after.get("projectIds") or [])
                fuera = movidos - tym_suyos
                if fuera:
                    return f"Solo puedes mover personas entre tus proyectos T&M (sobra: {', '.join(sorted(fuera))})"
            return None

        # Sin el permiso global, todavía puede quedar un cambio parcial permitido
        # proyecto por proyecto (hoy: renombrar el propio).
        partial = rule.get("partial", {})
        if not partial or not rule.get("item_is_project"):
            return f"Requiere el permiso '{perm}'"
        for _id, before, after in diffs:
            proj = _id
            r = role_in(proj)
            allowed_fields: set[str] = set()
            for pp, fields in partial.items():
                if has(matrix, r, pp):
                    allowed_fields.update(fields)
            if not allowed_fields:
                return f"Requiere el permiso '{perm}'"
            if not isinstance(before, dict) or not isinstance(after, dict):
                return f"Crear o eliminar requiere el permiso '{perm}'"
            changed = {f for f in set(before) | set(after) if before.get(f) != after.get(f)}
            if not changed <= allowed_fields:
                return f"Solo puedes cambiar {', '.join(sorted(allowed_fields))} (requiere '{perm}' para más)"
            if not all_projects and proj not in project_ids:
                return f"No tienes acceso al proyecto {proj}"
        return None

    if scope == "own":
        any_ok = full
        own_ok = has(matrix, role, rule.get("own_perm", perm))
        if not any_ok and not own_ok:
            return f"Requiere el permiso '{perm}' o '{rule.get('own_perm')}'"
        if not any_ok:
            for _id, before, after in diffs:
                for it in (before, after):
                    if isinstance(it, dict) and it.get("userId") not in (None, user_id):
                        return "Solo puedes modificar tus propios registros"
        return None

    return None


# ─── Alcance de LECTURA ──────────────────────────────────────────────────────
#
# `GET /api/state` devolvía la base entera a cualquier sesión válida. Bastaba
# con tener cuenta —la que fuera— para bajarse los planes, la bitácora, las
# imputaciones y los hilos de correo de proyectos ajenos, y el front además lo
# deja todo escrito en el navegador. Las escrituras llevaban tiempo acotadas;
# las lecturas no.
#
# Se filtra con las mismas piezas que la escritura (`KEY_RULES`,
# `project_of_item`, `project_of_object_key`) para que no haya dos motores que
# puedan contradecirse: el día que uno aprenda algo, el otro lo sabe también.
#
# Dos criterios, a propósito conservadores:
#
#   · Una colección con `scope: "project"` se recorta a los proyectos visibles.
#     Si de un ítem no se puede deducir a qué proyecto pertenece, se conserva.
#     Ocultar por las dudas rompe pantallas sin avisar, y estas estructuras
#     llevan su proyecto encima salvo en datos muy viejos.
#   · `READ_RULES` marca lo que además exige un permiso para ser leído.
#
# Lo que NO se recorta y es deliberado: `timia_admin_users` sigue completo.
# Hace falta en todas partes para pintar nombres y avatares, y recortarle
# campos es la forma más rápida de romper media aplicación por un dato que
# dentro de la empresa ya es público.

READ_RULES: dict[str, str] = {
    # Solicitudes de acceso de otras personas: quién pidió entrar, con qué
    # correo y a qué. Solo quien administra el equipo.
    "timia_access_requests": "team.manage",
}

# Reportes de tiempo: con tr.load_any se ven todos; sin él, solo los propios.
# Es la misma regla que ya gobierna su escritura (scope "own").
TR_ENTRIES_KEY = "timia_tr_entries"


def _visible(proj: str | None, visibles: set[str], todos: bool) -> bool:
    """Un proyecto que no se puede deducir (None) se da por visible: ver el
    comentario de arriba sobre por qué no se oculta ante la duda."""
    return todos or proj is None or proj in visibles


def recortable(value: Any) -> bool:
    """Si una colección se puede recortar al leer.

    Solo si además se puede volver a componer al escribir: el front manda la
    colección entera en cada PUT, así que lo que se le oculte hay que saber
    reinyectarlo o lo borraría sin enterarse. Eso exige poder identificar cada
    ítem: por clave en un objeto, o por `id` en una lista. Una lista con ítems
    sin `id` solo se puede casar por posición, y ahí no hay forma segura: esa
    no se recorta."""
    if isinstance(value, dict):
        return True
    if isinstance(value, list):
        return all(isinstance(it, dict) and isinstance(it.get("id"), (str, int)) for it in value)
    return False


def _recortar_coleccion(value: Any, *, visibles: set[str], known: set[str],
                        por_id: bool = False) -> Any:
    """Recorta una colección a los proyectos visibles respetando su forma.

    `por_id` es para `timia_admin_projects`, donde cada ítem ES un proyecto y
    su id es el del proyecto (no lleva `projectId`)."""
    if not recortable(value):
        return value
    if isinstance(value, list):
        out = []
        for it in value:
            if por_id:
                proj = it.get("id") if isinstance(it, dict) else None
                proj = proj if isinstance(proj, str) else None
            else:
                proj = project_of_item(it)
            if _visible(proj, visibles, False):
                out.append(it)
        return out
    if isinstance(value, dict):
        out_d: dict[str, Any] = {}
        for k, v in value.items():
            proj = (str(k) if por_id else None) or project_of_item(v) or project_of_object_key(str(k), known)
            if _visible(proj, visibles, False):
                out_d[k] = v
        return out_d
    return value


def _solo_propios(value: Any, user_id: str) -> Any:
    """Deja únicamente los registros cuyo `userId` es el de quien pregunta."""
    if isinstance(value, list):
        return [it for it in value
                if not isinstance(it, dict) or it.get("userId") in (None, user_id)]
    if isinstance(value, dict):
        return {k: v for k, v in value.items()
                if not isinstance(v, dict) or v.get("userId") in (None, user_id)}
    return value


def visible_key(key: str, *, role: str, matrix: dict[str, list[str]],
                visibles: set[str], todos: bool, known: set[str]) -> bool:
    """Si esta key entera puede llegarle a este usuario.

    Las keys con prefijo (`timia_notes_FICO::doc`) llevan el proyecto en el
    propio nombre: no hay nada que recortar dentro, o se manda o no se manda."""
    perm = READ_RULES.get(key)
    if perm and not has(matrix, role, perm):
        return False
    for prefix, _rule in PREFIX_RULES:
        if key.startswith(prefix):
            return _visible(project_of_object_key(key[len(prefix):], known), visibles, todos)
    return True


def filter_state(data: dict[str, Any], *, role: str, user_id: str,
                 project_ids: Iterable[str], matrix: dict[str, list[str]],
                 known_projects: Iterable[str] | None = None,
                 tym_owned: Iterable[str] | None = None) -> dict[str, Any]:
    """El estado que le corresponde ver a este usuario.

    `tym_owned` son los frentes T&M que creó él: pertenece a ellos por
    definición, igual que para escribir, aunque todavía no figure en su lista
    de proyectos."""
    todos = has(matrix, role, "projects.view_all")
    visibles = {p for p in project_ids if isinstance(p, str)} | {p for p in (tym_owned or ()) if isinstance(p, str)}
    known = {p for p in (known_projects or ()) if isinstance(p, str)}

    out: dict[str, Any] = {}
    for key, value in data.items():
        if not visible_key(key, role=role, matrix=matrix, visibles=visibles, todos=todos, known=known):
            continue
        if key == TR_ENTRIES_KEY and not has(matrix, role, "tr.load_any"):
            out[key] = _solo_propios(value, user_id)
            continue
        if todos:
            out[key] = value
            continue
        rule = rule_for(key)
        if rule is None:
            out[key] = value
        elif rule.get("item_is_project"):
            out[key] = _recortar_coleccion(value, visibles=visibles, known=known, por_id=True)
        elif rule.get("scope") == "project":
            out[key] = _recortar_coleccion(value, visibles=visibles, known=known)
        else:
            out[key] = value
    return out


def reinyectar_oculto(key: str, old: Any, new: Any, **ctx: Any) -> Any:
    """Devuelve lo que el usuario mandó, con lo que no podía ver puesto de vuelta.

    El front manda la colección entera en cada PUT. Desde que la lectura se
    recorta, lo que mandó de vuelta es solo su parte: aplicarlo tal cual
    borraría del servidor los proyectos ajenos que nunca llegó a recibir. Aquí
    se recompone el conjunto —lo oculto tal como estaba, lo suyo como lo mandó—
    antes de que `check_write` juzgue el cambio. Así el recorte de lectura no
    puede convertirse en una pérdida de datos, y el usuario tampoco gana nada:
    lo que no vio, vuelve exactamente igual."""
    visto = filter_state({key: old}, **ctx).get(key)
    if visto is None or visto == old:
        return new                                   # no se le ocultó nada
    # Lo oculto manda sobre lo que llegó: si el usuario mandó un ítem que no
    # podía ver, vuelve como estaba. Así no hay duplicados, no se pierde nada y
    # un intento de tocar lo ajeno simplemente no tiene efecto.
    if isinstance(old, dict) and isinstance(new, dict):
        ocultos = {k: v for k, v in old.items() if k not in visto}
        return {**new, **ocultos}
    if isinstance(old, list) and isinstance(new, list) and recortable(old):
        vistos = {str(it.get("id")) for it in visto if isinstance(it, dict)}
        ocultos = [it for it in old
                   if isinstance(it, dict) and str(it.get("id")) not in vistos]
        ids_ocultos = {str(it.get("id")) for it in ocultos}
        suyos = [it for it in new
                 if not isinstance(it, dict) or str(it.get("id")) not in ids_ocultos]
        return ocultos + suyos
    return new
