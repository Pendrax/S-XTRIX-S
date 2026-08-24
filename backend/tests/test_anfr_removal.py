"""Backend tests: verify ANFR full removal + non-regression on remaining endpoints."""
import os
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")

ALLOWED_INDICATORS = {
    "no_encryption", "strong_signal", "lac_anomaly", "forced_reselection",
    "weak_neighbors", "flapping", "cell_barred", "low_confidence",
}


@pytest.fixture(scope="module")
def any_session_id():
    r = requests.get(f"{BASE_URL}/api/sessions", timeout=15)
    assert r.status_code == 200
    sessions = r.json()
    assert isinstance(sessions, list) and sessions, "no sessions available"
    return sessions[0]["id"]


class TestANFREndpointsRemoved:
    def test_anfr_stats_404(self):
        r = requests.get(f"{BASE_URL}/api/anfr/stats", timeout=10)
        assert r.status_code == 404, f"expected 404 got {r.status_code}"

    def test_anfr_nearby_404(self):
        r = requests.get(f"{BASE_URL}/api/anfr/nearby", params={"lat": 48.85, "lon": 2.35}, timeout=10)
        assert r.status_code == 404, f"expected 404 got {r.status_code}"

    def test_session_security_404(self, any_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{any_session_id}/security", timeout=10)
        assert r.status_code == 404, f"expected 404 got {r.status_code}"


class TestCorrelationsCampaign:
    def test_shape_and_no_anfr(self):
        r = requests.get(f"{BASE_URL}/api/correlations/campaign", timeout=30)
        assert r.status_code == 200
        d = r.json()
        for k in ("threats", "counts", "total", "sessions_total", "sessions", "correlations"):
            assert k in d, f"missing {k}"
        for t in d["threats"]:
            assert "nearest" not in t, "field 'nearest' should be removed"
            ind_ids = {i["id"] for i in t.get("indicators", [])}
            assert "no_anfr" not in ind_ids
            assert "far_anfr" not in ind_ids
            for iid in ind_ids:
                assert iid in ALLOWED_INDICATORS, f"unexpected indicator {iid}"


class TestSessionThreats:
    def test_threats_no_anfr(self, any_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{any_session_id}/threats", timeout=30)
        assert r.status_code == 200
        d = r.json()
        for k in ("threats", "counts", "total"):
            assert k in d
        for t in d["threats"]:
            assert "nearest" not in t
            ind_ids = {i["id"] for i in t.get("indicators", [])}
            assert not (ind_ids & {"no_anfr", "far_anfr"})
            for iid in ind_ids:
                assert iid in ALLOWED_INDICATORS


class TestNoRegression:
    def test_sessions(self):
        r = requests.get(f"{BASE_URL}/api/sessions", timeout=15)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_hardware(self):
        r = requests.get(f"{BASE_URL}/api/hardware", timeout=15)
        assert r.status_code == 200

    def test_spectrum(self, any_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{any_session_id}/spectrum", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "bins" in d
