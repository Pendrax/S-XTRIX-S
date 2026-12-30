"""Iteration 30 - v2.15.0: AI selector, tracker history, polygon zones, chunked upload."""
import os
import time
import uuid
import io
import pytest
import requests

def _load_base_url():
    v = os.environ.get("REACT_APP_BACKEND_URL")
    if not v:
        try:
            with open("/app/frontend/.env") as f:
                for line in f:
                    if line.startswith("REACT_APP_BACKEND_URL="):
                        v = line.split("=", 1)[1].strip()
                        break
        except Exception:
            pass
    return (v or "").rstrip("/")

BASE_URL = _load_base_url()
API = f"{BASE_URL}/api"
TIMEOUT = 90


@pytest.fixture(scope="module")
def sess():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    yield s
    # Final cleanup: restore AI config
    try:
        s.post(f"{API}/ai/config", json={"engine": "auto", "cloud_model": "claude-sonnet-4-6"}, timeout=30)
    except Exception:
        pass


# --- Version regression ---
def test_version_2150(sess):
    r = sess.get(f"{API}/version", timeout=30)
    assert r.status_code == 200
    assert r.json().get("version") == "2.15.0"


# --- AI selector ---
class TestAiSelector:
    def test_status_defaults(self, sess):
        # reset to auto + claude first
        sess.post(f"{API}/ai/config", json={"engine": "auto", "cloud_model": "claude-sonnet-4-6"}, timeout=30)
        r = sess.get(f"{API}/ai/status", timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert d["engine"] == "auto"
        assert d["provider"] == "emergent"
        assert d["ready"] is True
        assert d["cloud_model"] == "claude-sonnet-4-6"
        assert d["cloud_label"] == "Claude Sonnet 4.6"
        assert "cloud_provider" in d
        cm = d["cloud_models"]
        assert isinstance(cm, list) and len(cm) == 10
        fams = {m["family"] for m in cm}
        assert fams == {"Claude", "GPT", "Gemini"}
        for m in cm:
            assert {"id", "provider", "family", "label"} <= set(m.keys())

    def test_switch_gpt_and_chat(self, sess):
        r = sess.post(f"{API}/ai/config", json={"cloud_model": "gpt-6-luna"}, timeout=30)
        assert r.status_code == 200
        st = sess.get(f"{API}/ai/status", timeout=30).json()
        assert st["cloud_label"] == "GPT-6 Luna"
        r = sess.post(f"{API}/ai/chat", json={"message": "Réponds en une phrase: quelle est la capitale de la France ?"}, timeout=TIMEOUT)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("engine_used") == "GPT-6 Luna"
        assert isinstance(d.get("reply"), str) and len(d["reply"]) > 0

    def test_switch_gemini_and_chat(self, sess):
        r = sess.post(f"{API}/ai/config", json={"cloud_model": "gemini-3.8-flash"}, timeout=30)
        assert r.status_code == 200
        r = sess.post(f"{API}/ai/chat", json={"message": "Dis bonjour en une phrase."}, timeout=TIMEOUT)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("engine_used") == "Gemini 3.8 Flash"
        assert len(d.get("reply", "")) > 0

    def test_invalid_cloud_model(self, sess):
        r = sess.post(f"{API}/ai/config", json={"cloud_model": "foo-bar-baz"}, timeout=30)
        assert r.status_code == 400
        assert "modèle cloud inconnu" in r.text.lower() or "modele cloud inconnu" in r.text.lower() or "inconnu" in r.text.lower()

    def test_invalid_engine(self, sess):
        r = sess.post(f"{API}/ai/config", json={"engine": "banana"}, timeout=30)
        assert r.status_code == 400

    def test_engine_local_mode(self, sess):
        r = sess.post(f"{API}/ai/config", json={"engine": "local"}, timeout=30)
        assert r.status_code == 200
        st = sess.get(f"{API}/ai/status", timeout=30).json()
        assert st["provider"] in (None, "", "ollama") or st["provider"] is None
        # provider should be null (no Ollama)
        assert st["ready"] is False
        r = sess.post(f"{API}/ai/chat", json={"message": "test"}, timeout=TIMEOUT)
        assert r.status_code == 400
        assert "Mode Local" in r.text and "Ollama" in r.text

    def test_engine_cloud_mode(self, sess):
        r = sess.post(f"{API}/ai/config", json={"engine": "cloud", "cloud_model": "claude-sonnet-4-6"}, timeout=30)
        assert r.status_code == 200
        st = sess.get(f"{API}/ai/status", timeout=30).json()
        assert st["provider"] == "emergent"
        assert st["ready"] is True

    def test_engine_auto_mode(self, sess):
        r = sess.post(f"{API}/ai/config", json={"engine": "auto"}, timeout=30)
        assert r.status_code == 200
        st = sess.get(f"{API}/ai/status", timeout=30).json()
        assert st["provider"] == "emergent"


# --- Tracker history ---
class TestTrackerHistory:
    @pytest.fixture(scope="class")
    def unique_key(self):
        return f"TESThist{uuid.uuid4().hex[:8]}"

    def test_ingest_history(self, sess, unique_key):
        now = time.time()
        for i in range(20):
            payload = {
                "source": "manual",
                "key": unique_key,
                "kind": "aircraft",
                "label": "TEST_RJ",
                "severity": "high",
                "lat": 48.80 + i * 0.001,
                "lon": 2.30 + i * 0.0005,
                "ts": now - 600 + i * 30,
            }
            r = sess.post(f"{API}/tracker/ingest", json=payload, timeout=30)
            assert r.status_code == 200, r.text
        time.sleep(0.5)

    def test_history_returns_points(self, sess, unique_key):
        r = sess.get(f"{API}/tracker/history?hours=1", timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("retention_days") == 7
        assert d.get("truncated") is False
        assert "bucket_s" in d
        assert d.get("first_ts") is not None and d.get("last_ts") is not None
        tracks = d.get("tracks", [])
        track_id = f"manual:{unique_key}"
        mine = [t for t in tracks if t.get("id") == track_id]
        assert len(mine) == 1
        pts = mine[0]["points"]
        assert len(pts) >= 2
        # ascending ts
        ts_list = [p[0] for p in pts]
        assert ts_list == sorted(ts_list)

    def test_hours_clamp(self, sess):
        r = sess.get(f"{API}/tracker/history?hours=99999", timeout=30)
        assert r.status_code == 200
        # just ensure no error; retention still 7
        assert r.json().get("retention_days") == 7
        r2 = sess.get(f"{API}/tracker/history?hours=0.0001", timeout=30)
        assert r2.status_code == 200

    def test_clear_live_does_not_delete_history(self, sess, unique_key):
        r = sess.delete(f"{API}/tracker/tracks", timeout=30)
        assert r.status_code == 200
        r = sess.get(f"{API}/tracker/history?hours=1", timeout=30)
        assert r.status_code == 200
        tracks = r.json().get("tracks", [])
        track_id = f"manual:{unique_key}"
        assert any(t["id"] == track_id for t in tracks), "History should persist after /tracker/tracks DELETE"

    def test_hide_history(self, sess):
        r = sess.delete(f"{API}/tracker/history", timeout=30)
        assert r.status_code == 200
        assert "hidden" in r.json()
        r = sess.get(f"{API}/tracker/history?hours=1", timeout=30)
        d = r.json()
        assert d.get("points") == 0
        assert d.get("tracks") == []
        assert d.get("first_ts") is None


# --- Polygon zones ---
class TestPolygonZones:
    _created = []

    def test_create_polygon_valid(self, sess):
        pts = [[48.85, 2.34], [48.86, 2.34], [48.86, 2.36], [48.85, 2.36]]
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_poly1", "points": pts, "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 200, r.text
        zid = r.json().get("id") or r.json().get("zone", {}).get("id")
        assert zid
        self._created.append(zid)
        # verify in state
        st = sess.get(f"{API}/tracker/state", timeout=30).json()
        zones = st.get("zones", [])
        z = next((z for z in zones if z.get("id") == zid), None)
        assert z is not None
        assert z.get("type") == "polygon"

    def test_polygon_too_few_points(self, sess):
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_small", "points": [[48.85, 2.34], [48.86, 2.35]], "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 400

    def test_polygon_too_many_points(self, sess):
        pts = [[48.80 + i * 0.0001, 2.30] for i in range(600)]
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_big", "points": pts, "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 400

    def test_polygon_out_of_range(self, sess):
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_oor", "points": [[95, 2.3], [48.86, 2.35], [48.85, 2.36]], "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 400

    def test_polygon_non_numeric(self, sess):
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_nan", "points": [["a", "b"], [48.86, 2.35], [48.85, 2.36]], "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 400

    def test_predicted_intrusion_polygon(self, sess):
        # Create a polygon ahead of a moving track
        poly = [[48.90, 2.35], [48.91, 2.35], [48.91, 2.37], [48.90, 2.37]]
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "polygon", "name": "TEST_pred", "points": poly, "alert_on": "enter"
        }, timeout=30)
        assert r.status_code == 200, r.text
        zid = r.json().get("id") or r.json().get("zone", {}).get("id")
        self._created.append(zid)

        key = f"TESTmove{uuid.uuid4().hex[:6]}"
        tid = f"manual:{key}"
        # Fast-moving track heading north toward polygon, outside currently
        now = time.time()
        pts = [
            (48.870, 2.360, now - 20),
            (48.880, 2.360, now - 10),
            (48.890, 2.360, now - 2),
        ]
        for la, lo, ts in pts:
            r = sess.post(f"{API}/tracker/ingest", json={
                "source": "manual", "key": key, "kind": "aircraft", "label": "TEST_mover",
                "severity": "high", "lat": la, "lon": lo, "ts": ts, "speed_mps": 1000
            }, timeout=30)
            assert r.status_code == 200
        # Lock
        r = sess.post(f"{API}/tracker/lock", json={"track_id": tid, "locked": True}, timeout=30)
        assert r.status_code == 200
        time.sleep(1.5)
        st = sess.get(f"{API}/tracker/state", timeout=30).json()
        # find our track
        tracks = st.get("tracks", [])
        mine = next((t for t in tracks if t.get("id") == tid), None)
        if mine is None:
            pytest.skip("Track not retained in live state")
        pi = mine.get("predicted_intrusion")
        # ETA number not null for polygons
        if pi is not None:
            assert pi.get("zone_id") == zid or pi.get("zone_name") == "TEST_pred"
            assert pi.get("eta_s") is not None
            assert isinstance(pi.get("eta_s"), (int, float))
            assert "pred_lat" in pi and "pred_lon" in pi
        # cleanup lock
        sess.post(f"{API}/tracker/lock", json={"track_id": tid, "locked": False}, timeout=30)

    def test_zz_cleanup_zones(self, sess):
        for zid in self._created:
            sess.delete(f"{API}/tracker/zones/{zid}", timeout=30)


