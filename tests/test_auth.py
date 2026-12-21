from tests.conftest import PASSWORD


def test_register_returns_token_and_student_role(client):
    res = client.post(
        "/api/auth/register",
        json={"email": "New@Uni.edu", "name": " New Person ", "password": "longenough", "role": "admin"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "new@uni.edu"
    assert body["user"]["name"] == "New Person"
    # A "role" field in the request is ignored: self-registration is always student.
    assert body["user"]["role"] == "student"
    assert body["user"]["created_at"].endswith("Z")

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "new@uni.edu"


def test_admin_signup_code_creates_admin(client, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "admin_signup_code", None)
    base = {"email": "newadmin@uni.edu", "name": "New Admin", "password": "longenough"}
    disabled = client.post("/api/auth/register", json={**base, "admin_code": "anything"})
    assert disabled.status_code == 403
    assert disabled.json()["detail"] == "Invalid admin access code"

    monkeypatch.setattr(settings, "admin_signup_code", "campus-admin-code")
    wrong = client.post("/api/auth/register", json={**base, "admin_code": "letmein"})
    assert wrong.status_code == 403
    assert wrong.json()["detail"] == "Invalid admin access code"

    created = client.post(
        "/api/auth/register",
        json={**base, "email": "Ada@Uni.edu", "name": " Ada Lovelace ", "admin_code": "  campus-admin-code  "},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["user"]["email"] == "ada@uni.edu"
    assert body["user"]["name"] == "Ada Lovelace"
    assert body["user"]["role"] == "admin"
    assert body["user"]["is_active"] is True
    admin_headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/admin/users", headers=admin_headers).status_code == 200

    # A blank code still means a regular student signup.
    normal = client.post(
        "/api/auth/register",
        json={"email": "student2@uni.edu", "name": "Normal", "password": "longenough", "admin_code": "   "},
    )
    assert normal.status_code == 201
    assert normal.json()["user"]["role"] == "student"


def test_register_duplicate_email_is_case_insensitive(client, student):
    res = client.post(
        "/api/auth/register",
        json={"email": "STUDENT@uni.edu", "name": "Dup", "password": "longenough"},
    )
    assert res.status_code == 409


def test_register_validation(client):
    assert client.post("/api/auth/register", json={"email": "a@b.co", "name": "x", "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "nope", "name": "x", "password": "longenough"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "a@b.co", "name": "   ", "password": "longenough"}).status_code == 422
    too_long = "é" * 37  # 74 bytes in UTF-8, over bcrypt's 72-byte limit
    assert client.post("/api/auth/register", json={"email": "a@b.co", "name": "x", "password": too_long}).status_code == 422


def test_login(client, student):
    ok = client.post("/api/auth/login", json={"email": "Student@Uni.edu", "password": PASSWORD})
    assert ok.status_code == 200
    assert ok.json()["user"]["id"] == student.id

    wrong = client.post("/api/auth/login", json={"email": student.email, "password": "wrong-password"})
    missing = client.post("/api/auth/login", json={"email": "ghost@uni.edu", "password": PASSWORD})
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()

    # Login accepts any address format (e.g. CLI-made admins on *.local) and trims spaces.
    local = client.post("/api/auth/login", json={"email": " admin@acadlink.local ", "password": PASSWORD})
    assert local.status_code == 401


def test_oauth2_form_login_for_docs(client, student):
    res = client.post("/api/auth/token", data={"username": student.email, "password": PASSWORD})
    assert res.status_code == 200
    assert res.json()["token_type"] == "bearer"


def test_protected_routes_need_a_valid_token(client, student):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get("/api/timetable/events").status_code == 401


def test_download_token_is_not_an_access_token(client, student):
    from app.security import create_download_token

    token = create_download_token(student.id, 1)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_for_deleted_user_is_rejected(client, student):
    from app.database import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        db.delete(db.get(User, student.id))
        db.commit()
    assert client.get("/api/auth/me", headers=student.headers).status_code == 401


def test_suspended_user_is_locked_out_until_reactivated(client, student, admin):
    ok = client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD})
    assert ok.status_code == 200

    suspended = client.patch(f"/api/admin/users/{student.id}/status", json={"is_active": False}, headers=admin.headers)
    assert suspended.status_code == 200
    assert suspended.json()["is_active"] is False

    # Existing tokens stop working; fresh logins explain the suspension.
    assert client.get("/api/auth/me", headers=student.headers).status_code == 401
    blocked = client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD})
    assert blocked.status_code == 403
    assert "suspended" in blocked.json()["detail"].lower()
    assert client.post("/api/auth/login", json={"email": student.email, "password": "wrong-password"}).status_code == 401
    assert client.post("/api/auth/token", data={"username": student.email, "password": PASSWORD}).status_code == 403

    active = client.patch(f"/api/admin/users/{student.id}/status", json={"is_active": True}, headers=admin.headers)
    assert active.json()["is_active"] is True
    assert client.get("/api/auth/me", headers=student.headers).status_code == 200
    assert client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD}).status_code == 200


