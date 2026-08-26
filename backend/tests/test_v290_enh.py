"""v2.9.0 enhancements: TMSI live feed bridge, target watcher, correlation + regression."""
import os, time, pytest, requests
from pathlib import Path

def _load_url():
    v = os.environ.get("REACT_APP_BACKEND_URL")
    if v:
        return v.rstrip("/")
    for line in Path("/app/frontend/.env").read_text().splitlines():
        if line.startswith("REACT_APP_BACKEND_URL="):
            return line.split("=", 1)[1].strip().rstrip("/")
    raise RuntimeError("REACT_APP_BACKEND_URL not set")

BASE = _load_url()


@pytest.fixture(scope="module")
def s():
    sess = requests.Session()
    sess.headers.update({"Content-Type": "application/json"})
    return sess


def _reset(s):
    s.post(f"{BASE}/api/tmsi/map/reset")
    s.delete(f"{BASE}/api/tmsi/map/target")


# --- live feed
def test_live_feed_structure(s):
    r = s.get(f"{BASE}/api/tmsi/map/live")
    assert r.status_code == 200
    d = r.json()
    for k in ("items", "count", "listening"):
        assert k in d
    assert isinstance(d["items"], list)


def test_live_feed_reflects_manual_observe(s):
    _reset(s)
    for t in ("dead0001", "dead0002"):
        assert s.post(f"{BASE}/api/tmsi/map/observe", json={"tmsi": t}).status_code == 200
    d = s.get(f"{BASE}/api/tmsi/map/live").json()
    norms = {i["norm"] for i in d["items"]}
    assert "dead0001" in norms and "dead0002" in norms
    for i in d["items"]:
        if i["norm"] in ("dead0001", "dead0002"):
            assert i["type"] == "tmsi"
            assert i["source"] == "manual"
    # listening false in cloud is EXPECTED
    assert d["listening"] in (True, False)


# --- target watcher
def test_target_empty_400(s):
    r = s.post(f"{BASE}/api/tmsi/map/target", json={"tmsi": ""})
    assert r.status_code == 400


def test_target_set_and_clear(s):
    _reset(s)
    r = s.post(f"{BASE}/api/tmsi/map/target", json={"tmsi": "abcd1234"})
    assert r.status_code == 200
    d = r.json()
    assert d["target"] == "abcd1234"
    assert d["watching"] is True
    assert d["target_alert_count"] == 0
    r = s.delete(f"{BASE}/api/tmsi/map/target")
    assert r.status_code == 200
    d = r.json()
    assert d["target"] is None
    assert d["watching"] is False


def test_target_alert_fires_on_repage(s):
    _reset(s)
    r = s.post(f"{BASE}/api/tmsi/map/target", json={"tmsi": "abcd1234"})
    assert r.status_code == 200
    # observe target -> watcher polls every 3s
    s.post(f"{BASE}/api/tmsi/map/observe", json={"tmsi": "abcd1234"})
    time.sleep(4.5)
    d = s.get(f"{BASE}/api/tmsi/map/status").json()
    assert d["target_alert_count"] >= 1, d
    assert d["target_alerts"][0]["tmsi"] == "abcd1234"
    s.delete(f"{BASE}/api/tmsi/map/target")


# --- correlation keys present
def test_status_correlation_keys(s):
    _reset(s)
    d = s.get(f"{BASE}/api/tmsi/map/status").json()
    for k in ("candidate_contexts", "target_context", "target", "target_alerts",
             "target_alert_count", "watching"):
        assert k in d


# --- regression set-intersection
def test_set_intersection_converges(s):
    _reset(s)
    rounds = [["aa11", "bb22", "cc33"], ["bb22", "cc33", "dd44"], ["cc33", "ee55"]]
    for tmsis in rounds:
        assert s.post(f"{BASE}/api/tmsi/map/round/start").status_code == 200
        for t in tmsis:
            s.post(f"{BASE}/api/tmsi/map/observe", json={"tmsi": t})
        assert s.post(f"{BASE}/api/tmsi/map/round/stop").status_code == 200
    d = s.get(f"{BASE}/api/tmsi/map/status").json()
    assert d["candidates"] == ["cc33"], d["candidates"]


# --- EAP round-trip regression
def test_eap_roundtrip(s):
    enc = s.post(f"{BASE}/api/tmsi/encode",
                 json={"imsi": "208150123456789", "key": "0000000000000000"})
    assert enc.status_code == 200
    pseudo = enc.json()["pseudonym"]
    dec = s.post(f"{BASE}/api/tmsi/decode",
                 json={"pseudonym": pseudo, "key": "0000000000000000"})
    assert dec.status_code == 200
    assert dec.json()["imsi"] == "208150123456789"


def test_version(s):
    r = s.get(f"{BASE}/api/version")
    assert r.status_code == 200
    assert r.json().get("version") == "2.9.0" or r.json() == "2.9.0"
