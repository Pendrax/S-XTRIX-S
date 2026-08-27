"""Backend tests for the unified tactical tracker module (iter 29)."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")
API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    # cleanup
    try:
        s.delete(f"{API}/tracker/tracks", timeout=15)
        for z in s.get(f"{API}/tracker/zones", timeout=15).json().get("zones", []):
            s.delete(f"{API}/tracker/zones/{z['id']}", timeout=15)
    except Exception:
        pass
    yield s
    # teardown
    try:
        s.delete(f"{API}/tracker/tracks", timeout=15)
        for z in s.get(f"{API}/tracker/zones", timeout=15).json().get("zones", []):
            s.delete(f"{API}/tracker/zones/{z['id']}", timeout=15)
    except Exception:
        pass


def test_state_structure(client):
    r = client.get(f"{API}/tracker/state", timeout=20)
    assert r.status_code == 200
    d = r.json()
    for k in ("tracks", "zones", "events", "fused", "stats"):
        assert k in d, f"missing {k}"
    stats = d["stats"]
    for k in ("total", "locked", "fused_groups", "predicting", "by_kind", "by_source", "by_severity"):
        assert k in stats, f"missing stats.{k}"


def test_kalman_prediction(client):
    now = time.time()
    for i, lat in enumerate([48.8566, 48.8656, 48.8746]):
        r = client.post(f"{API}/tracker/ingest", json={"observations": [
            {"source": "adsb", "key": "TEST01", "kind": "aircraft", "label": "TEST01",
             "lat": lat, "lon": 2.3522, "ts": now + 2 * i}
        ]}, timeout=15)
        assert r.status_code == 200
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks = {t["id"]: t for t in st["tracks"]}
    ac = tracks.get("adsb:TEST01")
    assert ac is not None, "aircraft track missing"
    assert ac["speed_kmh"] > 100, f"expected speed>100 got {ac['speed_kmh']}"
    assert ac.get("heading") is not None
    assert ac.get("predicted") and ac["predicted"]["lat"] > ac["lat"], "predicted north expected"


def test_immobile_no_prediction(client):
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "manual", "key": "STATIC1", "kind": "rf", "label": "STATIC1",
         "lat": 40.0, "lon": 5.0, "ts": now}
    ]}, timeout=15)
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks = {t["id"]: t for t in st["tracks"]}
    s = tracks.get("manual:STATIC1")
    assert s is not None
    assert s.get("predicted") in (None, {}), f"immobile track should not have predicted got {s.get('predicted')}"


def test_fusion_multi_source(client):
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "ais", "key": "SHIP9", "kind": "ship", "label": "SHIP9",
         "lat": 48.9000, "lon": 2.4000, "ts": now}
    ]}, timeout=15)
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "sigint", "key": "RF9", "kind": "rf", "label": "RF9", "severity": "high",
         "lat": 48.90003, "lon": 2.40003, "ts": now}
    ]}, timeout=15)
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    assert st["stats"]["fused_groups"] >= 1
    # verify same group_id
    tracks = {t["id"]: t for t in st["tracks"]}
    gid_ais = tracks["ais:SHIP9"].get("group_id")
    gid_rf = tracks["sigint:RF9"].get("group_id")
    assert gid_ais is not None and gid_ais == gid_rf


def test_no_fusion_same_source(client):
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "adsb", "key": "AA1", "kind": "aircraft", "label": "AA1",
         "lat": 47.1, "lon": 3.1, "ts": now},
        {"source": "adsb", "key": "AA2", "kind": "aircraft", "label": "AA2",
         "lat": 47.10003, "lon": 3.10003, "ts": now}
    ]}, timeout=15)
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks = {t["id"]: t for t in st["tracks"]}
    g1 = tracks["adsb:AA1"].get("group_id")
    g2 = tracks["adsb:AA2"].get("group_id")
    # Same source => must not fuse
    assert not (g1 and g2 and g1 == g2), "same-source tracks should not fuse"


def test_geofencing(client):
    r = client.post(f"{API}/tracker/zones", json={
        "type": "circle", "name": "ZONE-TEST", "lat": 48.80, "lon": 2.30,
        "radius_m": 300, "alert_on": "both"}, timeout=15)
    assert r.status_code == 200
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "manual", "key": "INTRUDER", "kind": "rf", "label": "INTRUDER",
         "lat": 48.90, "lon": 2.50, "ts": now}]}, timeout=15)
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "manual", "key": "INTRUDER", "kind": "rf", "label": "INTRUDER",
         "lat": 48.8005, "lon": 2.3005, "ts": now + 1}]}, timeout=15)
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    enters = [e for e in st["events"] if e["type"] == "zone_enter"]
    assert any("ZONE-TEST" in e["message"] for e in enters)
    # exit
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "manual", "key": "INTRUDER", "kind": "rf", "label": "INTRUDER",
         "lat": 48.90, "lon": 2.50, "ts": now + 2}]}, timeout=15)
    st2 = client.get(f"{API}/tracker/state", timeout=15).json()
    exits = [e for e in st2["events"] if e["type"] == "zone_exit"]
    assert any("ZONE-TEST" in e["message"] for e in exits)


def test_lock_persistence(client):
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "adsb", "key": "LOCKME", "kind": "aircraft", "label": "LOCKME",
         "lat": 45.0, "lon": 5.0, "ts": now}]}, timeout=15)
    r = client.post(f"{API}/tracker/lock", json={"track_id": "adsb:LOCKME", "locked": True}, timeout=15)
    assert r.status_code == 200
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks = {t["id"]: t for t in st["tracks"]}
    assert tracks["adsb:LOCKME"]["locked"] is True
    # unlock
    client.post(f"{API}/tracker/lock", json={"track_id": "adsb:LOCKME", "locked": False}, timeout=15)
    st2 = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks2 = {t["id"]: t for t in st2["tracks"]}
    assert tracks2["adsb:LOCKME"]["locked"] is False


def test_analyze_gated_400(client):
    # Ollama absent in cloud => expect clean 400
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "adsb", "key": "AI1", "kind": "aircraft", "label": "AI1",
         "lat": 45.5, "lon": 5.5, "ts": now}]}, timeout=15)
    r = client.post(f"{API}/tracker/analyze", json={"track_id": "adsb:AI1"}, timeout=30)
    assert r.status_code in (400, 503), f"expected clean gated error got {r.status_code}"


def test_zones_crud(client):
    r = client.post(f"{API}/tracker/zones", json={
        "type": "circle", "name": "Z-CRUD", "lat": 44.0, "lon": 4.0,
        "radius_m": 500, "alert_on": "enter"}, timeout=15)
    assert r.status_code == 200
    zones = client.get(f"{API}/tracker/zones", timeout=15).json().get("zones", [])
    zid = next((z["id"] for z in zones if z["name"] == "Z-CRUD"), None)
    assert zid
    r2 = client.delete(f"{API}/tracker/zones/{zid}", timeout=15)
    assert r2.status_code == 200


def test_clear_tracks(client):
    now = time.time()
    client.post(f"{API}/tracker/ingest", json={"observations": [
        {"source": "manual", "key": "CLR1", "kind": "rf", "label": "CLR1",
         "lat": 41.0, "lon": 6.0, "ts": now}]}, timeout=15)
    r = client.delete(f"{API}/tracker/tracks", timeout=15)
    assert r.status_code == 200
    st = client.get(f"{API}/tracker/state", timeout=15).json()
    tracks = {t["id"]: t for t in st["tracks"]}
    assert "manual:CLR1" not in tracks


# Non-regression: existing endpoints still respond
@pytest.mark.parametrize("path", [
    "/status", "/adsb/aircraft", "/ais/ships",
])
def test_existing_endpoints(client, path):
    r = client.get(f"{API}{path}", timeout=20)
    # Accept 200 or 4xx clean, but not 5xx
    assert r.status_code < 500, f"{path} -> {r.status_code}"