def test_update_profile_name(client, student):
    res = client.patch("/api/auth/me", json={"name": "  Updated Name  "}, headers=student.headers)
    assert res.status_code == 200
    assert res.json()["name"] == "Updated Name"

    me = client.get("/api/auth/me", headers=student.headers)
    assert me.json()["name"] == "Updated Name"


def test_update_profile_requires_auth(client):
    assert client.patch("/api/auth/me", json={"name": "Nope"}).status_code == 401


def test_update_profile_rejects_empty_name(client, student):
    assert client.patch("/api/auth/me", json={"name": "   "}, headers=student.headers).status_code == 422


def test_change_password(client, student):
    wrong = client.post(
        "/api/auth/change-password",
        json={"current_password": "not-it", "new_password": "brandnewpass"},
        headers=student.headers,
    )
    assert wrong.status_code == 400

    ok = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "brandnewpass"},
        headers=student.headers,
    )
    assert ok.status_code == 204

    # Old password no longer works; the new one does.
    assert client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": student.email, "password": "brandnewpass"}).status_code == 200


def test_change_password_validation(client, student):
    short = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
        headers=student.headers,
    )
    assert short.status_code == 422


def test_change_password_requires_auth(client):
    assert client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "brandnewpass"},
    ).status_code == 401


def test_cli_set_password(client, student):
    from app import cli

    assert cli.set_password(student.email, "short") == 1
    assert cli.set_password("nobody@uni.edu", "brandnewpass") == 1

    assert cli.set_password(" STUDENT@uni.edu ", "brandnewpass") == 0
    assert client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": student.email, "password": "brandnewpass"}).status_code == 200


def test_login_rate_limit(client, student):
    for _ in range(5):
        res = client.post("/api/auth/login", json={"email": student.email, "password": "wrong-password"})
        assert res.status_code == 401

    blocked = client.post("/api/auth/login", json={"email": student.email, "password": PASSWORD})
    assert blocked.status_code == 429
    assert "Too many login attempts" in blocked.json()["detail"]
    assert int(blocked.headers["Retry-After"]) >= 1
    # The OAuth2 form endpoint shares the same login bucket.
    assert client.post(
        "/api/auth/token",
        data={"username": student.email, "password": PASSWORD},
    ).status_code == 429
    # Registration is a separate bucket and still works.
    assert client.post(
        "/api/auth/register",
        json={"email": "new@uni.edu", "name": "New", "password": "longenough"},
    ).status_code == 201


def test_register_rate_limit(client):
    for i in range(5):
        res = client.post(
            "/api/auth/register",
            json={"email": f"user{i}@uni.edu", "name": f"User {i}", "password": "longenough"},
        )
        assert res.status_code == 201
    blocked = client.post(
        "/api/auth/register",
        json={"email": "overflow@uni.edu", "name": "Overflow", "password": "longenough"},
    )
    assert blocked.status_code == 429
    assert "Too many registration attempts" in blocked.json()["detail"]
    assert int(blocked.headers["Retry-After"]) >= 1
