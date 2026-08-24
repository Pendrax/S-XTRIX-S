"""Security hardening validation:
   SEC-001 SSRF on /api/xtrix/config
   SEC-004 UDP egress restriction on /api/sessions/{id}/live/start
   CORS hardening (allow_credentials=False)
   Regression on core GET endpoints
"""
import os
import pytest
import requests

def _read_frontend_env():
    try:
        with open("/app/frontend/.env") as f:
            for line in f:
                if line.startswith("REACT_APP_BACKEND_URL="):
                    return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return None


BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or _read_frontend_env()).rstrip("/")
API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def s():
    return requests.Session()


# ---------------- SEC-001 SSRF ----------------
@pytest.mark.parametrize("internal_url", [
    "http://169.254.169.254",
    "http://localhost:8001",
    "http://10.0.0.5",
    "http://127.0.0.1",
])
def test_ssrf_internal_blocked(s, internal_url):
    r = s.post(f"{API}/xtrix/config", json={
        "base_url": internal_url, "email": "a@b.com", "password": "pw12345678",
    })
    assert r.status_code == 400, f"Expected 400 for {internal_url}, got {r.status_code}: {r.text}"
    body = r.text.lower()
    assert ("interne" in body or "privé" in body or "prive" in body
            or "non autorisé" in body or "non autorise" in body), \
        f"Error message should indicate internal/private target: {r.text}"


# ---------------- SEC-004 UDP egress ----------------
@pytest.fixture(scope="module")
def temp_session(s):
    r = s.post(f"{API}/sessions", json={"name": "SEC_egress_test", "bands": ["GSM900"]})
    assert r.status_code in (200, 201), r.text
    sid = r.json()["id"]
    yield sid
    try:
        s.post(f"{API}/sessions/{sid}/live/stop")
    except Exception:
        pass
    s.delete(f"{API}/sessions/{sid}")


def test_live_start_public_host_rejected(s, temp_session):
    r = s.post(f"{API}/sessions/{temp_session}/live/start",
               json={"host": "8.8.8.8", "port": 4729})
    assert r.status_code == 400, f"Public host should be rejected: {r.status_code} {r.text}"


def test_live_start_loopback_accepted(s, temp_session):
    r = s.post(f"{API}/sessions/{temp_session}/live/start",
               json={"host": "127.0.0.1", "port": 4729})
    assert r.status_code == 200, f"Loopback should be accepted: {r.status_code} {r.text}"
    data = r.json()
    assert data.get("running") is True, data
    # stop it immediately
    s.post(f"{API}/sessions/{temp_session}/live/stop")


def test_live_start_invalid_port(s, temp_session):
    r = s.post(f"{API}/sessions/{temp_session}/live/start",
               json={"host": "127.0.0.1", "port": 70000})
    assert r.status_code == 400, f"Invalid port should return 400: {r.status_code} {r.text}"


# ---------------- CORS ----------------
def test_cors_no_allow_credentials(s):
    r = s.get(f"{API}/hardware", headers={"Origin": "https://example.com"})
    assert r.status_code == 200
    ac = {k.lower(): v for k, v in r.headers.items()}
    assert ac.get("access-control-allow-credentials", "").lower() != "true", \
        f"allow-credentials must not be true: {r.headers}"

    r2 = s.options(f"{API}/hardware", headers={
        "Origin": "https://example.com",
        "Access-Control-Request-Method": "GET",
    })
    ac2 = {k.lower(): v for k, v in r2.headers.items()}
    assert ac2.get("access-control-allow-credentials", "").lower() != "true", \
        f"OPTIONS allow-credentials must not be true: {r2.headers}"


# ---------------- Regression ----------------
@pytest.mark.parametrize("path", [
    "/hardware", "/sessions", "/correlations/campaign",
    "/xtrix/status", "/xtrix/realtime",
])
def test_regression_get_ok(s, path):
    r = s.get(f"{API}{path}")
    assert r.status_code == 200, f"{path}: {r.status_code} {r.text[:200]}"
    # Ensure JSON is valid
    r.json()


def test_regression_threats(s):
    sessions = s.get(f"{API}/sessions").json()
    assert isinstance(sessions, list)
    if not sessions:
        pytest.skip("no sessions available")
    sid = sessions[0]["id"]
    r = s.get(f"{API}/sessions/{sid}/threats")
    assert r.status_code == 200, r.text


def test_regression_transcript(s):
    r = s.get(f"{API}/cells/208-10-45012-880124/transcript")
    assert r.status_code == 200, f"{r.status_code} {r.text[:200]}"
