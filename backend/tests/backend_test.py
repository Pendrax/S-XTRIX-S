"""End-to-end backend API tests for SDR Passive Recon."""
import io
import os
import time
import struct
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    # Read from frontend env as fallback
    try:
        with open("/app/frontend/.env") as f:
            for line in f:
                if line.startswith("REACT_APP_BACKEND_URL="):
                    BASE_URL = line.split("=", 1)[1].strip().rstrip("/")
                    break
    except Exception:
        pass

API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="module")
def session_id(client):
    """Create a fresh session with a measurement point and yield its id.

    Cleans up at end.
    """
    payload = {
        "name": "TEST_pytest_session",
        "bands": ["GSM900"],
        "measurement_point": {"name": "TEST_point", "lat": 48.8566, "lon": 2.3522},
    }
    r = client.post(f"{API}/sessions", json=payload)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    yield sid
    # cleanup
    try:
        client.delete(f"{API}/sessions/{sid}")
    except Exception:
        pass


# ---------------- Health / hardware ----------------
def test_root(client):
    r = client.get(f"{API}/")
    assert r.status_code == 200
    assert r.json().get("status") == "ok"


def test_hardware(client):
    r = client.get(f"{API}/hardware")
    assert r.status_code == 200
    data = r.json()
    assert data["rtl_sdr"]["detected"] is False
    assert "MockRTLSDR" in data["rtl_sdr"]["adapter"]
    assert data["gsmtap_port"] == 4729


# ---------------- Sessions ----------------
def test_session_created_and_listed(client, session_id):
    r = client.get(f"{API}/sessions")
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()]
    assert session_id in ids


def test_session_get_returns_point(client, session_id):
    r = client.get(f"{API}/sessions/{session_id}")
    assert r.status_code == 200
    data = r.json()
    assert data["session"]["id"] == session_id
    assert len(data["points"]) >= 1
    assert data["points"][0]["lat"] == 48.8566


# ---------------- Scan lifecycle ----------------
@pytest.fixture(scope="module")
def scanned_session(client, session_id):
    r = client.post(f"{API}/sessions/{session_id}/start")
    assert r.status_code == 200
    # Wait for scan engine to generate observations
    time.sleep(8)
    yield session_id
    client.post(f"{API}/sessions/{session_id}/stop")


def test_scan_produces_observations(client, scanned_session):
    r = client.get(f"{API}/sessions/{scanned_session}/observations?limit=200")
    assert r.status_code == 200
    obs = r.json()
    assert len(obs) >= 1, "Scan engine produced no observations after 8s"
    o = obs[0]
    for k in ("arfcn", "cell_id", "lac", "mcc", "mnc", "power_dbm", "operator"):
        assert k in o, f"missing {k}"


def test_scan_produces_cells(client, scanned_session):
    r = client.get(f"{API}/cells?session_id={scanned_session}")
    assert r.status_code == 200
    cells = r.json()
    assert len(cells) >= 1
    c = cells[0]
    assert "cell_key" in c
    assert "confidence" in c
    assert c["status"] in ("active", "lost")


def test_scan_produces_events(client, scanned_session):
    r = client.get(f"{API}/events?session_id={scanned_session}")
    assert r.status_code == 200
    events = r.json()
    assert len(events) >= 1
    types = {e["type"] for e in events}
    assert "new_cell" in types


def test_session_summary(client, scanned_session):
    r = client.get(f"{API}/sessions/{scanned_session}/summary")
    assert r.status_code == 200
    d = r.json()
    for k in ("cells_total", "cells_active", "cells_lost", "by_operator", "stats"):
        assert k in d
    assert d["cells_total"] >= 1


def test_cell_detail_and_power(client, scanned_session):
    cells = client.get(f"{API}/cells?session_id={scanned_session}").json()
    assert cells
    ckey = cells[0]["cell_key"]
    r = client.get(f"{API}/cells/{ckey}")
    assert r.status_code == 200
    detail = r.json()
    assert "enrichment" in detail
    assert "confidence" in detail
    r2 = client.get(f"{API}/cells/{ckey}/power")
    assert r2.status_code == 200
    series = r2.json()
    assert isinstance(series, list) and len(series) >= 1
    assert "power_dbm" in series[0]


def test_cells_filtering(client, scanned_session):
    cells = client.get(f"{API}/cells?session_id={scanned_session}").json()
    op = cells[0]["operator"]
    arfcn = cells[0]["arfcn"]
    r = client.get(f"{API}/cells?session_id={scanned_session}&operator={op}&status=active&arfcn={arfcn}&min_confidence=0.0")
    assert r.status_code == 200
    assert all(c["operator"] == op for c in r.json())


