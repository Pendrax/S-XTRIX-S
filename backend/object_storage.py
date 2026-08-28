"""Emergent Object Storage client — durable, deployment-safe blob storage.

Used for browser-uploaded SDR capture files (.cfile / bursts / raw IQ) so they
survive across pods in the deployed app instead of living on ephemeral pod disk.
Locally-recorded captures (written directly by the SDR toolchain into captures/)
stay on the local filesystem and are untouched by this module.

Credentials are provisioned by the platform: INTEGRATION_PROXY_URL + the
universal EMERGENT_LLM_KEY (both in backend/.env / deployment env).
"""
import os

import requests

STORAGE_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
STORAGE_URL = STORAGE_BASE.rstrip("/") + "/objstore/api/v1/storage"
EMERGENT_KEY = os.environ.get("EMERGENT_LLM_KEY")
APP_PREFIX = "sxtrix"

_key = None


def is_configured() -> bool:
    return bool(EMERGENT_KEY)


def init_storage():
    global _key
    if _key:
        return _key
    if not EMERGENT_KEY:
        raise ValueError("EMERGENT_LLM_KEY absente — stockage objet non configuré")
    r = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": EMERGENT_KEY}, timeout=30)
    r.raise_for_status()
    _key = r.json()["storage_key"]
    return _key


def put_object(path: str, data: bytes, content_type: str = "application/octet-stream") -> dict:
    key = init_storage()
    r = requests.put(f"{STORAGE_URL}/objects/{path}",
                     headers={"X-Storage-Key": key, "Content-Type": content_type},
                     data=data, timeout=300)
    r.raise_for_status()
    return r.json()


def get_object(path: str):
    key = init_storage()
    r = requests.get(f"{STORAGE_URL}/objects/{path}",
                     headers={"X-Storage-Key": key}, timeout=300)
    r.raise_for_status()
    return r.content, r.headers.get("Content-Type", "application/octet-stream")
