"""S XTRIX S connector.

Pulls REAL cell / detection data from the user's phone-based cell monitor
(S XTRIX S — cellsec-monitor-api) and ingests it into the local recon app.
Nothing is fabricated: only the fields S XTRIX S reports are stored. Supports
on-demand sync and continuous background auto-sync per session.
"""
import asyncio
import base64
import json
import os
import time
from datetime import datetime, timezone

import httpx
from cryptography.fernet import Fernet, InvalidToken

from db import db, now_iso
from scan_engine import ingest_observation
from gsm_decoder import freq_for_channel
from enrichment import operator_name
from net_guard import assert_public_url

SETTINGS_KEY = "xtrix"


def _fernet():
    key = os.environ.get("XTRIX_SECRET_KEY")
    return Fernet(key.encode()) if key else None


def _enc(pw: str) -> str:
    f = _fernet()
    if not f or pw is None:
        return pw
    return "enc:" + f.encrypt(pw.encode()).decode()


def _dec(stored: str) -> str:
    if not stored or not stored.startswith("enc:"):
        return stored  # legacy plaintext (pre-encryption) — used as-is
    f = _fernet()
    if not f:
        raise ValueError("XTRIX_SECRET_KEY manquant : impossible de déchiffrer le mot de passe stocké")
    try:
        return f.decrypt(stored[4:].encode()).decode()
    except InvalidToken as e:
        raise ValueError("Mot de passe S XTRIX S illisible (clé de chiffrement changée) — reconnectez-vous") from e


# ---------------- config storage ----------------
async def get_config():
    return await db.settings.find_one({"key": SETTINGS_KEY}, {"_id": 0})


async def _public_config(cfg):
    if not cfg:
        return {"configured": False, "connected": False}
    return {
        "configured": True,
        "connected": bool(cfg.get("token")),
        "base_url": cfg.get("base_url"),
        "email": cfg.get("email"),
        "user": cfg.get("user"),
        "last_sync": cfg.get("last_sync"),
        "last_error": cfg.get("last_error"),
        "last_count": cfg.get("last_count"),
    }


# ---------------- auth ----------------
def _jwt_exp(token: str):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return data.get("exp")
    except Exception:
        return None


async def _login(base_url: str, email: str, password: str):
    async with httpx.AsyncClient(timeout=20) as cli:
        r = await cli.post(f"{base_url}/api/auth/login",
                           json={"email": email, "password": password})
    if r.status_code != 200:
        detail = ""
        try:
            detail = r.json().get("detail", "")
        except Exception:
            pass
        raise ValueError(f"Connexion S XTRIX S refusée ({r.status_code}) {detail}".strip())
    d = r.json()
    tok = d.get("access_token")
    if not tok:
        raise ValueError("Réponse de connexion S XTRIX S invalide (pas de token)")
    return tok, (_jwt_exp(tok) or (time.time() + 3600)), d.get("user")


async def _ensure_token(cfg):
    tok, exp = cfg.get("token"), cfg.get("token_exp")
    if tok and exp and exp - time.time() > 60:
        return tok
    tok, exp, user = await _login(cfg["base_url"], cfg["email"], _dec(cfg["password"]))
    await db.settings.update_one({"key": SETTINGS_KEY},
                                 {"$set": {"token": tok, "token_exp": exp, "user": user}})
    return tok


async def connect(base_url: str, email: str, password: str):
    base_url = (base_url or "").rstrip("/")
    assert_public_url(base_url)  # SSRF guard: reject internal/private/loopback targets
    tok, exp, user = await _login(base_url, email, password)
    await db.settings.update_one(
        {"key": SETTINGS_KEY},
        {"$set": {"key": SETTINGS_KEY, "base_url": base_url, "email": email,
                  "password": _enc(password), "token": tok, "token_exp": exp, "user": user,
                  "connected_at": now_iso(), "last_error": None}},
        upsert=True,
    )
    return await _public_config(await get_config())


async def disconnect():
    await db.settings.delete_one({"key": SETTINGS_KEY})
    return {"configured": False, "connected": False}


