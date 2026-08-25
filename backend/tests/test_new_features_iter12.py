"""Backend tests for iteration 12: threat config, timeline, community map."""
import os
import pytest
import requests
from pathlib import Path

def _load_env():
    p = Path("/app/frontend/.env")
    for line in p.read_text().splitlines():
        if line.startswith("REACT_APP_BACKEND_URL="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("REACT_APP_BACKEND_URL not found")

BASE = _load_env().rstrip("/") + "/api"


@pytest.fixture(scope="module")
def s():
    return requests.Session()


# ---------------- Threat config ----------------
def test_threat_config_get(s):
    r = s.get(f"{BASE}/threat/config", timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d.keys()) >= {"weights", "levels", "params"}
    assert len(d["weights"]) == 8
    for k in ["no_encryption", "strong_signal", "lac_anomaly", "forced_reselection",
              "weak_neighbors", "flapping", "cell_barred", "low_confidence"]:
        assert k in d["weights"]
    for k in ["critique", "eleve", "moyen", "faible"]:
        assert k in d["levels"]
    for k in ["strong_signal_dbm", "cro_threshold", "mobile_spread_m", "spatial_cluster_m"]:
        assert k in d["params"]


def test_threat_config_set_clamp_and_persist(s):
    # reset first
    s.post(f"{BASE}/threat/config/reset", timeout=30)
    payload = {
        "weights": {"no_encryption": 200},  # will be clamped to 60
        "levels": {"critique": 70},
        "params": {"mobile_spread_m": 800, "spatial_cluster_m": 600},
    }
    r = s.post(f"{BASE}/threat/config", json=payload, timeout=30)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["weights"]["no_encryption"] == 60
    assert d["levels"]["critique"] == 70
    assert d["params"]["mobile_spread_m"] == 800
    assert d["params"]["spatial_cluster_m"] == 600
    # persistence
    r2 = s.get(f"{BASE}/threat/config", timeout=30)
    d2 = r2.json()
    assert d2["weights"]["no_encryption"] == 60
    assert d2["levels"]["critique"] == 70
    assert d2["params"]["mobile_spread_m"] == 800


def test_threat_config_reset(s):
    r = s.post(f"{BASE}/threat/config/reset", timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert d["weights"]["no_encryption"] == 30
    assert d["levels"]["critique"] == 65
    # verify via GET
    d2 = s.get(f"{BASE}/threat/config", timeout=30).json()
    assert d2["weights"]["no_encryption"] == 30
    assert d2["levels"]["critique"] == 65


# ---------------- Correlations & session threats include config ----------------
def test_campaign_correlation_has_config(s):
    r = s.get(f"{BASE}/correlations/campaign", timeout=60)
    assert r.status_code == 200
    d = r.json()
    assert "config" in d and "weights" in d["config"]


def test_session_threats_has_config(s):
    sessions = s.get(f"{BASE}/sessions", timeout=30).json()
    if not sessions:
        pytest.skip("no session")
    sid = sessions[0]["id"]
    r = s.get(f"{BASE}/sessions/{sid}/threats", timeout=60)
    assert r.status_code == 200
    d = r.json()
    assert "config" in d and "weights" in d["config"]


# ---------------- Timeline ----------------
def _validate_timeline(d):
    for k in ["start_epoch", "end_epoch", "cells", "activity", "buckets", "total"]:
        assert k in d, f"missing {k}"
    assert isinstance(d["cells"], list)
    assert isinstance(d["activity"], list)
    # If activity present, buckets == 48
    if d["activity"]:
        assert d["buckets"] == 48
        assert len(d["activity"]) == 48
        for a in d["activity"][:3]:
            assert "count" in a
    for c in d["cells"][:3]:
        for k in ["first_epoch", "level", "cell_key"]:
            assert k in c


def test_timeline_all(s):
    r = s.get(f"{BASE}/timeline", timeout=60)
    assert r.status_code == 200, r.text
    _validate_timeline(r.json())


def test_timeline_session(s):
    sessions = s.get(f"{BASE}/sessions", timeout=30).json()
    if not sessions:
        pytest.skip("no session")
    sid = sessions[0]["id"]
    r = s.get(f"{BASE}/sessions/{sid}/timeline", timeout=60)
    assert r.status_code == 200, r.text
    _validate_timeline(r.json())


# ---------------- Community ----------------
def test_community_map(s):
    r = s.get(f"{BASE}/community/map", timeout=60)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ["total_cells", "sessions_total", "positioned", "by_operator", "cells"]:
        assert k in d
    assert isinstance(d["cells"], list)
    # sorted desc by reliability
    rels = [c["reliability"] for c in d["cells"]]
    assert rels == sorted(rels, reverse=True)
    for c in d["cells"][:5]:
        for k in ["reliability", "sessions", "observation_count", "positions"]:
            assert k in c
        assert 0 <= c["reliability"] <= 100
