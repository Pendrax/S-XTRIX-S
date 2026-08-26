"""TETRA module backend tests (v2.3.0)."""
import os
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/") or \
    open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].splitlines()[0].strip()
API = f"{BASE_URL}/api"


def test_version_is_2_3_0():
    r = requests.get(f"{API}/version", timeout=15)
    assert r.status_code == 200
    d = r.json()
    assert d.get("version") == "2.3.0", f"got {d.get('version')}"


def test_tetra_status_cloud_defaults():
    r = requests.get(f"{API}/tetra/status", timeout=15)
    assert r.status_code == 200
    d = r.json()
    assert d.get("installed") is False
    assert d.get("running") is False
    assert d.get("default_freq_mhz") == 936.4
    assert d.get("kit_dir") == "/opt/tetra-kit"
    assert d.get("frames") == 0
    assert d.get("ssi_count") == 0
    assert d.get("talkgroups") == []
    assert d.get("encrypted_frames") == 0
    assert d.get("sds") == []
    assert d.get("events") == []


def test_tetra_voices_empty_in_cloud():
    r = requests.get(f"{API}/tetra/voices", timeout=15)
    assert r.status_code == 200
    d = r.json()
    assert "wav_dir" in d
    assert d.get("files") == []


def test_tetra_start_returns_clean_400_in_cloud():
    r = requests.post(f"{API}/tetra/start", json={"freq_mhz": 936.4}, timeout=20)
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text[:200]}"
    body = r.json()
    detail = body.get("detail", "")
    assert "tetra-kit introuvable" in detail
    assert "build local requis" in detail


def test_tetra_stop_returns_status():
    r = requests.post(f"{API}/tetra/stop", timeout=15)
    assert r.status_code == 200
    d = r.json()
    assert d.get("running") is False


def test_tetra_voice_missing_returns_404():
    r = requests.get(f"{API}/tetra/voice/nonexistent_file_xyz.wav", timeout=15)
    assert r.status_code == 404
