"""Iteration 17 — Manual frequency input validation on sweep & livemon endpoints.

Hardware is absent in the cloud pod → every hardware-triggering endpoint must
return HTTP 400 with a French message, NEVER 422 or 500.
"""
import os
import uuid
import pytest
import requests

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


@pytest.fixture(scope="module")
def session_id():
    r = requests.post(f"{BASE}/api/sessions", json={"name": "TEST_iter17"}, timeout=15)
    assert r.status_code in (200, 201), r.text
    sid = r.json()["id"]
    yield sid
    requests.delete(f"{BASE}/api/sessions/{sid}", timeout=15)


def _post(sid, path, body):
    return requests.post(f"{BASE}/api/sessions/{sid}{path}", json=body, timeout=15)


# --- livemon -----------------------------------------------------------------
class TestLivemon:
    def test_livemon_start_with_freq_mhz(self, session_id):
        r = _post(session_id, "/livemon/start", {"freq_mhz": 943.8})
        assert r.status_code == 400, r.text
        assert "RTL-SDR" in r.text or "matériel" in r.text.lower() or "livemon" in r.text.lower()

    def test_livemon_start_with_arfcn(self, session_id):
        r = _post(session_id, "/livemon/start", {"arfcn": 44})
        assert r.status_code == 400, r.text

    def test_livemon_start_out_of_grid_freq_still_400(self, session_id):
        # 900 MHz is off the GSM grid; backend must still refuse (no hardware) with 400.
        r = _post(session_id, "/livemon/start", {"freq_mhz": 900})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_livemon_status_ok(self, session_id):
        r = requests.get(f"{BASE}/api/sessions/{session_id}/livemon/status", timeout=15)
        assert r.status_code == 200
        assert r.json().get("running") is False


# --- sweep -------------------------------------------------------------------
class TestSweep:
    def test_sweep_start_source_freqs(self, session_id):
        r = _post(session_id, "/sweep/start", {"source": "freqs", "freqs": [943.8]})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_sweep_start_source_range(self, session_id):
        r = _post(session_id, "/sweep/start",
                  {"source": "range", "freq_start": 935, "freq_end": 936, "freq_step_khz": 200})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_sweep_start_freqs_missing_list(self, session_id):
        r = _post(session_id, "/sweep/start", {"source": "freqs"})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_sweep_start_range_missing_bounds(self, session_id):
        r = _post(session_id, "/sweep/start", {"source": "range"})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_sweep_start_unknown_source(self, session_id):
        r = _post(session_id, "/sweep/start", {"source": "bogus"})
        assert r.status_code == 400, r.text
        assert r.status_code != 500

    def test_sweep_status_ok(self, session_id):
        r = requests.get(f"{BASE}/api/sessions/{session_id}/sweep/status", timeout=15)
        assert r.status_code == 200
        assert r.json().get("running") is False


# --- version badge non-regression -------------------------------------------
def test_version_endpoint_1_6_5():
    r = requests.get(f"{BASE}/api/version", timeout=15)
    assert r.status_code == 200
    assert r.json()["version"] == "1.6.5"