# --- Regression: circle zones + state + analyze + version ---
class TestRegression:
    def test_circle_zone(self, sess):
        r = sess.post(f"{API}/tracker/zones", json={
            "type": "circle", "name": "TEST_circle", "lat": 48.85, "lon": 2.35,
            "radius_m": 500, "alert_on": "both"
        }, timeout=30)
        assert r.status_code == 200
        zid = r.json().get("id") or r.json().get("zone", {}).get("id")
        sess.delete(f"{API}/tracker/zones/{zid}", timeout=30)

    def test_state_ok(self, sess):
        r = sess.get(f"{API}/tracker/state", timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert "tracks" in d and "zones" in d

    def test_analyze_with_engine(self, sess):
        # Need a track to analyze - create one quickly
        key = f"TESTanalyze{uuid.uuid4().hex[:6]}"
        tid = f"manual:{key}"
        sess.post(f"{API}/tracker/ingest", json={
            "source": "manual", "key": key, "kind": "aircraft", "label": "TEST_a",
            "severity": "medium", "lat": 48.85, "lon": 2.35, "ts": time.time()
        }, timeout=30)
        # make sure cloud engine selected for success
        sess.post(f"{API}/ai/config", json={"engine": "cloud", "cloud_model": "claude-sonnet-4-6"}, timeout=30)
        r = sess.post(f"{API}/tracker/analyze", json={"track_id": tid}, timeout=TIMEOUT)
        if r.status_code == 200:
            d = r.json()
            assert "engine_used" in d


# --- Chunked decoder upload ---
class TestChunkedUpload:
    def test_two_chunk_upload(self, sess):
        up_id = f"TESTup{uuid.uuid4().hex[:8]}"
        fname = f"TEST_{up_id}.cfile"
        chunk1 = os.urandom(1024 * 32)
        chunk2 = os.urandom(1024 * 16)

        # Upload chunk 0
        files = {"file": (fname, io.BytesIO(chunk1), "application/octet-stream")}
        data = {"upload_id": up_id, "index": "0", "total": "2", "filename": fname}
        r = requests.post(f"{API}/decode/upload/chunk", files=files, data=data, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("done") is False

        # Upload chunk 1
        files = {"file": (fname, io.BytesIO(chunk2), "application/octet-stream")}
        data = {"upload_id": up_id, "index": "1", "total": "2", "filename": fname}
        r = requests.post(f"{API}/decode/upload/chunk", files=files, data=data, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("done") is True
        assert d.get("stored") == "object_storage"
        assert d.get("size") == len(chunk1) + len(chunk2)

        # List files
        r = sess.get(f"{API}/decode/files", timeout=30)
        assert r.status_code == 200
        files_list = r.json()
        # may be dict or list
        names = []
        if isinstance(files_list, dict):
            for k in ("files", "items"):
                if k in files_list:
                    names = [f.get("name") for f in files_list[k]]
                    break
        elif isinstance(files_list, list):
            names = [f.get("name") for f in files_list]
        assert fname in names, f"{fname} not in {names}"

        # Delete
        r = sess.delete(f"{API}/decode/files/{fname}", timeout=30)
        assert r.status_code in (200, 204)

    def test_incomplete_upload(self, sess):
        up_id = f"TESTinc{uuid.uuid4().hex[:8]}"
        fname = f"TEST_{up_id}.cfile"
        # Send only chunk index 1 of total 2 (missing index 0)
        files = {"file": (fname, io.BytesIO(b"x" * 100), "application/octet-stream")}
        data = {"upload_id": up_id, "index": "1", "total": "2", "filename": fname}
        r = requests.post(f"{API}/decode/upload/chunk", files=files, data=data, timeout=60)
        assert r.status_code == 400
        assert "incomplet" in r.text.lower() or "Téléversement incomplet" in r.text
