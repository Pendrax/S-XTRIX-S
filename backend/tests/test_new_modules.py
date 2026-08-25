"""Backend tests for the new modules: Spectrum, Rogue BTS threats, Crypto/Integrity."""
import os
import pytest
import requests

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://rf-cell-mapper.preview.emergentagent.com').rstrip('/')

KNOWN_SHA256_TEST = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"


@pytest.fixture(scope="module")
def scan_session_id():
    r = requests.get(f"{BASE_URL}/api/sessions", timeout=15)
    assert r.status_code == 200
    sessions = r.json()
    if not sessions:
        pytest.skip("aucune session en base")
    best = max(sessions, key=lambda s: (s.get("stats") or {}).get("observations", 0))
    if ((best.get("stats") or {}).get("observations", 0)) == 0:
        pytest.skip("aucune session avec des observations réelles (matériel/capture requis)")
    return best["id"]


# ---- SPECTRUM ----
class TestSpectrum:
    def test_spectrum_shape(self, scan_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{scan_session_id}/spectrum", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "timestamp" in d and "sample_size" in d and "bins" in d
        assert isinstance(d["bins"], list) and len(d["bins"]) > 0
        b = d["bins"][0]
        for k in ("arfcn", "frequency_mhz", "band", "operator", "power_dbm", "peak_dbm", "count"):
            assert k in b, f"missing {k}"


# ---- ROGUE BTS THREATS (no external registry / no ANFR) ----
class TestThreats:
    def test_threats_shape(self, scan_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{scan_session_id}/threats", timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert "threats" in d and "counts" in d and "total" in d and "correlations" in d
        for lvl in ("critique", "eleve", "moyen", "faible", "aucun"):
            assert lvl in d["counts"]
        if d["threats"]:
            t = d["threats"][0]
            for k in ("cell_key", "operator", "score", "level", "indicators", "recommendation"):
                assert k in t, f"missing {k}"
            # ANFR fully removed: no external-registry fields/indicators
            assert "nearest" not in t
            ind_ids = {i["id"] for i in t["indicators"]}
            assert "no_anfr" not in ind_ids and "far_anfr" not in ind_ids
            for i in t["indicators"]:
                assert i["id"] in {
                    "no_encryption", "strong_signal", "lac_anomaly", "forced_reselection",
                    "weak_neighbors", "flapping", "cell_barred", "low_confidence",
                }, f"unexpected indicator {i['id']}"

    def test_anfr_endpoints_removed(self):
        for path in ("/api/anfr/stats", "/api/sessions/x/security"):
            r = requests.get(f"{BASE_URL}{path}", timeout=15)
            assert r.status_code in (404, 405, 422), f"{path} still reachable: {r.status_code}"


# ---- CRYPTO ----
class TestCrypto:
    def test_hash_known(self):
        r = requests.post(f"{BASE_URL}/api/crypto/hash", json={"data": "test"}, timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["sha256"] == KNOWN_SHA256_TEST
        for k in ("md5", "sha1", "sha512"):
            assert k in d and len(d[k]) > 0

    def test_identify_sha256(self):
        r = requests.post(f"{BASE_URL}/api/crypto/identify", json={"value": KNOWN_SHA256_TEST}, timeout=10)
        assert r.status_code == 200
        d = r.json()
        cands = d.get("candidates") or d.get("types") or []
        assert any("SHA-256" in c or "SHA256" in c.replace("-", "") for c in cands), f"no SHA-256 in {cands}"


# ---- INTEGRITY ----
class TestIntegrity:
    def test_integrity_and_verify(self, scan_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{scan_session_id}/integrity", timeout=20)
        assert r.status_code == 200
        d = r.json()
        assert "manifest" in d and "manifest_sha256" in d
        arts = d["manifest"]["artifacts"]
        if not arts:
            pytest.skip("aucun artefact exporté pour cette session")
        art = arts[0]
        assert "sha256" in art and "sha512" in art
        aid = art.get("artifact_id") or art.get("id") or art.get("name") or art.get("path")
        assert aid, f"no id field on artifact: {art}"

        # match=true
        r2 = requests.post(
            f"{BASE_URL}/api/crypto/verify",
            json={"artifact_id": aid, "expected": art["sha256"]},
            timeout=15,
        )
        assert r2.status_code == 200
        assert r2.json().get("match") is True

        # match=false
        wrong = "0" * 64
        r3 = requests.post(
            f"{BASE_URL}/api/crypto/verify",
            json={"artifact_id": aid, "expected": wrong},
            timeout=15,
        )
        assert r3.status_code == 200
        assert r3.json().get("match") is False