def test_events_filtering(client, scanned_session):
    r = client.get(f"{API}/events?session_id={scanned_session}&type=new_cell")
    assert r.status_code == 200
    assert all(e["type"] == "new_cell" for e in r.json())


# ---------------- Measurement points ----------------
def test_add_point(client, session_id):
    r = client.post(f"{API}/points", json={
        "session_id": session_id, "name": "TEST_extra", "lat": 48.86, "lon": 2.35})
    assert r.status_code == 200
    assert r.json()["session_id"] == session_id
    pts = client.get(f"{API}/sessions/{session_id}/points").json()
    assert any(p["name"] == "TEST_extra" for p in pts)


# ---------------- Stop ----------------
def test_stop_session(client, scanned_session):
    r = client.post(f"{API}/sessions/{scanned_session}/stop")
    assert r.status_code == 200
    assert r.json()["status"] == "stopped"
    # verify in list
    time.sleep(0.5)
    lst = client.get(f"{API}/sessions").json()
    s = next(x for x in lst if x["id"] == scanned_session)
    assert s["status"] == "stopped"


# ---------------- PCAP export ----------------
def test_pcap_export_and_download(client, scanned_session):
    r = client.post(f"{API}/sessions/{scanned_session}/export/pcap")
    assert r.status_code == 200, r.text
    art = r.json()
    assert art["type"] == "pcap"
    assert art["packets"] >= 1
    aid = art["id"]

    arts = client.get(f"{API}/sessions/{scanned_session}/artifacts").json()
    assert any(a["id"] == aid for a in arts)

    dl = client.get(f"{API}/artifacts/{aid}/download")
    assert dl.status_code == 200
    content = dl.content
    assert len(content) > 24
    magic = struct.unpack("<I", content[:4])[0]
    # tcpdump pcap magic
    assert magic in (0xa1b2c3d4, 0xd4c3b2a1)


# ---------------- Live GSMTAP ----------------
def test_live_gsmtap_flow(client, scanned_session):
    r = client.post(f"{API}/sessions/{scanned_session}/live/start",
                    json={"host": "127.0.0.1", "port": 4729})
    assert r.status_code == 200
    assert r.json()["running"] is True

    # session must be running to produce new obs; restart scan
    client.post(f"{API}/sessions/{scanned_session}/start")
    time.sleep(5)

    st = client.get(f"{API}/sessions/{scanned_session}/live/status").json()
    assert st["running"] is True
    # packets_sent may still be 0 if no new obs; try more time
    if st["packets_sent"] == 0:
        time.sleep(5)
        st = client.get(f"{API}/sessions/{scanned_session}/live/status").json()
    assert st["packets_sent"] >= 1, f"live packets_sent stayed 0: {st}"

    stop = client.post(f"{API}/sessions/{scanned_session}/live/stop")
    assert stop.status_code == 200
    assert stop.json()["running"] is False
    client.post(f"{API}/sessions/{scanned_session}/stop")


# ---------------- Import ----------------
def test_import_csv(client, session_id):
    csv = (
        "arfcn,mcc,mnc,lac,cell_id,power,frequency\n"
        "45,208,10,12345,54321,-72,943.0\n"
        "50,208,15,22345,64321,-80,944.0\n"
    )
    files = {"file": ("import.csv", io.BytesIO(csv.encode()), "text/csv")}
    # requests does not send JSON content-type on multipart
    r = requests.post(f"{API}/sessions/{session_id}/import", files=files)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["imported"] == 2

    # verify observations exist
    obs = client.get(f"{API}/sessions/{session_id}/observations?limit=50").json()
    assert any(o["arfcn"] == 45 and o["mcc"] == 208 for o in obs)


# ---------------- Compare sessions ----------------
def test_compare(client, session_id):
    # create session B with an overlapping CSV import
    r = client.post(f"{API}/sessions", json={"name": "TEST_compare_B", "bands": ["GSM900"],
                                              "measurement_point": {"lat": 48.85, "lon": 2.35}})
    b_id = r.json()["id"]
    csv = ("arfcn,mcc,mnc,lac,cell_id,power,frequency\n"
           "45,208,10,12345,54321,-70,943.0\n"          # overlap
           "77,208,20,33333,44444,-85,948.0\n")         # only B
    files = {"file": ("b.csv", io.BytesIO(csv.encode()), "text/csv")}
    requests.post(f"{API}/sessions/{b_id}/import", files=files)

    r = client.get(f"{API}/compare?session_a={session_id}&session_b={b_id}")
    assert r.status_code == 200
    d = r.json()
    assert "208-10-12345-54321" in d["common"]
    assert "208-20-33333-44444" in d["only_b"]

    client.delete(f"{API}/sessions/{b_id}")
