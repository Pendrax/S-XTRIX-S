"""Iteration 20 — IMSI Catcher + RF Detector regression tests.

Cloud-safe: rtl_power is intentionally absent → sweep start returns 400.
"""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://rf-cell-mapper.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def s():
    return requests.Session()


# --- Version --------------------------------------------------------------
def test_version(s):
    r = s.get(f"{API}/version", timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["version"] == "2.4.0", j


# --- IMSI Catcher ---------------------------------------------------------
def test_imsi_list_empty(s):
    r = s.get(f"{API}/imsi", timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["items"] == []
    assert j["listening"] is True
    assert j["stats"] == {"total": 0, "imsi": 0, "tmsi": 0, "paged": 0}


def test_imsi_clear(s):
    r = s.delete(f"{API}/imsi", timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["items"] == []
    assert j["stats"]["total"] == 0


# --- RF DB stats/search ---------------------------------------------------
def test_rf_stats(s):
    r = s.get(f"{API}/rf/stats", timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["total"] == 692, j
    assert j["version"] == "4.0.0", j
    assert isinstance(j.get("categories"), dict)
    assert 50 <= len(j["categories"]) <= 60


def test_rf_protocols_search_tpms(s):
    r = s.get(f"{API}/rf/protocols", params={"q": "tpms"}, timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["count"] > 0
    # ensure query filtered (some TPMS device in results)
    names = " ".join((d.get("name") or "").lower() for d in j["devices"])
    assert "tpms" in names or any("tpms" in (d.get("category") or "").lower() for d in j["devices"])


def test_rf_protocols_filter_band(s):
    r = s.get(f"{API}/rf/protocols", params={"band": "433 MHz ISM", "limit": 500}, timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["count"] > 0
    for d in j["devices"]:
        f = d.get("frequency")
        assert f is None or (400e6 <= f <= 470e6)


def test_rf_protocols_filter_category(s):
    # pick a category from stats
    cats = s.get(f"{API}/rf/stats", timeout=15).json().get("categories", {})
    cat = next(iter(cats.keys()))
    r = s.get(f"{API}/rf/protocols", params={"category": cat, "limit": 500}, timeout=15)
    assert r.status_code == 200
    j = r.json()
    for d in j["devices"]:
        assert d.get("category") == cat


# --- RF Sweep -------------------------------------------------------------
def test_rf_sweep_status(s):
    r = s.get(f"{API}/rf/sweep/status", timeout=15)
    assert r.status_code == 200
    j = r.json()
    assert j["running"] is False
    assert j["installed"] is False
    bands = j["bands"]
    for k in ("ism315", "ism433", "ism868", "ism915", "subghz"):
        assert k in bands


def test_rf_sweep_start_400_in_cloud(s):
    r = s.post(f"{API}/rf/sweep/start", json={"band": "ism433"}, timeout=15)
    assert r.status_code == 400, f"expected 400 in cloud, got {r.status_code}: {r.text}"
    body = r.text.lower()
    assert "rtl_power" in body and "introuvable" in body


def test_rf_sweep_stop_ok(s):
    r = s.post(f"{API}/rf/sweep/stop", timeout=15)
    assert r.status_code == 200
    assert r.json()["running"] is False


# --- No regression: other pages still load --------------------------------
@pytest.mark.parametrize("ep", [
    "/cells", "/tetra/status", "/hardware", "/capture/tools",
])
def test_no_regression(s, ep):
    r = s.get(f"{API}{ep}", timeout=15)
    assert r.status_code in (200, 204), f"{ep} → {r.status_code}"
