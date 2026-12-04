from conftest import login


def test_health_and_config(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["keys"] > 15
    cfg = client.get("/api/auth/config").json()
    assert cfg["demo"] is True and cfg["google"] is False


def test_state_requires_session(client):
    assert client.get("/api/state").status_code == 401
    assert client.put("/api/state/timia_links", json={"value": []}).status_code == 401


def test_demo_login_me_logout(client):
    u = login(client, "u-santiago")
    assert u["role"] == "developer"
    me = client.get("/api/auth/me").json()
    assert me["user"]["id"] == "u-santiago" and "tasks.view" in me["permissions"] and "team.manage" not in me["permissions"]
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_demo_unknown_user(client):
    assert client.post("/api/auth/demo", json={"userId": "nadie"}).status_code == 404


def test_google_not_configured(client):
    r = client.post("/api/auth/google", json={"credential": "x"})
    assert r.status_code == 400


def test_demo_accounts_public(client):
    accs = client.get("/api/auth/demo-accounts").json()
    assert {a["id"] for a in accs} == {"u-amilkar", "u-rodolfo", "u-juan"}     # solo cuentas demo
    assert all("email" in a and "role" in a for a in accs)


def test_permissions_catalog(client):
    login(client, "u-rodolfo")
    p = client.get("/api/permissions").json()
    assert "matrix" in p and p["matrix"]["account_manager"] and "tasks.view" in p["matrix"]["developer"] and set(p["roles"]) == {"platform_admin", "account_manager", "pm", "tech_lead", "developer", "tym_lead", "tym_developer"}


def test_firebase_not_configured(client):
    r = client.post("/api/auth/firebase", json={"idToken": "x"})
    assert r.status_code == 400
    assert client.get("/api/auth/config").json()["firebase"] is None


def test_firebase_configured_disables_demo_and_rejects_bad_token(monkeypatch):
    import importlib, app.config as cfg
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "timia-hub"); monkeypatch.setenv("FIREBASE_API_KEY", "AIza-x"); monkeypatch.setenv("FIREBASE_APP_ID", "1:1:web:x")
    importlib.reload(cfg)
    assert cfg.settings.ALLOW_DEMO_LOGIN is False
    import app.routers.auth as auth_mod
    monkeypatch.setattr(auth_mod, "settings", cfg.settings)
    import app.db as dbmod, app.main as m, app.security as sec
    from mongomock_motor import AsyncMongoMockClient
    from fastapi.testclient import TestClient
    monkeypatch.setattr(dbmod, "AsyncIOMotorClient", lambda *a, **k: AsyncMongoMockClient()); sec._hits.clear()
    with TestClient(m.app) as c:
        conf = c.get("/api/auth/config").json()
        assert conf["firebase"]["projectId"] == "timia-hub" and conf["firebase"]["authDomain"] == "timia-hub.firebaseapp.com"
        assert c.post("/api/auth/firebase", json={"idToken": "invalido"}).status_code == 401
    monkeypatch.delenv("FIREBASE_PROJECT_ID"); monkeypatch.delenv("FIREBASE_API_KEY"); monkeypatch.delenv("FIREBASE_APP_ID"); importlib.reload(cfg); monkeypatch.setattr(auth_mod, "settings", cfg.settings)


def test_unregistered_domain_email_becomes_pending_request(client, monkeypatch):
    import asyncio, app.db as dbmod, app.routers.auth as auth_mod
    from fastapi import Response, HTTPException
    async def run():
        try:
            await auth_mod._login_with_email("nuevo@timia.ai", "firebase", Response(), name="Nuevo Dev")
        except HTTPException as e:
            assert e.status_code == 403 and e.detail["code"] == "pending_approval"
        reqs = await dbmod.read_key("timia_access_requests")
        assert reqs and reqs[0]["email"] == "nuevo@timia.ai" and reqs[0]["status"] == "pending" and reqs[0]["name"] == "Nuevo Dev"
        # segundo intento no duplica
        try:
            await auth_mod._login_with_email("nuevo@timia.ai", "firebase", Response())
        except HTTPException:
            pass
        reqs = await dbmod.read_key("timia_access_requests")
        assert len(reqs) == 1 and reqs[0]["attempts"] == 2
        # correo fuera del dominio: rechazado sin registrar
        auth_mod.settings.ALLOWED_EMAIL_DOMAINS = ["timia.ai"]
        try:
            await auth_mod._login_with_email("x@gmail.com", "firebase", Response())
        except HTTPException as e:
            assert e.status_code == 403 and "timia.ai" in str(e.detail)
        assert len(await dbmod.read_key("timia_access_requests")) == 1
    client.portal.call(run) if hasattr(client, "portal") else asyncio.get_event_loop().run_until_complete(run())


def test_only_team_manage_can_touch_requests(client):
    from conftest import login
    login(client, "u-santiago")
    assert client.put("/api/state/timia_access_requests", json={"value": [{"id": "ar-x", "email": "x@timia.ai", "status": "approved"}]}).status_code == 403
    client.post("/api/auth/logout"); login(client, "u-juan")
    assert client.put("/api/state/timia_access_requests", json={"value": [{"id": "ar-x", "email": "x@timia.ai", "status": "approved"}]}).status_code == 200


def test_bootstrap_admin_creates_first_user_only_once(client, monkeypatch):
    """Con la base vacía, el correo de BOOTSTRAP_ADMIN_EMAIL entra y queda como gerente de cuenta."""
    import asyncio, app.db as dbmod, app.routers.auth as auth_mod
    from fastapi import Response, HTTPException
    auth_mod.settings.BOOTSTRAP_ADMIN_EMAIL = "amilkar.bolano@timia.ai"
    auth_mod.settings.ALLOWED_EMAIL_DOMAINS = ["timia.ai"]

    async def run():
        await dbmod.write_key(dbmod.USERS_KEY, [])                      # base sin usuarios
        r = await auth_mod._login_with_email("amilkar.bolano@timia.ai", "firebase", Response(), name="Amilkar Bolaño")
        assert r["user"]["role"] == "account_manager" and r["user"]["email"] == "amilkar.bolano@timia.ai"
        assert await dbmod.count_users() == 1
        # otro correo del dominio ya NO se autocrea: queda pendiente de aprobación
        try:
            await auth_mod._login_with_email("otro@timia.ai", "firebase", Response())
            assert False, "debería requerir aprobación"
        except HTTPException as e:
            assert e.status_code == 403 and e.detail["code"] == "pending_approval"
        # y si el admin se desactiva, el bootstrap no lo revive (ya hay usuarios)
        users = await dbmod.read_key(dbmod.USERS_KEY)
        users[0]["active"] = False
        await dbmod.write_key(dbmod.USERS_KEY, users)
        try:
            await auth_mod._login_with_email("amilkar.bolano@timia.ai", "firebase", Response())
            assert False, "usuario inactivo no debe entrar"
        except HTTPException as e:
            assert e.status_code == 403

    asyncio.get_event_loop().run_until_complete(run())
    auth_mod.settings.BOOTSTRAP_ADMIN_EMAIL = ""
