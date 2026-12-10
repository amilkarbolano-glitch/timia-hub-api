"""Estado del front: una key `timia_*` por colección. Requiere sesión (o API key de servicio)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from .. import audit, db
from ..permissions import (CUSTOM_ROLES_KEY, DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, ROLE_LABELS,
                           check_write, custom_roles, effective_matrix, filter_state, has, normalize_role,
                           reinyectar_oculto, visible_key)
from ..security import Principal, current_principal, require_role

router = APIRouter(prefix="/api", tags=["state"])


class PutBody(BaseModel):
    value: Any


def valid_key(key: str) -> str:
    if not db.is_valid_key(key):
        raise HTTPException(status_code=400, detail="key inválida (debe empezar por timia_)")
    return key


async def contexto_lectura(p: Principal) -> dict[str, Any]:
    """Con qué identidad se filtra la lectura de este usuario.

    El rol y los proyectos salen de la base, no del token: una sesión abierta
    hace ocho horas no puede seguir leyendo con los privilegios que tenía
    cuando se emitió. Es la misma política que ya aplica `put_key`."""
    user = await db.find_user_by_id(p.id)
    if not user:
        raise HTTPException(status_code=401, detail="Sesión inválida")
    matrix = await current_matrix()
    proyectos = await db.read_key("timia_admin_projects") or []
    known = {x["id"] for x in proyectos
             if isinstance(x, dict) and isinstance(x.get("id"), str)} if isinstance(proyectos, list) else set()
    known |= {x for x in user.get("projectIds", []) if isinstance(x, str)}
    # Quien montó un frente T&M pertenece a él aunque todavía no figure en su
    # lista de proyectos: si no, no vería lo que acaba de crear.
    propios = {x["id"] for x in proyectos
               if isinstance(x, dict) and isinstance(x.get("id"), str)
               and x.get("tipo") == "tym" and x.get("createdBy") == p.id} \
        if isinstance(proyectos, list) else set()
    return {
        "role": normalize_role(user.get("role"), set(matrix)),
        "user_id": p.id,
        "project_ids": list(user.get("projectIds", [])),
        "matrix": matrix,
        "known_projects": known,
        "tym_owned": propios,
    }


def origen(request: Request) -> str:
    """La IP de quien pide. Detrás de CloudFront/ALB la real va en el encabezado."""
    reenviada = request.headers.get("x-forwarded-for", "")
    return (reenviada.split(",")[0].strip() if reenviada else "") or (request.client.host if request.client else "")


async def anotar(request: Request, p: Principal, accion: str, *, key: str | None = None,
                 resultado: str = "ok", motivo: str = "") -> None:
    """Anota el acceso con los datos del actor. Nunca interrumpe la petición."""
    user = {}
    if p.kind == "user":
        try:
            user = await db.find_user_by_id(p.id) or {}
        except Exception:                        # noqa: BLE001 — la bitácora no manda
            user = {}
    await audit.registrar(accion=accion, actor_id=p.id, actor_email=str(user.get("email", "")),
                          actor_role=str(user.get("role", "") or p.role), key=key,
                          resultado=resultado, motivo=motivo, ip=origen(request))


@router.get("/state")
async def get_state(request: Request, p: Principal = Depends(current_principal)):
    data = {k: await db.read_key(k) for k in await db.list_keys()}
    await anotar(request, p, audit.LECTURA_ESTADO)
    if p.kind != "user":
        return data                                   # servicio con API key: sin recorte
    return filter_state(data, **await contexto_lectura(p))


@router.get("/state/{key}")
async def get_key(key: str, request: Request, p: Principal = Depends(current_principal)):
    v = await db.read_key(valid_key(key))
    if v is None:
        raise HTTPException(status_code=404, detail="key no encontrada")
    if p.kind != "user":
        await anotar(request, p, audit.LECTURA_KEY, key=key)
        return v
    filtrado = filter_state({key: v}, **await contexto_lectura(p))
    if key not in filtrado:
        await anotar(request, p, audit.LECTURA_KEY, key=key, resultado="denegado",
                     motivo="Sin acceso a esta colección")
        raise HTTPException(status_code=403, detail="No tienes acceso a esta colección")
    await anotar(request, p, audit.LECTURA_KEY, key=key)
    return filtrado[key]


async def current_matrix() -> dict[str, list[str]]:
    return effective_matrix(await db.read_key("timia_role_permissions"),
                            await db.read_key(CUSTOM_ROLES_KEY))


@router.get("/permissions")
async def permissions(p: Principal = Depends(current_principal)):
    """Catálogo de permisos + matriz vigente por rol (para el front)."""
    stored_custom = await db.read_key(CUSTOM_ROLES_KEY)
    labels = dict(ROLE_LABELS)
    for r in (stored_custom if isinstance(stored_custom, list) else []):
        if isinstance(r, dict) and r.get("id") in custom_roles(stored_custom):
            labels[r["id"]] = str(r.get("name") or r["id"])
    return {"permissions": [{"id": k, "module": m, "label": l} for k, (m, l) in PERMISSIONS.items()],
            "roles": labels, "defaults": DEFAULT_ROLE_PERMISSIONS, "matrix": await current_matrix(),
            "custom": stored_custom if isinstance(stored_custom, list) else []}


@router.put("/state/{key}")
@router.post("/state/{key}")          # alias para navigator.sendBeacon
async def put_key(key: str, body: PutBody, request: Request, p: Principal = Depends(current_principal)):
    valid_key(key)
    valor = body.value
    if p.kind == "user":
        user = await db.find_user_by_id(p.id)
        if not user:
            raise HTTPException(status_code=401, detail="Sesión inválida")
        old = await db.read_key(key)
        # Desde que la lectura va acotada, lo que manda el front es solo su
        # parte de la colección: lo que no pudo ver se repone antes de juzgar
        # el cambio, para que un recorte de lectura no borre datos ajenos.
        valor = reinyectar_oculto(key, old, valor, **await contexto_lectura(p))
        project_roles = await db.read_key("timia_project_roles") or {}
        matrix = await current_matrix()
        # Los ids de proyecto que existen: hacen falta para leer bien las keys de
        # un proyecto cuyo id lleva un guion (REPORTE-RE). Se suman los del
        # usuario porque un plan puede existir antes de que su proyecto esté en
        # el catálogo.
        proyectos = await db.read_key("timia_admin_projects") or []
        known = {x["id"] for x in proyectos if isinstance(x, dict) and isinstance(x.get("id"), str)} if isinstance(proyectos, list) else set()
        known |= {x for x in user.get("projectIds", []) if isinstance(x, str)}
        # Los proyectos T&M: dentro de ellos el plan y el tablero se escriben con
        # tym.access, no con los permisos del plan clásico (ver TYM_SHARED_KEYS).
        tym = {x["id"] for x in proyectos
               if isinstance(x, dict) and isinstance(x.get("id"), str) and x.get("tipo") == "tym"} \
            if isinstance(proyectos, list) else set()
        # Los que creó este mismo usuario: puede sumarse a ellos y repartir su
        # equipo aunque todavía no figuren en su propia lista de proyectos.
        propios = {x["id"] for x in proyectos
                   if isinstance(x, dict) and x.get("id") in tym and x.get("createdBy") == p.id} \
            if isinstance(proyectos, list) else set()
        reason = check_write(key, old, valor, role=normalize_role(user.get("role"), set(matrix)), user_id=p.id,
                             project_ids=list(user.get("projectIds", [])), matrix=matrix,
                             project_roles=project_roles if isinstance(project_roles, dict) else None,
                             known_projects=known, tym_projects=tym, tym_owned=propios)
        if reason:
            await anotar(request, p, audit.ESCRITURA, key=key, resultado="denegado", motivo=reason)
            raise HTTPException(status_code=403, detail=reason)
    await db.write_key(key, valor, by=p.id)
    await anotar(request, p, audit.ESCRITURA, key=key)
    return {"key": key, "updatedAt": db.now_iso()}


@router.delete("/state/{key}")
async def delete_key(key: str, request: Request, p: Principal = Depends(require_role("account_manager", "pm"))):
    await db.delete_key(valid_key(key))
    await anotar(request, p, audit.BORRADO, key=key)
    return {"key": key, "deleted": True}


@router.get("/keys")
async def keys(p: Principal = Depends(current_principal)):
    """Metadatos por colección: cuándo cambió cada una y quién la tocó.

    El front lo consulta cada pocos segundos para enterarse de lo que cambió
    sin traerse los datos: son unas decenas de documentos diminutos frente a
    la base entera. De ahí sale la reactividad.

    Va acotado por las mismas reglas que la lectura: si una colección no se te
    puede servir, su nombre y su `updatedBy` tampoco. No se anota en la
    bitácora —es una consulta de sincronización, no un acceso a datos— y su
    ruta está fuera del rastro, o cada pocos segundos por persona lo llenaría
    de ruido y enterraría lo que importa.
    """
    meta = await db.list_meta()
    if p.kind != "user":
        return meta
    ctx = await contexto_lectura(p)
    todos = has(ctx["matrix"], ctx["role"], "projects.view_all")
    visibles = {x for x in ctx["project_ids"] if isinstance(x, str)} | set(ctx["tym_owned"])
    return [m for m in meta
            if visible_key(str(m.get("_id", "")), role=ctx["role"], matrix=ctx["matrix"],
                           visibles=visibles, todos=todos, known=set(ctx["known_projects"]))]


@router.post("/seed")
async def seed(force: bool = Query(default=False), p: Principal = Depends(require_role("account_manager", "pm"))):
    return await db.seed_from_file(force)


@router.get("/audit")
async def leer_auditoria(request: Request,
                         limite: int = Query(200, ge=1, le=1000),
                         actor: str = Query(""),
                         accion: str = Query(""),
                         desde: str = Query(""),
                         hasta: str = Query(""),
                         p: Principal = Depends(current_principal)):
    """La bitácora de accesos. Pide el permiso `audit.view`.

    Consultar la bitácora también se anota: quién mira quién es exactamente la
    clase de pregunta que esta pantalla tiene que poder responder sobre sí
    misma."""
    if p.kind == "user":
        matrix = await current_matrix()
        user = await db.find_user_by_id(p.id)
        if not user:
            raise HTTPException(status_code=401, detail="Sesión inválida")
        rol = normalize_role(user.get("role"), set(matrix))
        if "audit.view" not in matrix.get(rol, []):
            await anotar(request, p, audit.LECTURA_KEY, key="_auditoria",
                         resultado="denegado", motivo="Requiere el permiso 'audit.view'")
            raise HTTPException(status_code=403, detail="Requiere el permiso 'audit.view'")
    await anotar(request, p, audit.LECTURA_KEY, key="_auditoria")
    return await audit.consultar(limite=limite, actor_id=actor, accion=accion, desde=desde, hasta=hasta)
