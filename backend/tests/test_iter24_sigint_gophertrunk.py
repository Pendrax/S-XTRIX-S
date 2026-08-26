"""Iteration 24 tests: SIGINT, GopherTrunk, AI goniometry, Kraken ellipse+path, version."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")


@pytest.fixture(scope="module")
def api():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


# ---------- Version ----------
def test_version(api):
    r = api.get(f"{BASE_URL}/api/version")
    assert r.status_code == 200
    assert r.json()["version"] == "2.8.0"


# ---------- SIGINT ----------
def test_sigint_plugins(api):
    r = api.get(f"{BASE_URL}/api/sigint/plugins")
    assert r.status_code == 200
    plugins = r.json()["plugins"]
    ids = {p["id"]: p for p in plugins}
    for pid in ["pmr_scan", "gsm_scan", "wifi_scan", "ble_scan"]:
        assert pid in ids
        assert isinstance(ids[pid]["available"], bool)
    assert ids["gsm_scan"]["available"] is True
    # Cloud sandbox: others expected false
    for pid in ["pmr_scan", "wifi_scan", "ble_scan"]:
        assert ids[pid]["available"] is False


def test_sigint_scan_gated(api):
    r = api.post(f"{BASE_URL}/api/sigint/scan", json={"plugin": "wifi_scan"})
    # Graceful gating expected
    assert r.status_code == 400


def test_sigint_ingest_and_triangulate(api):
    # clean first
    api.delete(f"{BASE_URL}/api/sigint/detections")
    positions = [
        (48.850, 2.340, -50),
        (48.852, 2.345, -55),
        (48.848, 2.348, -60),
        (48.851, 2.342, -52),
    ]
    for lat, lon, rssi in positions:
        d = {"detection": {"protocol": "wifi", "name": "PwnAP", "lat": lat, "lon": lon, "rssi": rssi, "meta": {"karma": True}}}
        r = api.post(f"{BASE_URL}/api/sigint/ingest", json=d)
        assert r.status_code == 200, r.text
    r = api.get(f"{BASE_URL}/api/sigint/detections")
    assert r.status_code == 200
    body = r.json()
    assert "detections" in body and "count" in body
    assert body["count"] >= 4
    # at least one suspicious
    suspicious = [d for d in body["detections"] if d.get("suspicious")]
    assert len(suspicious) >= 1

    r = api.post(f"{BASE_URL}/api/sigint/triangulate", json={"protocol": "wifi", "key": "PwnAP"})
    assert r.status_code == 200, r.text
    tri = r.json()
    assert tri.get("available") is True
    assert "lat" in tri and "lon" in tri
    assert "error_m" in tri
    assert tri.get("positions", 0) >= 3


def test_sigint_delete(api):
    r = api.delete(f"{BASE_URL}/api/sigint/detections")
    assert r.status_code == 200
    r2 = api.get(f"{BASE_URL}/api/sigint/detections")
    assert r2.json()["count"] == 0


# ---------- GopherTrunk ----------
def test_gophertrunk_status(api):
    r = api.get(f"{BASE_URL}/api/gophertrunk/status")
    assert r.status_code == 200
    st = r.json()
    for k in ["installed", "reachable", "binary_present", "running"]:
        assert k in st
    # Cloud: everything should be false-ish
    assert st["running"] is False


def test_gophertrunk_start_gated(api):
    r = api.post(f"{BASE_URL}/api/gophertrunk/start", json={})
    assert r.status_code == 400


def test_gophertrunk_config(api):
    body = {"base_url": "http://127.0.0.1:8080", "config_path": "/tmp/gophertrunk.yaml"}
    r = api.post(f"{BASE_URL}/api/gophertrunk/config", json=body)
    assert r.status_code == 200, r.text
    js = r.json()
    # returns status-like object
    assert "installed" in js or "reachable" in js or "base_url" in js


def test_gophertrunk_calls_gated(api):
    r = api.get(f"{BASE_URL}/api/gophertrunk/calls")
    assert r.status_code == 400


# ---------- AI goniometry ----------
def test_ai_start_goniometry(api):
    body = {"action": {"action_type": "start_goniometry", "params": {"cell_key": "208-01-100-200"}}}
    r = api.post(f"{BASE_URL}/api/ai/action", json=body)
    assert r.status_code == 200, r.text
    js = r.json()
    assert js.get("ok") is True
    assert js.get("action_type") == "start_goniometry"
    assert "result" in js
    assert "webhook" in js


# ---------- Kraken fix with ellipse + path ----------
def test_kraken_fix_ellipse_path(api):
    bearings = [
        {"azimuth": 45.0, "confidence": 10.0, "rssi": -55, "lat": 48.8500, "lon": 2.3400},
        {"azimuth": 135.0, "confidence": 10.0, "rssi": -60, "lat": 48.8600, "lon": 2.3400},
        {"azimuth": 300.0, "confidence": 10.0, "rssi": -58, "lat": 48.8520, "lon": 2.3650},
    ]
    for b in bearings:
        r = api.post(f"{BASE_URL}/api/kraken/doa", json=b)
        assert r.status_code == 200, r.text
        assert r.json().get("accepted") is True, r.text
    r = api.get(f"{BASE_URL}/api/kraken/fix")
    assert r.status_code == 200, r.text
    js = r.json()
    assert js.get("available") is True
    tri = js.get("triangulation") or {}
    ellipse = tri.get("ellipse") or {}
    assert "a_m" in ellipse and "b_m" in ellipse and "angle_deg" in ellipse
    path = tri.get("path") or js.get("path") or []
    assert len(path) >= 2, f"path missing, got: {js}"
    # cleanup skipped - no DELETE route on kraken/doa