# ---------------- data fetch + mapping ----------------
async def _api_get(base_url: str, path: str, token: str):
    async with httpx.AsyncClient(timeout=30) as cli:
        r = await cli.get(f"{base_url}{path}", headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    return r.json()


def _num(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default


def _f(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _first(c, *keys):
    for k in keys:
        if c.get(k) is not None:
            return c.get(k)
    return None


def _iso_ts(ts):
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        sec = ts / 1000.0 if ts > 1e12 else float(ts)
        try:
            return datetime.fromtimestamp(sec, tz=timezone.utc).isoformat()
        except Exception:
            return None
    return str(ts)


def map_xtrix_cell(c: dict):
    """Map a S XTRIX S cell record -> (observation dict, measurement point)."""
    mcc = _num(_first(c, "mcc"))
    mnc = _num(_first(c, "mnc"))
    lac = _num(_first(c, "lac", "tac"))
    cid = _num(_first(c, "cid", "cellId", "cell_id", "ci"))
    if None in (mcc, mnc, lac, cid):
        return None, None

    arfcn = _num(_first(c, "arfcn", "earfcn", "uarfcn", "nrarfcn", "nr_arfcn"), 0) or 0
    rssi = _f(_first(c, "rssi", "dbm", "rsrp", "signal", "power_dbm"))
    gen = _first(c, "gen", "band", "networkType", "technology", "rat") or ""
    operator = _first(c, "operator", "carrierName", "carrier") or operator_name(mcc, mnc)
    lat = _f(_first(c, "lat", "latitude"))
    lon = _f(_first(c, "lon", "lng", "longitude"))
    ciphering = _first(c, "cipher", "ciphering", "encryption")

    neighbors = []
    for nb in (c.get("neighbors") or []):
        a = _num(nb.get("arfcn") or nb.get("earfcn") or nb.get("pci")) if isinstance(nb, dict) else _num(nb)
        if a is not None:
            neighbors.append(a)

    # Prefer a real frequency reported by S XTRIX S; else compute per radio tech
    # (NR-ARFCN for 5G, EARFCN for 4G, UARFCN for 3G, ARFCN for 2G).
    freq = _f(_first(c, "frequency_mhz", "freq", "frequency"))
    if freq is None:
        freq = freq_for_channel(gen, arfcn)

    o = {
        "mcc": mcc, "mnc": mnc, "lac": lac, "cell_id": cid, "arfcn": arfcn,
        "frequency_mhz": round(freq, 3) if freq else 0.0,
        "band": str(gen), "operator": str(operator),
        "power_dbm": (round(rssi, 1) if rssi is not None else None),
        "neighbors": neighbors, "source": "xtrix",
        "raw": f"XTRIX cid={cid} lac={lac} mcc={mcc} mnc={mnc} arfcn={arfcn} "
               f"rssi={rssi if rssi is not None else 'non fourni'} {gen}",
    }
    if ciphering:
        o["ciphering"] = str(ciphering)
    ts = _iso_ts(_first(c, "ts", "timestamp", "lastSeen", "last_seen", "seenAt"))
    if ts:
        o["timestamp"] = ts

    point = None
    if lat is not None and lon is not None:
        point = {"id": f"xtrix-{round(lat, 4)}-{round(lon, 4)}", "lat": lat, "lon": lon}
    return o, point


async def sync_session(session_id: str) -> dict:
    cfg = await get_config()
    if not cfg:
        raise ValueError("S XTRIX S non configuré")
    token = await _ensure_token(cfg)
    try:
        data = await _api_get(cfg["base_url"], "/api/cells", token)
    except httpx.HTTPStatusError as e:
        # token might have expired server-side -> retry once with a fresh login
        if e.response.status_code == 401:
            token = await _ensure_token({**cfg, "token": None})
            data = await _api_get(cfg["base_url"], "/api/cells", token)
        else:
            raise
    cells = data if isinstance(data, list) else (data.get("cells", []) if isinstance(data, dict) else [])

    imported = 0
    for c in cells:
        o, point = map_xtrix_cell(c)
        if not o:
            continue
        await ingest_observation(session_id, o, point)
        imported += 1

    await db.settings.update_one({"key": SETTINGS_KEY},
                                 {"$set": {"last_sync": now_iso(), "last_error": None,
                                           "last_count": imported}})
    return {"imported": imported, "cells": len(cells)}


# ---------------- continuous auto-sync ----------------
class XtrixSyncManager:
    def __init__(self):
        self._tasks = {}
        self._state = {}

    def status(self, session_id: str):
        running = session_id in self._tasks and not self._tasks[session_id].done()
        st = self._state.get(session_id, {})
        return {"running": running, "interval": st.get("interval", 15),
                "last": st.get("last"), "error": st.get("error"), "count": st.get("count", 0)}

    async def start(self, session_id: str, interval: int = 15):
        await self.stop(session_id)
        interval = max(5, int(interval or 15))
        self._state[session_id] = {"interval": interval, "last": None, "error": None, "count": 0}
        self._tasks[session_id] = asyncio.create_task(self._loop(session_id, interval))

    async def stop(self, session_id: str):
        t = self._tasks.pop(session_id, None)
        if t:
            t.cancel()

    async def _loop(self, session_id: str, interval: int):
        try:
            while True:
                try:
                    res = await sync_session(session_id)
                    self._state[session_id].update({"last": now_iso(), "count": res["imported"], "error": None})
                except Exception as e:
                    self._state[session_id]["error"] = str(e)
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            pass


sync_manager = XtrixSyncManager()


# ---------------- persistent real-time sync module ----------------
DEDICATED_SESSION_NAME = "S XTRIX — Temps réel"


async def _get_or_create_session() -> str:
    s = await db.sessions.find_one({"name": DEDICATED_SESSION_NAME}, {"_id": 0, "id": 1})
    if s:
        return s["id"]
    from models import Session
    sess = Session(name=DEDICATED_SESSION_NAME, bands=["GSM900"],
                   notes="Session dédiée à la synchronisation temps réel S XTRIX S.")
    await db.sessions.insert_one(sess.model_dump())
    return sess.id


async def realtime_status() -> dict:
    cfg = await get_config() or {}
    sid = cfg.get("autosync_session_id")
    session_name = None
    if sid:
        s = await db.sessions.find_one({"id": sid}, {"_id": 0, "name": 1})
        session_name = s["name"] if s else None
    st = sync_manager.status(sid) if sid else {"running": False}
    return {
        "configured": bool(cfg),
        "enabled": bool(cfg.get("autosync_enabled")),
        "interval": cfg.get("autosync_interval", 10),
        "session_id": sid,
        "session_name": session_name,
        "running": st.get("running", False),
        "last": st.get("last"),
        "count": st.get("count", 0),
        "error": st.get("error"),
        "last_sync": cfg.get("last_sync"),
        "last_count": cfg.get("last_count"),
    }


async def set_realtime(enabled: bool, interval: int = 10, session_id: str = None) -> dict:
    cfg = await get_config()
    if enabled and not cfg:
        raise ValueError("S XTRIX S non configuré")
    interval = max(5, int(interval or 10))
    if enabled:
        sid = session_id or (cfg or {}).get("autosync_session_id")
        if sid:
            exists = await db.sessions.find_one({"id": sid}, {"_id": 1})
            if not exists:
                sid = None
        if not sid:
            sid = await _get_or_create_session()
        await db.settings.update_one({"key": SETTINGS_KEY},
                                     {"$set": {"autosync_enabled": True, "autosync_interval": interval,
                                               "autosync_session_id": sid}})
        await sync_manager.start(sid, interval)
    else:
        sid = (cfg or {}).get("autosync_session_id")
        await db.settings.update_one({"key": SETTINGS_KEY}, {"$set": {"autosync_enabled": False}})
        if sid:
            await sync_manager.stop(sid)
    return await realtime_status()


async def resume_on_startup():
    """Re-arm the real-time sync loop after a backend restart if it was enabled."""
    cfg = await get_config()
    if cfg and cfg.get("autosync_enabled") and cfg.get("autosync_session_id"):
        try:
            await sync_manager.start(cfg["autosync_session_id"], cfg.get("autosync_interval", 10))
        except Exception:
            pass

