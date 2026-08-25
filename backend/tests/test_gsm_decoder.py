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
    if not sessions:
        pytest.skip("aucune session en base")
    # la session la plus riche en observations RÉELLES (aucune donnée de démo n'existe)
    best = max(sessions, key=lambda s: (s.get("stats") or {}).get("observations", 0))
    if ((best.get("stats") or {}).get("observations", 0)) == 0:
        pytest.skip("aucune session avec des observations réelles (matériel/capture requis)")
    return best["id"]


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
        # No synthetic GSMTAP frame is generated any more (no hashed frame number,
        # no default signal level): only observed values are shown.
        assert t.get("gsmtap_hex") is None
        assert "sections" in t and isinstance(t["sections"], list)
        titles = [s["title"] for s in t["sections"]]
        for expected in [
            "Mesures radio observées",
            "System Information",  # substring match
            "Location Area Identification (LAI)",
            "Control Channel Description",
            "RACH Control Parameters",
        ]:
            assert any(expected in tt for tt in titles), f"missing section containing '{expected}'; got {titles}"
        assert any("BA list" in tt for tt in titles)
        fields = [f[0] for s in t["sections"] for f in s["fields"]]
        assert "Frame Number" not in fields and "T1:T2:T3" not in fields
        lai_section = next(s for s in t["sections"] if "LAI" in s["title"])
        lai_fields = {f[0]: f[1] for f in lai_section["fields"]}
        assert lai_fields["MCC"] == c["mcc"]
        assert lai_fields["MNC"] == c["mnc"]
        assert lai_fields["LAC"] == c["lac"]

    def test_transcript_404(self):
        r = requests.get(f"{API}/cells/does-not-exist/transcript", timeout=10)
        assert r.status_code == 404


# -------- /api/decode/gsmtap --------
class TestDecodeGsmtap:
    def test_decode_roundtrip(self, cells):
        c = cells[0]
        # build a real GSMTAP SI3 frame (same encoder as the PCAP export)
        import sys
        sys.path.insert(0, "/app/backend")
        from pcap import build_gsmtap
        hexstr = build_gsmtap(c["arfcn"], int(round(c.get("avg_power") or 0)), 1000,
                              c["mcc"], c["mnc"], c["lac"], c["cell_id"]).hex()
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
        assert L["channel"] in ("BCCH", "S XTRIX S", "—")
        assert L["message"] == "—" or "System Information" in L["message"] or "cellule" in L["message"]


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
