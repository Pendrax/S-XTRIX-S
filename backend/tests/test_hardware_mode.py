"""Tests for hardware/simulator mode feature."""
import os
import time
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().rstrip("/")
                break
API = f"{BASE_URL}/api"


def test_hardware_endpoint_reports_absent():
    r = requests.get(f"{API}/hardware", timeout=10)
    assert r.status_code == 200
    d = r.json()
    assert d["rtl_sdr"]["detected"] is False
    assert d["can_use_hardware"] is False
    assert d["hardware_note"] is not None
    assert "RTL-SDR" in d["hardware_note"]
    # Expect specific message per spec
    assert "Matériel RTL-SDR absent" in d["hardware_note"]


def test_hardware_session_blocked_on_start():
    payload = {
        "name": "TEST_hardware_mode",
        "bands": ["GSM900"],
        "mode": "hardware",
        "measurement_point": {"name": "TEST_p", "lat": 48.85, "lon": 2.35},
    }
    r = requests.post(f"{API}/sessions", json=payload, timeout=10)
    assert r.status_code == 200, r.text
    sess = r.json()
    assert sess["mode"] == "hardware"
    sid = sess["id"]
    try:
        r2 = requests.post(f"{API}/sessions/{sid}/start", timeout=10)
        assert r2.status_code == 400, r2.text
        detail = r2.json().get("detail", "")
        assert "Matériel RTL-SDR absent" in detail
        assert "scan réel impossible" in detail
    finally:
        requests.delete(f"{API}/sessions/{sid}", timeout=10)


def test_simulator_mode_default_creates_and_scans():
    payload = {
        "name": "TEST_simulator_mode",
        "bands": ["GSM900"],
        "measurement_point": {"name": "TEST_p", "lat": 48.85, "lon": 2.35},
    }
    r = requests.post(f"{API}/sessions", json=payload, timeout=10)
    assert r.status_code == 200
    sess = r.json()
    # Default mode should be simulator
    assert sess.get("mode") == "simulator"
    sid = sess["id"]
    try:
        r2 = requests.post(f"{API}/sessions/{sid}/start", timeout=10)
        assert r2.status_code == 200
        assert r2.json()["status"] == "running"
        time.sleep(8)
        obs = requests.get(f"{API}/sessions/{sid}/observations?limit=50", timeout=10).json()
        assert len(obs) >= 1, "Simulator scan produced no observations"
        requests.post(f"{API}/sessions/{sid}/stop", timeout=10)
    finally:
        requests.delete(f"{API}/sessions/{sid}", timeout=10)


def test_simulator_mode_explicit():
    payload = {
        "name": "TEST_simulator_explicit",
        "bands": ["GSM900"],
        "mode": "simulator",
        "measurement_point": {"name": "TEST_p", "lat": 48.85, "lon": 2.35},
    }
    r = requests.post(f"{API}/sessions", json=payload, timeout=10)
    assert r.status_code == 200
    sid = r.json()["id"]
    assert r.json()["mode"] == "simulator"
    try:
        r2 = requests.post(f"{API}/sessions/{sid}/start", timeout=10)
        assert r2.status_code == 200
        requests.post(f"{API}/sessions/{sid}/stop", timeout=10)
    finally:
        requests.delete(f"{API}/sessions/{sid}", timeout=10)
