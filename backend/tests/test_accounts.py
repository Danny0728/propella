import os
import subprocess
import sys
from pathlib import Path

import pytest

import auth
from conftest import PASSWORD
from routes import superadmin_routes


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def bearer(res):
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.mark.parametrize("secret", ["", "propella_secret_change_me"])
def test_refuses_to_start_without_a_real_jwt_secret(secret):
    res = subprocess.run(
        [sys.executable, "-c", "import auth"], cwd=Path(__file__).parents[1],
        env={**os.environ, "JWT_SECRET": secret}, capture_output=True, text=True,
    )
    assert res.returncode != 0 and "JWT_SECRET must be set" in res.stderr


# ---- Passwords -----------------------------------------------------------

def test_new_user_must_replace_random_temp_password(client, org):
    created = [
        org.call("admin", "POST", "/api/users", json={"email": f"n{i}@acme.com", "full_name": "N"}).json()
        for i in range(2)
    ]
    temp = created[0]["temp_password"]
    assert temp != created[1]["temp_password"]

    res = login(client, "n0@acme.com", temp)
    headers = bearer(res)
    assert res.json()["user"]["must_change_password"] is True
    assert client.get("/api/leads", headers=headers).status_code == 403
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    url = "/api/auth/profile/password"
    change = lambda new: client.put(url, headers=headers, json={"current_password": temp, "new_password": new})
    assert change(temp).status_code == 400
    assert change("short").status_code == 400
    assert change(auth.LEGACY_SHARED_PASSWORD).status_code == 400
    changed = change("my-new-password")
    assert changed.status_code == 200
    assert client.get("/api/leads", headers=bearer(changed)).status_code == 200


def test_reset_password_forces_change(client, org):
    temp = org.call("admin", "POST", f"/api/users/{org.uid('exec')}/reset-password").json()["temp_password"]
    assert login(client, "exec@acme.com").status_code == 401
    assert login(client, "exec@acme.com", temp).json()["user"]["must_change_password"] is True


def test_old_shared_password_is_refused(client, org):
    shared = auth.LEGACY_SHARED_PASSWORD
    org.db.users.update_many({}, {"$set": {"password_hash": auth.hash_password(shared)}})
    assert login(client, "exec@acme.com", shared).status_code == 403
    res = login(client, "admin@acme.com", shared)
    assert client.get("/api/leads", headers=bearer(res)).status_code == 403


def test_password_change_ends_other_sessions(client, org):
    intruder, owner = bearer(login(client, "admin@acme.com")), bearer(login(client, "admin@acme.com"))
    res = client.put("/api/auth/profile/password", headers=owner,
                     json={"current_password": PASSWORD, "new_password": "a-brand-new-one"})
    assert client.get("/api/users", headers=intruder).status_code == 401
    assert client.get("/api/users", headers=bearer(res)).status_code == 200
    assert client.get("/api/users", headers=bearer(login(client, "admin@acme.com", "a-brand-new-one"))).status_code == 200


def test_password_reset_ends_sessions(client, org):
    old = bearer(login(client, "exec@acme.com"))
    org.call("admin", "POST", f"/api/users/{org.uid('exec')}/reset-password")
    assert client.get("/api/auth/me", headers=old).status_code == 401


# ---- Orgs ----------------------------------------------------------------

def test_deactivated_org_is_locked_out(client, org, rival):
    org.db.organizations.update_one({"_id": "acme"}, {"$set": {"is_active": False}})
    assert login(client, "exec@acme.com").status_code == 403
    assert org.call("exec", "GET", "/api/leads").status_code == 401
    assert rival.call("exec", "GET", "/api/leads").status_code == 200


@pytest.fixture
def superadmin(client, db):
    db.users.insert_one({
        "_id": "root", "org_id": None, "email": "root@x.com", "role": "superadmin",
        "password_hash": "", "permissions": [], "is_active": True, "is_superadmin": True,
    })
    token = auth.create_token("root", None, "superadmin", [], True)
    return lambda method, url, **kw: client.request(
        method, url, headers={"Authorization": f"Bearer {token}"}, **kw)


ORG = {"name": "New Co", "billing_email": "b@new.com", "admin_email": "a@new.com"}


def test_invite_flow_survives_email_failure(client, superadmin, db, monkeypatch):
    def fail(*args):
        raise RuntimeError("email down")

    monkeypatch.setattr(superadmin_routes, "send_org_invite", fail)
    created = superadmin("POST", "/api/superadmin/orgs", json=ORG).json()
    assert created["invite_sent"] is False
    resend = f"/api/superadmin/orgs/{created['org_id']}/resend-invite"
    assert superadmin("POST", resend).status_code == 502

    sent = []
    monkeypatch.setattr(superadmin_routes, "send_org_invite", lambda *args: sent.append(args))
    assert superadmin("POST", resend).status_code == 200
    _, _, token, invite_id = sent[0]

    body = {"invitation_id": invite_id, "token": token, "full_name": "Ann", "password": "short"}
    assert client.post("/api/invite/complete", json=body).status_code == 400
    res = client.post("/api/invite/complete", json={**body, "password": PASSWORD})
    assert res.status_code == 200, res.text
    assert client.get("/api/users", headers=bearer(res)).status_code == 200
    assert superadmin("POST", resend).status_code == 400


