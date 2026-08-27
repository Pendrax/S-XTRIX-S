"""Iter 28 — Backend tests for ADS-B / AIS / Survey / GNSS ingest modules."""
import os
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/") + "/api"
S = requests.Session()
S.headers.update({"Content-Type": "application/json"})


# ---------------- ADS-B ----------------
class TestAdsb:
    def test_status(self):
        r = S.get(f"{BASE}/adsb/status", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["running"] is False
        assert d["installed"] is False

    def test_start_400(self):
        r = S.post(f"{BASE}/adsb/start", json={}, timeout=15)
        assert r.status_code == 400

    def test_ingest_and_data(self):
        S.delete(f"{BASE}/adsb/aircraft", timeout=15)
        sbs = "MSG,3,1,1,4CA1FA,1,2016/06/03,10:00:00.000,2016/06/03,10:00:00.000,AFR123,37000,450,270,48.85,2.35,0,7000,0,0,0,0"
        r = S.post(f"{BASE}/adsb/ingest", json={"sbs": sbs}, timeout=15)
        assert r.status_code == 200
        assert r.json().get("accepted") == 1
        r = S.get(f"{BASE}/adsb/aircraft", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["count"] == 1
        assert d["with_position"] == 1
        ac = d["aircraft"][0]
        assert ac["callsign"] == "AFR123"
        assert abs(ac["lat"] - 48.85) < 1e-6
        assert abs(ac["lon"] - 2.35) < 1e-6
        assert ac["alt_ft"] == 37000

    def test_clear(self):
        r = S.delete(f"{BASE}/adsb/aircraft", timeout=15)
        assert r.status_code == 200
        r = S.get(f"{BASE}/adsb/aircraft", timeout=15)
        assert r.json()["count"] == 0


# ---------------- AIS ----------------
class TestAis:
    def test_status(self):
        r = S.get(f"{BASE}/ais/status", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["installed"] is False

    def test_start_400(self):
        r = S.post(f"{BASE}/ais/start", json={}, timeout=15)
        assert r.status_code == 400

    def test_ingest_and_data(self):
        S.delete(f"{BASE}/ais/ships", timeout=15)
        nmea = "!AIVDM,1,1,,B,15M67FC000G?ufbE`FepT@3n00Sa,0*5C"
        r = S.post(f"{BASE}/ais/ingest", json={"nmea": nmea}, timeout=15)
        assert r.status_code == 200
        assert r.json().get("accepted") == 1
        r = S.get(f"{BASE}/ais/ships", timeout=15)
        d = r.json()
        assert d["count"] == 1
        sh = d["ships"][0]
        assert sh["mmsi"] == "366053209"
        assert sh["lat"] is not None and abs(sh["lat"] - 37.80) < 0.5
        assert sh["lon"] is not None and abs(sh["lon"] - (-122.34)) < 0.5

    def test_clear(self):
        r = S.delete(f"{BASE}/ais/ships", timeout=15)
        assert r.status_code == 200
        assert S.get(f"{BASE}/ais/ships", timeout=15).json()["count"] == 0


# ---------------- Survey ----------------
class TestSurvey:
    def test_status(self):
        r = S.get(f"{BASE}/survey/status", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["installed"] is False
        assert "backends" in d
        assert d.get("wide_bands")

    def test_start_400(self):
        r = S.post(f"{BASE}/survey/start", json={"device": "rtl-sdr"}, timeout=15)
        assert r.status_code == 400

    def test_ingest_and_data(self):
        row = "2016-06-03, 10:00:00, 100000000, 100005000, 1000.0, 100, -60, -58, -20, -59, -61"
        for _ in range(2):
            r = S.post(f"{BASE}/survey/ingest", json={"csv": row}, timeout=15)
            assert r.status_code == 200
        r = S.get(f"{BASE}/survey/data", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d.get("spectrum"), f"spectrum empty: {d}"
        assert d.get("floor_dbm") is not None
        emitters = d.get("emitters") or []
        assert len(emitters) >= 1, f"no emitters: {d}"


# ---------------- GNSS (last — shared state) ----------------
class TestGnssZ:
    def test_status(self):
        r = S.get(f"{BASE}/gnss/status", timeout=15)
        assert r.status_code == 200
        assert r.json()["installed"] is False

    def test_start_400(self):
        r = S.post(f"{BASE}/gnss/start", json={}, timeout=15)
        assert r.status_code == 400

    def test_ingest_and_jamming(self):
        samples = [{"power_dbm": -50, "floor_dbm": -70} for _ in range(8)]
        samples.append({"power_dbm": -37, "floor_dbm": -70})
        r = S.post(f"{BASE}/gnss/ingest", json={"samples": samples}, timeout=15)
        assert r.status_code == 200
        r = S.get(f"{BASE}/gnss/data", timeout=15)
        assert r.status_code == 200
        d = r.json()
        # baseline should have learned around -50
        assert d.get("baseline_dbm") is not None
        assert abs(d["baseline_dbm"] - (-50)) < 5
        assert d.get("status") == "jamming", f"status={d.get('status')} full={d}"
        assert len(d.get("alerts") or []) >= 1


# ---------------- Non-regression ----------------
def test_version():
    r = S.get(f"{BASE}/version", timeout=15)
    assert r.status_code == 200
    assert r.json().get("version") == "2.11.0"
