"""Regression tests for iteration 8 - non-functional code quality fixes.
Verify MD5 hashes still produce same values after usedforsecurity=False.
"""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://rf-cell-mapper.preview.emergentagent.com").rstrip("/")


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


# --- crypto/hash MD5 regression ---
def test_crypto_hash_md5_regression(client):
    r = client.post(f"{BASE_URL}/api/crypto/hash", json={"data": "test"}, timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("md5") == "098f6bcd4621d373cade4e832627b4f6"
    for k in ("sha1", "sha256", "sha512"):
        assert d.get(k), f"missing {k}"


# --- correlations campaign ---
def test_correlations_campaign(client):
    r = client.get(f"{BASE_URL}/api/correlations/campaign", timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("threats", "counts", "total", "sessions_total", "correlations"):
        assert k in d, f"missing {k}"
    corr = d["correlations"]
    for k in ("persistent", "mobile", "by_lac", "spatial"):
        assert k in corr, f"missing correlations.{k}"


# --- session create + threats/security/integrity ---
@pytest.fixture(scope="module")
def session_id(client):
    r = client.post(f"{BASE_URL}/api/sessions", json={"name": "TEST_regression_iter8"}, timeout=30)
    assert r.status_code in (200, 201), r.text
    sid = r.json().get("id") or r.json().get("session_id")
    assert sid
    yield sid
    # cleanup
    try:
        client.delete(f"{BASE_URL}/api/sessions/{sid}", timeout=10)
    except Exception:
        pass


def test_session_threats(client, session_id):
    r = client.get(f"{BASE_URL}/api/sessions/{session_id}/threats", timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("threats", "counts", "total", "correlations"):
        assert k in d, f"missing {k}"


def test_session_security_removed(client, session_id):
    # /sessions/{id}/security was removed (security scoring folded into /threats)
    r = client.get(f"{BASE_URL}/api/sessions/{session_id}/security", timeout=30)
    assert r.status_code == 404


def test_session_integrity(client, session_id):
    r = client.get(f"{BASE_URL}/api/sessions/{session_id}/integrity", timeout=30)
    assert r.status_code == 200, r.text
