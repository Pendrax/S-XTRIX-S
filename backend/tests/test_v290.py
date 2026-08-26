"""Backend tests for v2.9.0 features: EAP TMSI, mapper, surveillance, SDR, GopherTrunk."""
import os
import requests
import pytest

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://rf-cell-mapper.preview.emergentagent.com').rstrip('/')
API = f"{BASE_URL}/api"


# --- Version ---
def test_version():
    r = requests.get(f"{API}/version", timeout=15)
    assert r.status_code == 200
    assert r.json().get("version") == "2.9.0"


# --- EAP TMSI encode/decode ---
class TestEapTmsi:
    IMSI = "208150123456789"
    KEY = "0000000000000000"

    def test_encode(self):
        r = requests.post(f"{API}/tmsi/encode", json={"imsi": self.IMSI, "key": self.KEY}, timeout=15)
        assert r.status_code == 200
        p = r.json().get("pseudonym")
        assert isinstance(p, str) and len(p) > 0
        # persist for later test
        TestEapTmsi.pseudo = p

    def test_roundtrip(self):
        enc = requests.post(f"{API}/tmsi/encode", json={"imsi": self.IMSI, "key": self.KEY}, timeout=15).json()
        p = enc["pseudonym"]
        r = requests.post(f"{API}/tmsi/decode", json={"pseudonym": p, "key": self.KEY}, timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert data.get("imsi") == self.IMSI
        assert data.get("valid") is True

    def test_bad_pseudonym(self):
        r = requests.post(f"{API}/tmsi/decode", json={"pseudonym": "xx", "key": self.KEY}, timeout=15)
        assert r.status_code == 400

    def test_bad_key(self):
        r = requests.post(f"{API}/tmsi/decode", json={"pseudonym": "AAeCXvecP0xrn2gro3/WAFU", "key": "short"}, timeout=15)
        assert r.status_code == 400


# --- TMSI mapper ---
class TestTmsiMapper:
    def test_full_flow(self):
        assert requests.post(f"{API}/tmsi/map/reset", timeout=15).status_code == 200
        rounds = [
            ['aaaa1111', 'bbbb2222', 'cccc3333'],
            ['bbbb2222', 'cccc3333', 'dddd4444'],
            ['cccc3333', 'eeee5555'],
        ]
        for tmsis in rounds:
            assert requests.post(f"{API}/tmsi/map/round/start", timeout=15).status_code == 200
            r = requests.post(f"{API}/tmsi/map/observe", json={"tmsi": tmsis}, timeout=15)
            assert r.status_code == 200
            assert requests.post(f"{API}/tmsi/map/round/stop", timeout=15).status_code == 200
        st = requests.get(f"{API}/tmsi/map/status", timeout=15).json()
        assert st.get("round_count") == 3
        assert st.get("candidates") == ["cccc3333"]

    def test_double_start_400(self):
        requests.post(f"{API}/tmsi/map/reset", timeout=15)
        requests.post(f"{API}/tmsi/map/round/start", timeout=15)
        r = requests.post(f"{API}/tmsi/map/round/start", timeout=15)
        assert r.status_code == 400
        requests.post(f"{API}/tmsi/map/round/stop", timeout=15)

    def test_stop_without_active_400(self):
        requests.post(f"{API}/tmsi/map/reset", timeout=15)
        r = requests.post(f"{API}/tmsi/map/round/stop", timeout=15)
        assert r.status_code == 400


# --- Surveillance ---
class TestSurveillance:
    def test_ingest_and_detect(self):
        signals = [{"freq_mhz": 925.0 + i, "peak_dbm": -60} for i in range(45)]
        signals.append({"freq_mhz": 1800.5, "peak_dbm": -15})
        r = requests.post(f"{API}/surveillance/ingest", json={"signals": signals}, timeout=20)
        assert r.status_code == 200
        data = r.json()
        dets = data.get("detections", [])
        assert len(dets) >= 2
        types = [d.get("type") for d in dets]
        assert "active_probe" in types
        assert any(t in types for t in ("sequential_scan", "random_scan"))

    def test_list_detections(self):
        r = requests.get(f"{API}/surveillance/detections", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d.get("count", 0) >= 2
        assert "by_type" in d and "devices" in d
        devs = d.get("devices", [])
        # devices might be list of dicts or ids
        found = False
        for x in devs:
            did = x.get("device_id") if isinstance(x, dict) else x
            if isinstance(did, str) and did.startswith("RF_SCAN_"):
                found = True
                break
        assert found, f"No RF_SCAN_ device found: {devs}"

    def test_start_gated_400(self):
        r = requests.post(f"{API}/surveillance/start", json={}, timeout=15)
        assert r.status_code == 400

    def test_config_persist(self):
        r = requests.post(f"{API}/surveillance/config", json={"device": "hackrf", "bands": ["lte_b8_dl"]}, timeout=15)
        assert r.status_code == 200

    def test_clear(self):
        r = requests.delete(f"{API}/surveillance/detections", timeout=15)
        assert r.status_code in (200, 204)


# --- SDR backends ---
class TestSdr:
    def test_backends(self):
        r = requests.get(f"{API}/sdr/backends", timeout=15)
        assert r.status_code == 200
        d = r.json()
        backends = d.get("backends", [])
        ids = [b.get("id") for b in backends]
        for expected in ["rtl-sdr", "hackrf", "usrp", "bladerf", "airspy", "lime"]:
            assert expected in ids, f"Missing backend {expected}"
        for b in backends:
            assert "available" in b
        wb = d.get("wide_bands", {}) or d.get("wideBands", {}) or d.get("bands", {})
        # be tolerant on key naming
        assert any(k in str(wb) for k in ["lte_b8_dl", "lte_b3_dl", "nr_n78"])

    def test_sweep_status(self):
        r = requests.get(f"{API}/rf/sweep/status", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "backends" in d
        assert "device" in d
        assert "bands" in d
        assert "lte_b8_dl" in str(d.get("bands"))

    def test_sweep_start_gated(self):
        r = requests.post(f"{API}/rf/sweep/start", json={"device": "hackrf", "band": "lte_b8_dl"}, timeout=15)
        assert r.status_code == 400


# --- GopherTrunk tg-locations ---
class TestGopherTrunk:
    def test_crud(self):
        r = requests.post(f"{API}/gophertrunk/tg-locations",
                          json={"tg": "101", "lat": 48.85, "lon": 2.35, "label": "Police"}, timeout=15)
        assert r.status_code == 200
        d = r.json()
        locs = d.get("locations", {})
        assert "101" in locs
        assert locs["101"]["lat"] == 48.85
        assert locs["101"]["lon"] == 2.35

        g = requests.get(f"{API}/gophertrunk/tg-locations", timeout=15)
        assert g.status_code == 200
        assert "101" in g.json().get("locations", {})

        dl = requests.delete(f"{API}/gophertrunk/tg-locations/101", timeout=15)
        assert dl.status_code in (200, 204)

        g2 = requests.get(f"{API}/gophertrunk/tg-locations", timeout=15)
        assert "101" not in g2.json().get("locations", {})

    def test_missing_coords_400(self):
        r = requests.post(f"{API}/gophertrunk/tg-locations", json={"tg": "999"}, timeout=15)
        assert r.status_code == 400
