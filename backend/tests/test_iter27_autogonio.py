"""Iteration 27: auto-goniometry config+trigger + regressions."""
import os, time, requests, pytest

BASE = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE:
    # fallback read
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE = line.split("=", 1)[1].strip().rstrip("/")

API = BASE + "/api"


@pytest.fixture(scope="module")
def s():
    return requests.Session()


def test_version(s):
    r = s.get(f"{API}/version")
    assert r.status_code == 200
    assert r.json().get("version") == "2.9.0"


def test_reset(s):
    r = s.post(f"{API}/tmsi/map/reset")
    assert r.status_code == 200


def test_config_auto_gonio_on(s):
    r = s.post(f"{API}/tmsi/map/config", json={"auto_goniometry": True})
    assert r.status_code == 200, r.text
    st = s.get(f"{API}/tmsi/map/status").json()
    assert st.get("auto_goniometry") is True


def test_target_alert_with_gonio_msg(s):
    # reset + set config on
    s.post(f"{API}/tmsi/map/reset")
    s.post(f"{API}/tmsi/map/config", json={"auto_goniometry": True})
    # set target
    r = s.post(f"{API}/tmsi/map/target", json={"tmsi": "beef9999"})
    assert r.status_code == 200, r.text
    # observe → will trigger paging
    r = s.post(f"{API}/tmsi/map/observe", json={"tmsi": "beef9999"})
    assert r.status_code == 200
    # watcher polls every 3s
    time.sleep(5)
    st = s.get(f"{API}/tmsi/map/status").json()
    assert st.get("target_alert_count", 0) >= 1, f"no alerts: {st}"
    alerts = st.get("target_alerts", [])
    assert alerts, "target_alerts empty"
    first = alerts[0]
    assert isinstance(first.get("gonio_msg"), str) and first["gonio_msg"], f"no gonio_msg: {first}"
    # watching self-heals across polls
    assert st.get("watching") in (True, 1, "true")
    # poll again
    time.sleep(2)
    st2 = s.get(f"{API}/tmsi/map/status").json()
    assert st2.get("watching")


def test_config_auto_gonio_off(s):
    r = s.post(f"{API}/tmsi/map/config", json={"auto_goniometry": False})
    assert r.status_code == 200
    st = s.get(f"{API}/tmsi/map/status").json()
    assert st.get("auto_goniometry") is False


def test_delete_target(s):
    r = s.delete(f"{API}/tmsi/map/target")
    assert r.status_code == 200


def test_set_intersection(s):
    s.post(f"{API}/tmsi/map/reset")
    for lst in (["aa11", "bb22", "cc33"], ["bb22", "cc33", "dd44"], ["cc33", "ee55"]):
        s.post(f"{API}/tmsi/map/round/start")
        for t in lst:
            s.post(f"{API}/tmsi/map/observe", json={"tmsi": t})
        s.post(f"{API}/tmsi/map/round/stop")
    st = s.get(f"{API}/tmsi/map/status").json()
    cands = st.get("candidates", [])
    # candidates could be strings or dicts
    ids = [c if isinstance(c, str) else c.get("tmsi") for c in cands]
    assert any(str(x).startswith("cc") for x in ids), f"candidates={cands}"


def test_eap_roundtrip(s):
    payload = {"imsi": "208150123456789", "key": "0000000000000000"}
    r = s.post(f"{API}/tmsi/encode", json=payload)
    assert r.status_code == 200, r.text
    ps = r.json().get("pseudonym")
    assert ps
    r2 = s.post(f"{API}/tmsi/decode", json={"pseudonym": ps, "key": payload["key"]})
    assert r2.status_code == 200, r2.text
    dec = r2.json()
    assert dec.get("imsi") == payload["imsi"], dec
