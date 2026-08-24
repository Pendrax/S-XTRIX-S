"""Backend tests for the new passive GSM broadcast decoder / transcription module."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    # fallback to frontend/.env
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.strip().split("=", 1)[1].rstrip("/")
                break

API = f"{BASE_URL}/api"


@pytest.fixture(scope="module")
def session_id():
    r = requests.get(f"{API}/sessions", timeout=15)
    assert r.status_code == 200, r.text
    sessions = r.json()
    assert sessions, "No sessions available (need demo session 'scan-test')"
    # prefer scan-test
    for s in sessions:
        if s.get("name") == "scan-test":
            return s["id"]
    return sessions[0]["id"]


@pytest.fixture(scope="module")
def cells(session_id):
    r = requests.get(f"{API}/cells", params={"session_id": session_id}, timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert len(data) > 0, "No cells for session"
    return data


# -------- /api/cells/{key}/transcript --------
class TestCellTranscript:
    def test_transcript_structure(self, cells):
        c = cells[0]
        r = requests.get(f"{API}/cells/{c['cell_key']}/transcript", timeout=15)
        assert r.status_code == 200, r.text
        t = r.json()
        assert "gsmtap_hex" in t and isinstance(t["gsmtap_hex"], str) and len(t["gsmtap_hex"]) > 32
        assert "sections" in t and isinstance(t["sections"], list)
        titles = [s["title"] for s in t["sections"]]
        # required sections
        for expected in [
            "En-tête GSMTAP",
            "System Information Type 3",  # substring match
            "Location Area Identification (LAI)",
            "Control Channel Description",
            "RACH Control Parameters",
        ]:
            assert any(expected in tt for tt in titles), f"missing section containing '{expected}'; got {titles}"
        # BA list section
        assert any("BA list" in tt for tt in titles)
        # decoded_header round-trip: match cell mcc/mnc/lac/cell_id
        dh = t["decoded_header"]
        assert dh["channel_type"] == "BCCH"
        assert dh["type"] == "UM (Air/Uu)"
        l3 = dh["l3"]
        assert "System Information Type 3" in l3["message_type"]
        assert l3["cell_identity"] == c["cell_id"]
        lai = l3["lai"]
        assert lai["mcc"] == c["mcc"]
        assert int(lai["mnc_str"]) == c["mnc"]
        assert lai["lac"] == c["lac"]
        # PLMN format
        assert lai["plmn"].startswith(f"{c['mcc']:03d}-")

    def test_transcript_404(self):
        r = requests.get(f"{API}/cells/does-not-exist/transcript", timeout=10)
        assert r.status_code == 404


# -------- /api/decode/gsmtap --------
class TestDecodeGsmtap:
    def test_decode_roundtrip(self, cells):
        c = cells[0]
        # fetch hex from transcript
        t = requests.get(f"{API}/cells/{c['cell_key']}/transcript", timeout=15).json()
        hexstr = t["gsmtap_hex"]
        r = requests.post(f"{API}/decode/gsmtap", json={"hex": hexstr}, timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["type"] == "UM (Air/Uu)"
        assert d["channel_type"] == "BCCH"
        assert d["arfcn"] == c["arfcn"]
        assert isinstance(d["band"], str)
        assert isinstance(d["freq_dl_mhz"], (int, float))
        assert "FN" in d["frame_number"]
        for k in ("T1", "T2", "T3"):
            assert k in d["frame_number"]
        l3 = d["l3"]
        assert "System Information Type 3" in l3["message_type"]
        assert l3["lai"]["plmn"] == f"{c['mcc']:03d}-{c['mnc']:02d}" or l3["lai"]["plmn"] == f"{c['mcc']:03d}-{c['mnc']:03d}"
        assert l3["cell_identity"] == c["cell_id"]

    def test_decode_invalid_hex(self):
        r = requests.post(f"{API}/decode/gsmtap", json={"hex": "not-hex-!!"}, timeout=10)
        assert r.status_code == 400

    def test_decode_empty(self):
        r = requests.post(f"{API}/decode/gsmtap", json={"hex": ""}, timeout=10)
        assert r.status_code == 400

    def test_decode_too_short(self):
        r = requests.post(f"{API}/decode/gsmtap", json={"hex": "0102"}, timeout=10)
        assert r.status_code == 400


# -------- /api/sessions/{id}/transcript --------
class TestSessionTranscript:
    def test_stream(self, session_id):
        r = requests.get(f"{API}/sessions/{session_id}/transcript", timeout=15)
        assert r.status_code == 200
        lines = r.json()
        assert isinstance(lines, list)
        assert len(lines) > 0
        L = lines[0]
        for k in ("timestamp", "arfcn", "band", "channel", "message", "cell_key", "operator", "summary"):
            assert k in L, f"missing key {k}"
        assert L["channel"] == "BCCH"
        assert L["message"] == "SI3"


# -------- /api/sessions/{id}/export/transcript --------
class TestExportTranscript:
    def test_export(self, session_id):
        r = requests.get(f"{API}/sessions/{session_id}/export/transcript", timeout=30)
        assert r.status_code == 200
        ct = r.headers.get("content-type", "")
        assert "text/plain" in ct
        cd = r.headers.get("content-disposition", "")
        assert "attachment" in cd.lower()
        assert ".txt" in cd
        body = r.text
        # Should mention broadcast-only scope
        assert "BCCH" in body
        assert "diffusion" in body.lower() or "broadcast" in body.lower()
        # scoping / legal note
        assert "déchiffrement" in body.lower() or "interception" in body.lower()

    def test_export_no_cells(self):
        # random session id => 400
        r = requests.get(f"{API}/sessions/nonexistent-xxxx/export/transcript", timeout=10)
        assert r.status_code == 400
