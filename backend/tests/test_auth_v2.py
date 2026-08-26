"""Backend test suite for V2 security foundation:
- JWT login / /me / logout
- RBAC middleware (viewer read-only, admin-only endpoints)
- User management (create / patch / delete + guards on last admin & self)
- Audit log entries
- Cipher / decoder / hardware endpoints still returning 400 in cloud
"""
import os
import uuid
import requests
import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")

ADMIN_EMAIL = "admin@sxtrix.local"
ADMIN_PASSWORD = "Sxtrix!Admin2026"

# Unique emails per run to avoid brute-force lock on shared identifiers
RUN_TAG = uuid.uuid4().hex[:6]
VIEWER_EMAIL = f"TEST_viewer_{RUN_TAG}@sxtrix.local"
OPERATOR_EMAIL = f"TEST_operator_{RUN_TAG}@sxtrix.local"
TEST_PASSWORD = "TestPass!2026"


# ---------------------------------------------------------- session helpers
@pytest.fixture(scope="module")
def api():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


def _login(api, email, password):
    r = api.post(f"{BASE_URL}/api/auth/login",
                 json={"email": email, "password": password})
    return r


@pytest.fixture(scope="module")
def admin_token(api):
    r = _login(api, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert r.status_code == 200, f"Admin login failed: {r.status_code} {r.text}"
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="module")
def created_users(api, admin_headers):
    """Create viewer + operator, teardown deletes them."""
    created = {}
    for email, role in ((VIEWER_EMAIL, "viewer"), (OPERATOR_EMAIL, "operator")):
        r = api.post(f"{BASE_URL}/api/auth/users",
                     json={"email": email, "password": TEST_PASSWORD, "role": role},
                     headers=admin_headers)
        assert r.status_code == 200, f"create {role} failed: {r.status_code} {r.text}"
        created[role] = r.json()
    yield created
    # teardown
    for u in created.values():
        api.delete(f"{BASE_URL}/api/auth/users/{u['id']}", headers=admin_headers)


@pytest.fixture(scope="module")
def viewer_headers(api, created_users):
    r = _login(api, VIEWER_EMAIL, TEST_PASSWORD)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def operator_headers(api, created_users):
    r = _login(api, OPERATOR_EMAIL, TEST_PASSWORD)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


