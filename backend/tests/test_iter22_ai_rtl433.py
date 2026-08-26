"""Iteration 22 backend tests: local AI (Ollama) + rtl_433 cascade + defensive actions.

Cloud gating expected:
- /api/ai/status → installed:false, model:'mistral', error set (Ollama unreachable).
- /api/ai/chat, /api/ai/analyze → HTTP 400 with French error (never 500).
- /api/rf/rtl433 → HTTP 400 'rtl_433 introuvable' (never 500).

Defensive actions (enable_station, flag_cell_rogue) are REAL and must persist.
Cleanup: Station reset to {enabled:false}, ai_config left with model 'mistral'.
"""
import os
import pytest
import requests

BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL")
            or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split("\n")[0]).rstrip("/")
API = f"{BASE_URL}/api"


# --------------------------- version ---------------------------
def test_version_260():
    r = requests.get(f"{API}/version", timeout=10)
    assert r.status_code == 200
    assert r.json().get("version") == "2.6.0", r.text


# --------------------------- AI status ---------------------------
def test_ai_status_gated_cloud():
    r = requests.get(f"{API}/ai/status", timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("installed") is False
    assert d.get("model") == "mistral"
    assert d.get("base_url") == "http://localhost:11434"
    assert d.get("models") == []
    assert d.get("model_present") is False
    assert d.get("error"), "error field should be set (connection failed)"


# --------------------------- AI config ---------------------------
def test_ai_config_persist():
    payload = {"model": "mistral", "base_url": "http://localhost:11434", "auto_defense": False}
    r = requests.post(f"{API}/ai/config", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["model"] == "mistral"
    assert d["base_url"] == "http://localhost:11434"
    assert d["auto_defense"] is False
    # Re-GET
    s = requests.get(f"{API}/ai/status", timeout=15).json()
    assert s["model"] == "mistral"
    assert s["base_url"] == "http://localhost:11434"
    assert s["auto_defense"] is False


def test_ai_config_bad_url():
    r = requests.post(f"{API}/ai/config", json={"base_url": "ftp://x"}, timeout=15)
    assert r.status_code == 400, r.text
    detail = (r.json().get("detail") or "").lower()
    assert "invalide" in detail or "http" in detail


# --------------------------- AI chat / analyze gated ---------------------------
def test_ai_chat_gated_400():
    r = requests.post(f"{API}/ai/chat", json={"message": "analyse"}, timeout=30)
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text}"
    detail = (r.json().get("detail") or "")
    assert "Ollama" in detail
    assert "ollama pull" in detail.lower() and "mistral" in detail.lower()


def test_ai_analyze_gated_400():
    r = requests.post(f"{API}/ai/analyze", json={}, timeout=30)
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text}"


def test_ai_chat_empty_message():
    r = requests.post(f"{API}/ai/chat", json={"message": ""}, timeout=15)
    assert r.status_code == 400
    assert "vide" in (r.json().get("detail") or "").lower()


# --------------------------- AI defensive actions (REAL) ---------------------------
def test_ai_action_enable_station():
    r = requests.post(f"{API}/ai/action",
                      json={"action": {"action_type": "enable_station"}}, timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("ok") is True
    assert d.get("action_type") == "enable_station"
    # Verify Station is enabled
    s = requests.get(f"{API}/station/status", timeout=10).json()
    assert s["enabled"] is True


def test_ai_action_flag_cell_rogue():
    r = requests.post(f"{API}/ai/action",
                      json={"action": {"action_type": "flag_cell_rogue",
                                       "description": "test-flag",
                                       "params": {"cell_key": "test-cell"}}},
                      timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("ok") is True
    assert "test-cell" in (d.get("result") or "")


def test_ai_action_sdcch_gated():
    r = requests.post(f"{API}/ai/action",
                      json={"action": {"action_type": "start_sdcch_capture",
                                       "params": {"arfcn": 12}}}, timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("ok") is False
    assert d.get("gated") is True


def test_ai_action_invalid():
    r = requests.post(f"{API}/ai/action", json={"action": {}}, timeout=15)
    assert r.status_code == 400


# --------------------------- rtl_433 cascade ---------------------------
def test_rtl433_gated_400():
    r = requests.post(f"{API}/rf/rtl433", json={"freq_mhz": 433.92}, timeout=30)
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text}"
    detail = (r.json().get("detail") or "").lower()
    assert "rtl_433" in detail and "introuvable" in detail


# --------------------------- cleanup (reset station) ---------------------------
def test_zzz_cleanup_station():
    r = requests.post(f"{API}/station/config",
                      json={"enabled": False}, timeout=15)
    assert r.status_code == 200
    s = requests.get(f"{API}/station/status", timeout=10).json()
    assert s["enabled"] is False
