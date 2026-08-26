"""Iteration 23 - KrakenSDR DoA + triangulation + Station rtl_433 + journal."""
import os
import math
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")


# ---------------- version ----------------
def test_version_270():
    r = requests.get(f"{BASE}/api/version", timeout=10)
    assert r.status_code == 200
    assert r.json().get("version") == "2.7.0"


# ---------------- Kraken status/config ----------------
def test_kraken_status_installed_false():
    r = requests.get(f"{BASE}/api/kraken/status", timeout=10)
    assert r.status_code == 200
    d = r.json()
    assert d.get("installed") is False
    assert "base_url" in d
    assert d.get("bearings") == 0
    assert d.get("polling") is False
    assert d.get("fix", {}).get("available") is False


def test_kraken_config_persist():
    body = {"base_url": "http://krakensdr.local:8081", "min_confidence": 4}
    r = requests.post(f"{BASE}/api/kraken/config", json=body, timeout=10)
    assert r.status_code == 200
    r2 = requests.get(f"{BASE}/api/kraken/status", timeout=10)
    d = r2.json()
    assert d["base_url"] == "http://krakensdr.local:8081"
    assert float(d["min_confidence"]) == 4.0


def test_kraken_config_bad_scheme_400():
    r = requests.post(f"{BASE}/api/kraken/config", json={"base_url": "ftp://x"}, timeout=10)
    assert r.status_code == 400


# ---------------- Kraken ingestion + triangulation ----------------
def test_kraken_doa_ingest_and_fix():
    # clean first
    requests.delete(f"{BASE}/api/kraken/bearings", timeout=10)
    bearings = [
        {"azimuth": 54.9, "confidence": 85, "rssi": -38, "lat": 48.85, "lon": 2.34},
        {"azimuth": 135.1, "confidence": 82, "rssi": -41, "lat": 48.86, "lon": 2.34},
        {"azimuth": 281.0, "confidence": 78, "rssi": -44, "lat": 48.852, "lon": 2.365},
    ]
    for b in bearings:
        r = requests.post(f"{BASE}/api/kraken/doa", json=b, timeout=10)
        assert r.status_code == 200
        assert r.json().get("accepted") is True

    rb = requests.get(f"{BASE}/api/kraken/bearings", timeout=10).json()
    assert rb["count"] == 3
    assert len(rb["bearings"]) == 3

    rf = requests.get(f"{BASE}/api/kraken/fix", timeout=10).json()
    assert rf.get("available") is True
    tri = rf.get("triangulation")
    assert tri is not None
    assert tri["n"] == 3
    # sanity: near approximate target ~48.854, 2.349
    assert abs(tri["lat"] - 48.854) < 0.01
    assert abs(tri["lon"] - 2.349) < 0.02
    assert tri["error_m"] < 500  # tolerant threshold (real algo, not fabricated)
    assert rf.get("trilateration") is not None


def test_kraken_doa_missing_latlon_ignored():
    r = requests.post(f"{BASE}/api/kraken/doa", json={"azimuth": 50}, timeout=10)
    assert r.status_code == 200
    assert r.json().get("accepted") is False


def test_kraken_doa_low_confidence_ignored():
    # set high min_confidence
    requests.post(f"{BASE}/api/kraken/config", json={"min_confidence": 90}, timeout=10)
    r = requests.post(f"{BASE}/api/kraken/doa",
                     json={"azimuth": 50, "confidence": 10, "lat": 48.85, "lon": 2.34}, timeout=10)
    assert r.status_code == 200
    assert r.json().get("accepted") is False
    # restore
    requests.post(f"{BASE}/api/kraken/config", json={"min_confidence": 4}, timeout=10)


def test_kraken_clear_bearings():
    r = requests.delete(f"{BASE}/api/kraken/bearings", timeout=10)
    assert r.status_code == 200
    assert r.json().get("cleared") is True
    rb = requests.get(f"{BASE}/api/kraken/bearings", timeout=10).json()
    assert rb["count"] == 0


# ---------------- Station events + rtl_433 config ----------------
def test_station_events_endpoint():
    r = requests.get(f"{BASE}/api/station/events", timeout=10)
    assert r.status_code == 200
    d = r.json()
    assert "events" in d
    assert "count" in d


def test_station_rtl433_config_persist():
    body = {"rtl433_watchdog": True, "rtl433_bands": [433.92, 868.3, 915.0]}
    r = requests.post(f"{BASE}/api/station/config", json=body, timeout=10)
    assert r.status_code == 200
    st = requests.get(f"{BASE}/api/station/status", timeout=10).json()
    assert st.get("rtl433_watchdog") is True
    assert st.get("rtl433_bands") == [433.92, 868.3, 915.0]
    # cleanup
    requests.post(f"{BASE}/api/station/config",
                  json={"enabled": False, "rtl433_watchdog": False}, timeout=10)


# ---------------- No regression: core routes ----------------
@pytest.mark.parametrize("path", [
    "/api/version", "/api/kraken/status", "/api/station/status",
    "/api/station/events", "/api/kraken/bearings", "/api/kraken/fix",
])
def test_endpoints_200(path):
    r = requests.get(f"{BASE}{path}", timeout=10)
    assert r.status_code == 200
