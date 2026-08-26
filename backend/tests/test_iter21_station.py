"""Iteration 21 backend tests: Station 24/7 + RF cascade GSM bands."""
import os
import time
import pytest
import requests

BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL")
            or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split("\n")[0]).rstrip("/")
API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def cleanup():
    yield
    # Reset station state to clean values
    try:
        requests.post(f"{API}/station/config",
                      json={"webhook_url": "", "enabled": False}, timeout=15)
    except Exception:
        pass


def test_version():
    r = requests.get(f"{API}/version", timeout=10)
    assert r.status_code == 200
    assert r.json().get("version") == "2.5.0"


def test_station_status_defaults():
    r = requests.get(f"{API}/station/status", timeout=10)
    assert r.status_code == 200
    d = r.json()
    # Reset to defaults first to be safe
    requests.post(f"{API}/station/config",
                  json={"webhook_url": "", "enabled": False,
                        "events": {"a50": True, "paging": True, "imsi": True},
                        "sweep_watchdog": True, "sweep_band": "GSM900",
                        "dwell_s": 20}, timeout=15)
    r = requests.get(f"{API}/station/status", timeout=10).json()
    assert r["enabled"] is False
    assert r["running"] is False
    assert r["events"]["a50"] is True
    assert r["events"]["paging"] is True
    assert r["events"]["imsi"] is True
    assert r["sweep_watchdog"] is True
    assert r["sweep_band"] == "GSM900"
    assert r["sweep_bands"] == ["GSM900", "EGSM900", "DCS1800", "GSM850"]
    assert isinstance(r["deliveries"], list)
    assert "sweep_running" in r
    assert "capture_listening" in r


def test_station_config_persist():
    payload = {
        "webhook_url": "https://httpbin.org/post",
        "events": {"a50": True, "paging": False, "imsi": True},
        "sweep_band": "EGSM900",
        "dwell_s": 30,
    }
    r = requests.post(f"{API}/station/config", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    s = requests.get(f"{API}/station/status", timeout=10).json()
    assert s["webhook_url"] == "https://httpbin.org/post"
    assert s["events"]["paging"] is False
    assert s["events"]["a50"] is True
    assert s["sweep_band"] == "EGSM900"
    assert s["dwell_s"] == 30


def test_station_config_validation_bad_scheme():
    r = requests.post(f"{API}/station/config",
                      json={"webhook_url": "ftp://bad"}, timeout=15)
    assert r.status_code == 400
    assert "invalide" in (r.json().get("detail") or "").lower()


def test_station_config_validation_blocked_host():
    r = requests.post(f"{API}/station/config",
                      json={"webhook_url": "http://169.254.169.254/x"}, timeout=15)
    assert r.status_code == 400
    detail = (r.json().get("detail") or "").lower()
    assert "interdit" in detail or "métadonnées" in detail or "metadata" in detail


def test_station_test_real_webhook():
    r = requests.post(f"{API}/station/config",
                      json={"webhook_url": "https://httpbin.org/post"}, timeout=15)
    assert r.status_code == 200
    t = requests.post(f"{API}/station/test", timeout=30)
    assert t.status_code == 200, t.text
    body = t.json()
    assert body.get("ok") is True
    assert body.get("status") == 200
    s = requests.get(f"{API}/station/status", timeout=10).json()
    assert len(s["deliveries"]) >= 1
    assert any(d.get("ok") for d in s["deliveries"])


def test_station_enable_toggle():
    r = requests.post(f"{API}/station/config", json={"enabled": True}, timeout=15)
    assert r.status_code == 200
    assert r.json().get("running") is True
    time.sleep(1.0)
    r = requests.post(f"{API}/station/config", json={"enabled": False}, timeout=15)
    assert r.status_code == 200
    # running may still be True briefly until loop notices the flag; poll shortly
    for _ in range(15):
        s = requests.get(f"{API}/station/status", timeout=10).json()
        if not s["running"]:
            break
        time.sleep(1)
    assert s["running"] is False


def test_rf_sweep_status_gsm_bands():
    r = requests.get(f"{API}/rf/sweep/status", timeout=10)
    assert r.status_code == 200
    bands = r.json().get("bands", {})
    assert "gsm900" in bands
    assert "gsm850" in bands
    # ISM bands still there
    assert "ism433" in bands


def test_cleanup_final(cleanup):
    r = requests.post(f"{API}/station/config",
                      json={"webhook_url": "", "enabled": False}, timeout=15)
    assert r.status_code == 200
    s = requests.get(f"{API}/station/status", timeout=10).json()
    assert s["webhook_url"] == ""
    assert s["enabled"] is False
