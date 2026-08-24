"""Backend tests for the 3 new modules: Spectrum, Security/ANFR, Crypto/Integrity."""
import os
import pytest
import requests

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://rf-cell-mapper.preview.emergentagent.com').rstrip('/')

KNOWN_SHA256_TEST = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"


@pytest.fixture(scope="module")
def scan_session_id():
    r = requests.get(f"{BASE_URL}/api/sessions", timeout=15)
    assert r.status_code == 200
    for s in r.json():
        if s["name"] == "scan-test":
            return s["id"]
    pytest.skip("scan-test session not found")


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


# ---- ANFR ----
class TestANFR:
    def test_stats(self):
        r = requests.get(f"{BASE_URL}/api/anfr/stats", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["total"] > 800000
        by_op = d["by_operator"]
        op_names = {x["operator"] for x in by_op} if isinstance(by_op, list) else set(by_op.keys())
        for op in ("Orange", "SFR", "Bouygues Telecom", "Free Mobile"):
            assert op in op_names, f"missing operator {op}: {op_names}"
        by_gen = d["by_generation"]
        gen_names = {x.get("generation") or x.get("gen") for x in by_gen} if isinstance(by_gen, list) else set(by_gen.keys())
        for gen in ("2G", "3G", "4G", "5G"):
            assert gen in gen_names, f"missing gen {gen}: {gen_names}"

    def test_nearby_paris(self):
        r = requests.get(
            f"{BASE_URL}/api/anfr/nearby",
            params={"lat": 48.8566, "lon": 2.3522, "operator": "Orange", "radius_m": 2000, "limit": 5},
            timeout=15,
        )
        assert r.status_code == 200
        data = r.json()
        # Accept either raw list or {sites:[]}
        sites = data if isinstance(data, list) else data.get("sites") or data.get("results") or []
        assert len(sites) > 0
        for s in sites:
            for k in ("system", "city", "anfr_id", "lat", "lon", "distance_m"):
                assert k in s, f"missing {k} in {s}"
        dists = [s["distance_m"] for s in sites]
        assert dists == sorted(dists)


# ---- SECURITY ----
class TestSecurity:
    def test_security_assessments(self, scan_session_id):
        r = requests.get(f"{BASE_URL}/api/sessions/{scan_session_id}/security", timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert "assessments" in d and "counts" in d and "total" in d
        assert d["total"] == len(d["assessments"]) or d["total"] >= 0
        assert len(d["assessments"]) > 0
        a = d["assessments"][0]
        for k in ("cell_key", "operator", "security", "score", "reasons"):
            assert k in a, f"missing {k}"
        assert a["security"] in ("trusted", "suspect", "rogue", "indetermine")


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
        assert len(arts) > 0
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