def test_org_cannot_reuse_an_existing_account_email(superadmin, org):
    res = superadmin("POST", "/api/superadmin/orgs", json={**ORG, "admin_email": "exec@acme.com"})
    assert res.status_code == 400


# ---- User management -----------------------------------------------------

def test_role_change_swaps_defaults_and_keeps_extras(org):
    url = f"/api/users/{org.uid('manager')}"
    org.call("admin", "PUT", url + "/permissions", json={"permissions": ["bulk_upload_leads"]})
    assert org.call("admin", "PUT", url, json={"role": "executive"}).status_code == 200
    perms = org.db.users.find_one({"_id": org.uid("manager")})["permissions"]
    assert perms == auth.effective_permissions("executive", ["bulk_upload_leads"])
    assert "assign_leads" not in perms


def test_extras_survive_a_role_that_includes_them(org):
    url = f"/api/users/{org.uid('exec')}"
    perms = lambda: org.db.users.find_one({"_id": org.uid("exec")})["permissions"]
    org.call("admin", "PUT", url + "/permissions", json={"permissions": ["view_reports"]})
    org.call("admin", "PUT", url, json={"role": "sales_lead"})
    org.call("admin", "PUT", url + "/permissions", json={"permissions": perms()})  # saved unchanged
    org.call("admin", "PUT", url, json={"role": "executive"})
    assert perms() == auth.effective_permissions("executive", ["view_reports"])
    org.call("admin", "PUT", url + "/permissions", json={"permissions": []})
    assert perms() == auth.effective_permissions("executive", [])


def test_can_edit_user_whose_manager_was_deactivated(org):
    org.call("admin", "POST", f"/api/users/{org.uid('manager')}/deactivate")
    res = org.call("admin", "PUT", f"/api/users/{org.uid('exec')}",
                   json={"phone": "123", "reports_to": org.uid("manager")})
    assert res.status_code == 200


def test_admin_cannot_lock_themselves_out(org):
    url = f"/api/users/{org.uid('admin')}"
    assert org.call("admin", "PUT", url, json={"role": "executive"}).status_code == 400
    assert org.call("admin", "POST", url + "/deactivate").status_code == 400
    assert org.call("admin", "PUT", url, json={"role": "admin", "full_name": "Boss"}).status_code == 200


def test_reports_to_rules(org, rival):
    url = f"/api/users/{org.uid('manager')}"
    put = lambda boss: org.call("admin", "PUT", url, json={"reports_to": boss}).status_code
    assert put(org.uid("manager")) == 400      # self
    assert put(org.uid("exec")) == 400         # loop
    assert put(rival.uid("director")) == 400   # other org
    assert put(org.uid("director")) == 200
    assert put(None) == 200
    assert org.db.users.find_one({"_id": org.uid("manager")})["reports_to"] is None


def test_seat_limit_cannot_be_bypassed(org):
    exec_url = f"/api/users/{org.uid('exec')}"
    org.call("admin", "POST", exec_url + "/deactivate")
    org.db.organizations.update_one({"_id": "acme"}, {"$set": {"max_users": 8}})
    assert org.call("admin", "POST", exec_url + "/activate").status_code == 403
    org.call("admin", "PUT", exec_url, json={"is_active": True, "full_name": "x"})
    assert org.db.users.find_one({"_id": org.uid("exec")})["is_active"] is False


def test_only_admin_can_list_inactive_users(org):
    org.call("admin", "POST", f"/api/users/{org.uid('exec')}/deactivate")
    ids = lambda key, q="": {u["id"] for u in org.call(key, "GET", "/api/users" + q).json()}
    assert org.uid("exec") not in ids("admin")
    assert org.uid("exec") in ids("admin", "?include_inactive=true")
    assert org.uid("exec") not in ids("manager", "?include_inactive=true")


def test_user_details_and_reports_stay_in_the_subtree(org, rival):
    for path in ("/api/users/", "/api/reports/user/"):
        get = lambda target: org.call("sales_lead", "GET", path + target).status_code
        assert get(org.uid("exec")) == 200
        assert get(org.uid("admin")) == 404
        assert get(rival.uid("exec")) == 404


# ---- Profile -------------------------------------------------------------

def test_profile_update_ignores_protected_fields(org):
    res = org.call("exec", "PUT", "/api/auth/profile", json={"full_name": "New", "role": "admin", "email": "z@z.com"})
    assert res.status_code == 200
    me = org.call("exec", "GET", "/api/auth/me").json()
    assert (me["full_name"], me["role"], me["email"]) == ("New", "executive", "exec@acme.com")
    assert "password_hash" not in me


def test_profile_picture(org):
    send = lambda data: org.call("exec", "POST", "/api/auth/profile/picture", files={"file": ("p.jpg", data)})
    assert send(b"<svg onload=alert(1)>").status_code == 400
    assert send(b"\xff\xd8\xff" + b"0" * 600_000).status_code == 400
    assert send(b"\xff\xd8\xff123").json()["profile_picture"].startswith("data:image/jpeg;base64,")