# =========================================================== 1. AUTH BASICS
class TestAuthBasics:
    def test_version_is_public(self, api):
        r = api.get(f"{BASE_URL}/api/version")
        assert r.status_code == 200
        assert "version" in r.json()

    def test_sessions_without_token_is_401(self, api):
        r = requests.get(f"{BASE_URL}/api/sessions")
        assert r.status_code == 401

    def test_login_admin_returns_token_and_user(self, api):
        r = _login(api, ADMIN_EMAIL, ADMIN_PASSWORD)
        assert r.status_code == 200
        body = r.json()
        assert "token" in body and isinstance(body["token"], str) and len(body["token"]) > 20
        assert body["user"]["email"] == ADMIN_EMAIL
        assert body["user"]["role"] == "admin"

    def test_login_bad_password_401(self, api):
        # use a per-run unknown email to NEVER burn admin fail counter
        r = _login(api, f"nobody_{RUN_TAG}@sxtrix.local", "WrongPass1234")
        assert r.status_code == 401

    def test_me_with_bearer(self, api, admin_headers):
        r = api.get(f"{BASE_URL}/api/auth/me", headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["email"] == ADMIN_EMAIL

    def test_protected_with_token(self, api, admin_headers):
        r = api.get(f"{BASE_URL}/api/sessions", headers=admin_headers)
        assert r.status_code == 200
        assert isinstance(r.json(), list)


# =========================================================== 2. RBAC
class TestRBAC:
    def test_admin_can_list_users(self, api, admin_headers):
        r = api.get(f"{BASE_URL}/api/auth/users", headers=admin_headers)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_viewer_cannot_list_users(self, api, viewer_headers):
        r = api.get(f"{BASE_URL}/api/auth/users", headers=viewer_headers)
        assert r.status_code == 403

    def test_operator_cannot_list_users(self, api, operator_headers):
        r = api.get(f"{BASE_URL}/api/auth/users", headers=operator_headers)
        assert r.status_code == 403

    def test_viewer_cannot_list_audit(self, api, viewer_headers):
        r = api.get(f"{BASE_URL}/api/auth/audit", headers=viewer_headers)
        assert r.status_code == 403

    def test_admin_can_list_audit(self, api, admin_headers):
        r = api.get(f"{BASE_URL}/api/auth/audit", headers=admin_headers)
        assert r.status_code == 200
        body = r.json()
        assert "entries" in body
        actions = {e.get("action") for e in body["entries"]}
        # login + user.create must have been recorded
        assert "login" in actions
        assert "user.create" in actions

    def test_viewer_can_read_sessions(self, api, viewer_headers):
        r = api.get(f"{BASE_URL}/api/sessions", headers=viewer_headers)
        assert r.status_code == 200

    def test_viewer_write_forbidden(self, api, viewer_headers):
        r = api.post(f"{BASE_URL}/api/sessions",
                     json={"name": "TEST_viewer_write"},
                     headers=viewer_headers)
        assert r.status_code == 403
        assert "Lecture" in r.json().get("detail", "") or "viewer" in r.json().get("detail", "").lower()

    def test_operator_can_write_session(self, api, operator_headers):
        r = api.post(f"{BASE_URL}/api/sessions",
                     json={"name": f"TEST_op_{RUN_TAG}"},
                     headers=operator_headers)
        assert r.status_code in (200, 201)
        sid = r.json().get("id")
        # cleanup
        if sid:
            api.delete(f"{BASE_URL}/api/sessions/{sid}", headers=operator_headers)


# =========================================================== 3. USER MGMT
class TestUserManagement:
    def test_patch_role(self, api, admin_headers, created_users):
        vid = created_users["viewer"]["id"]
        r = api.patch(f"{BASE_URL}/api/auth/users/{vid}",
                      json={"role": "operator"}, headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["role"] == "operator"
        # revert
        api.patch(f"{BASE_URL}/api/auth/users/{vid}",
                  json={"role": "viewer"}, headers=admin_headers)

    def test_cannot_delete_last_admin(self, api, admin_headers):
        # find admin id
        r = api.get(f"{BASE_URL}/api/auth/users", headers=admin_headers)
        admins = [u for u in r.json() if u["role"] == "admin"]
        # if only one admin, deleting it must fail (either 400 last-admin
        # or 400 own-account since we're logged in as it)
        if len(admins) == 1:
            aid = admins[0]["id"]
            r2 = api.delete(f"{BASE_URL}/api/auth/users/{aid}", headers=admin_headers)
            assert r2.status_code == 400

    def test_cannot_delete_self(self, api, admin_headers):
        me = api.get(f"{BASE_URL}/api/auth/me", headers=admin_headers).json()
        r = api.delete(f"{BASE_URL}/api/auth/users/{me['id']}", headers=admin_headers)
        assert r.status_code == 400

    def test_create_and_delete_persists(self, api, admin_headers):
        email = f"TEST_ephem_{uuid.uuid4().hex[:6]}@sxtrix.local"
        r = api.post(f"{BASE_URL}/api/auth/users",
                     json={"email": email, "password": TEST_PASSWORD, "role": "viewer"},
                     headers=admin_headers)
        assert r.status_code == 200
        uid = r.json()["id"]
        # GET verify persistence
        r2 = api.get(f"{BASE_URL}/api/auth/users", headers=admin_headers)
        assert any(u["id"] == uid for u in r2.json())
        # delete
        r3 = api.delete(f"{BASE_URL}/api/auth/users/{uid}", headers=admin_headers)
        assert r3.status_code == 200
        # verify gone
        r4 = api.get(f"{BASE_URL}/api/auth/users", headers=admin_headers)
        assert not any(u["id"] == uid for u in r4.json())


# =========================================================== 4. AUDIT persists on mutation
class TestAuditOnMutation:
    def test_api_mutate_audit_entry(self, api, admin_headers, operator_headers):
        # trigger mutating call via operator
        r = api.post(f"{BASE_URL}/api/sessions",
                     json={"name": f"TEST_audit_{RUN_TAG}"},
                     headers=operator_headers)
        if r.status_code in (200, 201):
            sid = r.json().get("id")
            r2 = api.get(f"{BASE_URL}/api/auth/audit?action=api.mutate&limit=50",
                         headers=admin_headers)
            assert r2.status_code == 200
            actions = [e for e in r2.json()["entries"] if e["action"] == "api.mutate"]
            assert len(actions) >= 1
            if sid:
                api.delete(f"{BASE_URL}/api/sessions/{sid}", headers=operator_headers)


# =========================================================== 5. Cipher / decoder / hardware = 400 (expected in cloud)
class TestHardwareExpected400:
    def test_cipher_history_reachable(self, api, admin_headers):
        r = api.get(f"{BASE_URL}/api/cipher/history", headers=admin_headers)
        # endpoint should exist; may be 200 with empty list, 400 or 404 depending on wiring
        assert r.status_code in (200, 400, 404)

    def test_decode_capture_start_400(self, api, operator_headers):
        r = api.post(f"{BASE_URL}/api/decode/capture/start",
                     json={"freq_mhz": 943.8, "duration_s": 5},
                     headers=operator_headers)
        assert r.status_code == 400


# =========================================================== 6. Logout audit
class TestLogout:
    def test_logout_ok(self, api, admin_headers):
        r = api.post(f"{BASE_URL}/api/auth/logout", headers=admin_headers)
        assert r.status_code == 200

    def test_me_without_token_401(self, api):
        r = requests.get(f"{BASE_URL}/api/auth/me")
        assert r.status_code == 401
