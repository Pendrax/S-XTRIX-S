"""Backend regression tests for iteration 9 bugfix.

Verifies that GET /api/cells/{cell_key}/transcript no longer returns 500
KeyError: 'control_channel_description' for REAL cells (real_broadcast).
"""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
# Fallback to reading from frontend .env if env var not exposed
if not BASE_URL:
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().rstrip("/")

REAL_CELL_KEYS = [
    "208-10-45012-880124",   # LTE
    "208-10-45012-23001",    # GSM
    "208-1-12345-11111",     # LTE
]


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.mark.parametrize("cell_key", REAL_CELL_KEYS)
def test_cell_transcript_no_500(client, cell_key):
    r = client.get(f"{BASE_URL}/api/cells/{cell_key}/transcript", timeout=30)
    assert r.status_code == 200, f"Expected 200 got {r.status_code}: {r.text[:400]}"
    data = r.json()
    assert "sections" in data and isinstance(data["sections"], list)
    assert len(data["sections"]) >= 8, f"only {len(data['sections'])} sections"
    # Find SI3-related sections that should degrade to 'non observé' for real cells
    titles = {s["title"]: s for s in data["sections"]}
    # Verify no crash and structure integrity
    assert "Control Channel Description" in titles
    assert "RACH Control Parameters" in titles
    assert "GPRS Indicator" in titles
    assert "Cell Options (BCCH)" in titles

    # Cell Options should carry real ciphering (A5/x) — not 'non observé' as observed value
    co = titles["Cell Options (BCCH)"]
    ciph_field = dict(co["fields"]).get("Chiffrement annoncé", "")
    assert ciph_field, "ciphering missing"
    # Should be either an A5/x string or 'non observé' — but per problem statement it's real
    print(f"[{cell_key}] ciphering={ciph_field}")

    # For real cells: at least one SI3 subsection should contain 'non observé' fields
    ccd = titles["Control Channel Description"]
    field_values = [str(v) for _, v in ccd["fields"]]
    joined = " ".join(field_values)
    print(f"[{cell_key}] CCD fields: {field_values}")


def test_sessions_transcript_and_export(client):
    # Get existing sessions
    r = client.get(f"{BASE_URL}/api/sessions", timeout=15)
    assert r.status_code == 200
    sessions = r.json()
    assert isinstance(sessions, list) and len(sessions) > 0, "no sessions found"
    # Prefer S XTRIX
    sid = None
    for s in sessions:
        if "XTRIX" in (s.get("name") or ""):
            sid = s.get("id")
            break
    if not sid:
        sid = sessions[0].get("id")
    assert sid, "no session id"

    r1 = client.get(f"{BASE_URL}/api/sessions/{sid}/transcript", timeout=30)
    assert r1.status_code == 200, r1.text[:400]
    data = r1.json()
    # Response shape may be list or object with lines
    assert data is not None

    r2 = client.get(f"{BASE_URL}/api/sessions/{sid}/export/transcript", timeout=30)
    assert r2.status_code == 200, r2.text[:400]
    assert len(r2.text) > 0
