"""Backend tests for NEW iteration-4 features:
  A) Real-time GPS: GET /api/gps/live (gpsd fallback), POST /api/points source=gps
  B) Capture / grgsm_livemon endpoints + existing GSMTAP live streamer
"""
import os
import time
import pytest
import requests

def _load_backend_url():
    v = os.environ.get('REACT_APP_BACKEND_URL')
    if v:
        return v.rstrip('/')
    env_path = '/app/frontend/.env'
    if os.path.exists(env_path):
        for line in open(env_path):
            if line.startswith('REACT_APP_BACKEND_URL='):
                return line.split('=', 1)[1].strip().rstrip('/')
    raise RuntimeError("REACT_APP_BACKEND_URL not configured")

BASE_URL = _load_backend_url()
API = f"{BASE_URL}/api"

DEMO_SESSION_ID = "scan-test"


@pytest.fixture(scope="module")
def demo_session_id():
    r = requests.get(f"{API}/sessions", timeout=10)
    assert r.status_code == 200
    sessions = r.json()
    for s in sessions:
        if s.get("name") == "scan-test" or s.get("id") == DEMO_SESSION_ID:
            return s["id"]
    pytest.skip("Demo session 'scan-test' not present")


# ---------- A) GPS ----------
class TestGpsLive:
    def test_gps_live_returns_unavailable_in_cloud(self):
        t0 = time.time()
        r = requests.get(f"{API}/gps/live", timeout=5)
        elapsed = time.time() - t0
        assert r.status_code == 200
        data = r.json()
        assert data.get("available") is False
        assert data.get("source") == "gpsd"
        assert elapsed < 3.5, f"Expected <3.5s (gpsd timeout ~1.5s), got {elapsed:.2f}s"

    def test_post_point_source_gps(self, demo_session_id):
        payload = {"session_id": demo_session_id, "name": "TEST_gps_track",
                   "lat": 48.8566, "lon": 2.3522, "source": "gps", "accuracy_m": 12.5}
        r = requests.post(f"{API}/points", json=payload, timeout=10)
        assert r.status_code in (200, 201), r.text
        created = r.json()
        assert created.get("source") == "gps"
        assert abs(created["lat"] - 48.8566) < 1e-4
        # verify persisted
        gr = requests.get(f"{API}/sessions/{demo_session_id}/points", timeout=10)
        assert gr.status_code == 200
        pts = gr.json()
        assert any(p.get("source") == "gps" and p.get("name") == "TEST_gps_track" for p in pts)


# ---------- B) Capture / livemon ----------
class TestCaptureTools:
    def test_capture_tools_shape(self):
        r = requests.get(f"{API}/capture/tools", timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["livemon_available"] is False
        assert d["hardware_ready"] is False
        assert d["wireshark"] is False
        assert d["gsmtap_port"] == 4729
        assert isinstance(d.get("wireshark_hint"), str) and "gsmtap" in d["wireshark_hint"].lower()


class TestLivemon:
    def test_start_blocked_no_hardware(self, demo_session_id):
        r = requests.post(f"{API}/sessions/{demo_session_id}/livemon/start",
                          json={"arfcn": 45}, timeout=10)
        assert r.status_code == 400
        detail = r.json().get("detail", "")
        assert "RTL-SDR" in detail or "Matériel" in detail

    def test_status_not_running(self, demo_session_id):
        r = requests.get(f"{API}/sessions/{demo_session_id}/livemon/status", timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["running"] is False
        assert d["binary"] is None

    def test_stop_idempotent(self, demo_session_id):
        r1 = requests.post(f"{API}/sessions/{demo_session_id}/livemon/stop", timeout=10)
        r2 = requests.post(f"{API}/sessions/{demo_session_id}/livemon/stop", timeout=10)
        assert r1.status_code == 200 and r2.status_code == 200
        assert r2.json()["running"] is False


class TestSimulatedGsmtapLive:
    def test_simulated_live_start_status_stop(self, demo_session_id):
        # ensure clean state
        requests.post(f"{API}/sessions/{demo_session_id}/live/stop", timeout=10)
        # Start the session engine so observations flow (streamer only pushes NEW obs)
        session_was_running = False
        sinfo = requests.get(f"{API}/sessions/{demo_session_id}", timeout=10).json()
        if sinfo.get("status") != "running":
            requests.post(f"{API}/sessions/{demo_session_id}/start", timeout=10)
        else:
            session_was_running = True
        try:
            r = requests.post(f"{API}/sessions/{demo_session_id}/live/start",
                              json={"host": "127.0.0.1", "port": 4729}, timeout=10)
            assert r.status_code == 200, r.text
            assert r.json()["running"] is True
            # scan engine produces obs every ~2s, streamer polls every 1s
            time.sleep(8)
            st = requests.get(f"{API}/sessions/{demo_session_id}/live/status", timeout=10)
            assert st.status_code == 200
            d = st.json()
            assert d["running"] is True
            assert d.get("packets_sent", 0) > 0, f"No packets in 8s. state={d}"
            stop = requests.post(f"{API}/sessions/{demo_session_id}/live/stop", timeout=10)
            assert stop.status_code == 200
            assert stop.json()["running"] is False
        finally:
            if not session_was_running:
                requests.post(f"{API}/sessions/{demo_session_id}/stop", timeout=10)
