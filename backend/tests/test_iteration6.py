"""Iteration 6 backend tests: S XTRIX connector, campaign correlation,
clear observations, hardware-blocked scan start."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().rstrip("/")
                break

API = f"{BASE_URL}/api"

XTRIX_URL = os.environ.get("XTRIX_TEST_URL", "")
XTRIX_EMAIL = os.environ.get("XTRIX_TEST_EMAIL", "")
XTRIX_PASSWORD = os.environ.get("XTRIX_TEST_PASSWORD", "")

# Tests hitting the real S XTRIX service are skipped unless test credentials
# are supplied via env vars (no secrets committed to the repo).
requires_xtrix_creds = pytest.mark.skipif(
    not (XTRIX_URL and XTRIX_EMAIL and XTRIX_PASSWORD),
    reason="S XTRIX test credentials not set (XTRIX_TEST_URL / XTRIX_TEST_EMAIL / XTRIX_TEST_PASSWORD)")


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="module")
def session_id(client):
    r = client.post(f"{API}/sessions", json={
        "name": "TEST_it6",
        "bands": ["GSM900"],
        "measurement_point": {"name": "P1", "lat": 48.85, "lon": 2.35},
    })
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    yield sid
    try:
        client.delete(f"{API}/sessions/{sid}")
    except Exception:
        pass


# --------- Campaign correlations ---------
def test_campaign_correlation(client):
    r = client.get(f"{API}/correlations/campaign")
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("threats", "counts", "total", "sessions_total", "sessions", "correlations"):
        assert k in d, f"missing {k}: {list(d)}"
    for k in ("critique", "eleve", "moyen", "faible", "aucun"):
        assert k in d["counts"], f"counts missing {k}"
    for k in ("persistent", "mobile", "by_lac", "spatial"):
        assert k in d["correlations"], f"correlations missing {k}"


# --------- XTRIX status / config ---------
def test_xtrix_status(client):
    r = client.get(f"{API}/xtrix/status")
    assert r.status_code == 200
    d = r.json()
    assert "configured" in d and "connected" in d


@requires_xtrix_creds
def test_xtrix_config_incomplete_body(client):
    r = client.post(f"{API}/xtrix/config", json={
        "base_url": XTRIX_URL, "email": XTRIX_EMAIL})
    assert r.status_code == 400, r.text


@requires_xtrix_creds
def test_xtrix_config_connects(client):
    r = client.post(f"{API}/xtrix/config", json={
        "base_url": XTRIX_URL,
        "email": XTRIX_EMAIL,
        "password": XTRIX_PASSWORD,
    })
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("connected") is True, d
    # persisted
    st = client.get(f"{API}/xtrix/status").json()
    assert st["configured"] is True


# --------- Sync (after XTRIX connected) ---------
@requires_xtrix_creds
def test_xtrix_sync_session(client, session_id):
    # ensure connected
    st = client.get(f"{API}/xtrix/status").json()
    if not st.get("connected"):
        client.post(f"{API}/xtrix/config", json={
            "base_url": XTRIX_URL, "email": XTRIX_EMAIL, "password": XTRIX_PASSWORD})
    r = client.post(f"{API}/sessions/{session_id}/xtrix/sync")
    assert r.status_code == 200, r.text
    d = r.json()
    assert "imported" in d and "cells" in d
    # test account is empty
    assert d["imported"] == 0
    assert d["cells"] == 0


# --------- Autosync ---------
def test_autosync_toggle(client, session_id):
    if not client.get(f"{API}/xtrix/status", timeout=15).json().get("configured"):
        import pytest
        pytest.skip("S XTRIX S non configuré (identifiants réels requis)")
    r = client.post(f"{API}/xtrix/autosync",
                    json={"session_id": session_id, "enabled": True, "interval": 15})
    assert r.status_code == 200, r.text
    assert r.json().get("running") is True

    r2 = client.get(f"{API}/xtrix/autosync", params={"session_id": session_id})
    assert r2.status_code == 200
    assert r2.json().get("running") is True

    r3 = client.post(f"{API}/xtrix/autosync",
                     json={"session_id": session_id, "enabled": False})
    assert r3.status_code == 200
    assert r3.json().get("running") is False


# --------- Clear observations ---------
def test_clear_observations(client, session_id):
    r = client.delete(f"{API}/sessions/{session_id}/observations")
    assert r.status_code == 200, r.text
    assert "cleared" in r.json()


# --------- Start blocked without RTL-SDR ---------
def test_start_blocked_no_hardware(client, session_id):
    r = client.post(f"{API}/sessions/{session_id}/start")
    assert r.status_code == 400, r.text
    detail = r.json().get("detail", "")
    # French error message
    assert "RTL-SDR" in detail or "aucun" in detail.lower()


# --------- Threats ---------
def test_session_threats(client, session_id):
    r = client.get(f"{API}/sessions/{session_id}/threats")
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("threats", "counts", "total", "correlations"):
        assert k in d, f"missing {k}"
