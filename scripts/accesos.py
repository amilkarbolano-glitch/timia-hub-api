#!/usr/bin/env python3
"""Lee el rastro de accesos directamente de la base.

La aplicación no lo enseña en ninguna pantalla y no hay endpoint que lo sirva:
esto es lo único que lo lee, y exige las credenciales de Mongo. Quien no las
tenga no puede consultarlo, que es justo lo que se quería.

    python scripts/accesos.py                     # resumen por cuenta
    python scripts/accesos.py --cuenta u-minota   # todo lo de una cuenta
    python scripts/accesos.py --ip 190.85.1.7     # todo lo de una IP
    python scripts/accesos.py --sesiones          # entradas y salidas
    python scripts/accesos.py --crudo --limite 50 # las últimas peticiones

Variables: MONGO_URL, MONGO_DB, y MONGO_USER / MONGO_PASSWORD si aplica. Las
mismas que usa la API, así que con el .env del contenedor basta.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from motor.motor_asyncio import AsyncIOMotorClient      # noqa: E402

COLECCION = "_accesos"


def conectar():
    url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    usuario, clave = os.environ.get("MONGO_USER"), os.environ.get("MONGO_PASSWORD")
    creds = {"username": usuario, "password": clave} if usuario and clave else {}
    cliente = AsyncIOMotorClient(url, serverSelectionTimeoutMS=8000, **creds)
    return cliente[os.environ.get("MONGO_DB", "timia_hub")][COLECCION]


def corto(texto: str, n: int) -> str:
    texto = texto or ""
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def navegador(ua: str) -> str:
    """Lo justo para distinguir un navegador de otro de un vistazo."""
    for marca in ("Edg/", "OPR/", "Chrome/", "Firefox/", "Safari/", "curl/", "python-requests"):
        if marca in ua:
            return marca.rstrip("/")
    return corto(ua, 18) or "—"


async def resumen(col, desde: str | None, limite: int) -> None:
    """Una línea por cuenta: cuándo entró por última vez, desde dónde y cuánto hizo."""
    filtro = {"tipo": "peticion"}
    if desde:
        filtro["at"] = {"$gte": desde}
    por_cuenta: dict[str, dict] = defaultdict(lambda: {"n": 0, "ips": set(), "uas": set(),
                                                       "sesiones": set(), "ultimo": "", "correo": ""})
    async for d in col.find(filtro, {"_id": 0}).sort("at", -1):
        quien = d.get("actorId") or "(sin sesión)"
        c = por_cuenta[quien]
        c["n"] += 1
        if d.get("ip"):
            c["ips"].add(d["ip"])
        if d.get("ua"):
            c["uas"].add(navegador(d["ua"]))
        if d.get("sesion"):
            c["sesiones"].add(d["sesion"])
        c["ultimo"] = c["ultimo"] or d.get("at", "")
        c["correo"] = c["correo"] or d.get("actorEmail", "")

    if not por_cuenta:
        print("Sin accesos registrados en ese rango.")
        return

    print(f"{'CUENTA':<18} {'CORREO':<30} {'ÚLTIMO ACCESO':<22} {'PET.':>6} {'SES.':>5}  IPS")
    print("-" * 118)
    for quien, c in sorted(por_cuenta.items(), key=lambda kv: kv[1]["ultimo"], reverse=True):
        ips = ", ".join(sorted(c["ips"])[:4]) + (" …" if len(c["ips"]) > 4 else "")
        print(f"{corto(quien, 17):<18} {corto(c['correo'], 29):<30} {c['ultimo'][:19]:<22} "
              f"{c['n']:>6} {len(c['sesiones']):>5}  {ips}")
        if len(c["ips"]) > 1 or len(c["sesiones"]) > 1:
            print(f"{'':<18} {'':<30} navegadores: {', '.join(sorted(c['uas'])) or '—'}")
    print()
    print("Varias IPs o varias sesiones no significan nada por sí solas: una red móvil")
    print("cambia de IP sola. Lo que vale mirar es una IP que no encaje con el resto.")


async def crudo(col, filtro: dict, limite: int) -> None:
    docs = await col.find(filtro, {"_id": 0}).sort("at", -1).to_list(length=limite)
    if not docs:
        print("Sin registros para ese filtro.")
        return
    for d in docs:
        if d.get("tipo") == "sesion":
            marca = "✗" if d.get("resultado") == "denegado" else "·"
            print(f"{d['at'][:19]}  {marca} {d.get('evento', ''):<7} {corto(d.get('email') or d.get('actorId', ''), 28):<29} "
                  f"{d.get('proveedor', ''):<9} {d.get('ip', ''):<16} {d.get('motivo', '')}")
        else:
            print(f"{d['at'][:19]}  {d.get('estado', ''):<4} {d.get('metodo', ''):<6} {corto(d.get('ruta', ''), 38):<39} "
                  f"{corto(d.get('actorId') or '(sin sesión)', 16):<17} {d.get('ip', ''):<16} "
                  f"{d.get('sesion', ''):<17} {navegador(d.get('ua', ''))}")


async def principal() -> None:
    p = argparse.ArgumentParser(description="Rastro de accesos de Timia Hub")
    p.add_argument("--cuenta", default="", help="id de la cuenta (ej. u-amilkar)")
    p.add_argument("--ip", default="", help="una IP concreta")
    p.add_argument("--sesion", default="", help="una huella de sesión")
    p.add_argument("--desde", default="", help="fecha ISO desde la que mirar (ej. 2026-12-01)")
    p.add_argument("--sesiones", action="store_true", help="solo entradas y salidas")
    p.add_argument("--fallos", action="store_true", help="solo lo que fue rechazado")
    p.add_argument("--crudo", action="store_true", help="registro a registro, sin agrupar")
    p.add_argument("--limite", type=int, default=200)
    a = p.parse_args()

    col = conectar()
    filtro: dict = {}
    if a.cuenta:
        filtro["actorId"] = a.cuenta
    if a.ip:
        filtro["ip"] = a.ip
    if a.sesion:
        filtro["sesion"] = a.sesion
    if a.sesiones:
        filtro["tipo"] = "sesion"
    if a.fallos:
        filtro["$or"] = [{"resultado": "denegado"}, {"estado": {"$gte": 400}}]
    if a.desde:
        filtro["at"] = {"$gte": a.desde}

    if a.crudo or filtro:
        await crudo(col, filtro, a.limite)
    else:
        await resumen(col, a.desde or None, a.limite)


if __name__ == "__main__":
    asyncio.run(principal())
