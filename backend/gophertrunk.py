"""GopherTrunk bridge — pure-Go digital trunked-radio scanner.

Wraps the GopherTrunk daemon (github.com/MattCheramie/GopherTrunk), which follows
trunked control channels (P25 / DMR / TETRA / NXDN / Motorola Type II / EDACS /
LTR / MPT 1327 / dPMR / D-STAR / YSF) and decodes voice calls to audio, exposing
a REST API on :8080. This module (a) optionally spawns the local `gophertrunk`
binary headless and (b) proxies its /api/v1 surface (health, systems, call log,
talkgroups, per-call recordings) into the S XTRIX S UI.

The binary is a local SDR consumer (its own pure-Go USB driver) → unavailable in
the cloud preview (status.installed=false, start → clean 400). The proxy, config
and UI stay fully functional. Nothing is fabricated — every call/talkgroup comes
straight from the daemon.
"""
import asyncio
import os
import shutil

import httpx

from db import db
from scan_engine import DEVICE_HOLDERS

DEFAULT = {"base_url": "http://localhost:8080", "config_path": "", "enabled": False}


class GopherTrunkManager:
    def __init__(self):
        self._cfg = None
        self._proc = None
        self._stderr = []
        self._last_error = None

    async def _load(self):
        if self._cfg is None:
            doc = await db.settings.find_one({"key": "gophertrunk_config"})
            val = doc["value"] if doc and isinstance(doc.get("value"), dict) else {}
            self._cfg = {**DEFAULT, **val}
        return self._cfg

    async def _save(self):
        await db.settings.update_one({"key": "gophertrunk_config"},
            {"$set": {"key": "gophertrunk_config", "value": self._cfg}}, upsert=True)

    def _binary(self):
        env = os.environ.get("GOPHERTRUNK_BIN")
        if env and os.path.exists(env):
            return env
        w = shutil.which("gophertrunk")
        if w:
            return w
        d = os.environ.get("GOPHERTRUNK_DIR", "/opt/gophertrunk")
        cand = os.path.join(d, "gophertrunk")
        return cand if os.path.exists(cand) else None

    def _default_config(self):
        d = os.environ.get("GOPHERTRUNK_DIR", "/opt/gophertrunk")
        cand = os.path.join(d, "config.yaml")
        return cand if os.path.exists(cand) else None

    async def set_config(self, payload):
        cfg = await self._load()
        if payload.get("base_url"):
            url = str(payload["base_url"]).strip().rstrip("/")
            if not url.startswith(("http://", "https://")):
                raise ValueError("base_url invalide (http:// ou https:// requis)")
            cfg["base_url"] = url
        if "config_path" in payload:
            cfg["config_path"] = str(payload["config_path"]).strip()
        if "enabled" in payload:
            cfg["enabled"] = bool(payload["enabled"])
        await self._save()
        return await self.status()

    def _running(self):
        return self._proc is not None and self._proc.returncode is None

    async def _reachable(self, cfg):
        try:
            async with httpx.AsyncClient(timeout=2.5) as cli:
                r = await cli.get(f"{cfg['base_url']}/api/v1/health")
                if r.status_code == 200:
                    try:
                        return True, r.json()
                    except Exception:
                        return True, {}
        except Exception as e:
            self._last_error = str(e)[:160]
        return False, {}

    async def status(self):
        cfg = await self._load()
        reachable, health = await self._reachable(cfg)
        return {**cfg, "installed": reachable, "reachable": reachable,
                "binary": self._binary(), "binary_present": self._binary() is not None,
                "running": self._running(), "health": health,
                "stderr_tail": self._stderr[-20:], "last_error": self._last_error}

    async def start(self):
        cfg = await self._load()
        binp = self._binary()
        if not binp:
            raise ValueError("binaire gophertrunk introuvable — lancez ./install-gophertrunk.sh (local)")
        if self._running():
            return await self.status()
        holders = DEVICE_HOLDERS - {"gophertrunk"}
        if holders:
            raise ValueError(f"Clé RTL-SDR occupée par : {', '.join(sorted(holders))}")
        cmd = [binp, "-headless"]
        cfg_path = cfg.get("config_path") or self._default_config()
        if cfg_path:
            cmd += ["-config", cfg_path]
        self._stderr = []
        DEVICE_HOLDERS.add("gophertrunk")
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        except Exception as e:
            DEVICE_HOLDERS.discard("gophertrunk")
            raise ValueError(f"Démarrage impossible : {e}")
        asyncio.create_task(self._drain())
        await asyncio.sleep(2.5)
        if not self._running():
            DEVICE_HOLDERS.discard("gophertrunk")
            raise ValueError("gophertrunk s'est arrêté immédiatement : " + " ".join(self._stderr[-5:]))
        cfg["enabled"] = True
        await self._save()
        return await self.status()

    async def _drain(self):
        try:
            while self._proc and self._proc.stderr:
                line = await self._proc.stderr.readline()
                if not line:
                    break
                self._stderr.append(line.decode(errors="ignore").rstrip())
                if len(self._stderr) > 200:
                    self._stderr = self._stderr[-200:]
        except Exception:
            pass
        finally:
            DEVICE_HOLDERS.discard("gophertrunk")

    async def stop(self):
        cfg = await self._load()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=6)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
        DEVICE_HOLDERS.discard("gophertrunk")
        cfg["enabled"] = False
        await self._save()
        return await self.status()

    async def _get(self, path, params=None):
        cfg = await self._load()
        async with httpx.AsyncClient(timeout=6) as cli:
            r = await cli.get(f"{cfg['base_url']}{path}", params=params)
            r.raise_for_status()
            return r.json()

    async def calls(self, limit=100):
        try:
            data = await self._get("/api/v1/calls", {"limit": limit})
        except Exception as e:
            raise ValueError(f"GopherTrunk injoignable : {str(e)[:140]}")
        calls = data.get("calls", data) if isinstance(data, dict) else data
        calls = calls or []
        return {"calls": calls, "count": len(calls)}

    async def systems(self):
        for path in ("/api/v1/systems", "/api/v1/trunking/systems"):
            try:
                data = await self._get(path)
                return {"systems": data.get("systems", data) if isinstance(data, dict) else data}
            except Exception:
                continue
        return {"systems": []}

    async def talkgroups(self):
        try:
            data = await self._get("/api/v1/talkgroups")
            return {"talkgroups": data.get("talkgroups", data) if isinstance(data, dict) else data}
        except Exception:
            return {"talkgroups": []}

    async def recording(self, call_id):
        cfg = await self._load()
        async with httpx.AsyncClient(timeout=15) as cli:
            r = await cli.get(f"{cfg['base_url']}/api/v1/calls/{call_id}/audio")
            r.raise_for_status()
            return r.content, r.headers.get("content-type", "audio/wav")

    async def resume_on_startup(self):
        cfg = await self._load()
        if cfg.get("enabled") and self._binary() and not self._running():
            try:
                await self.start()
            except Exception:
                pass

    # ---------------- talkgroup geolocation (live map) ----------------
    async def get_tg_locations(self):
        doc = await db.settings.find_one({"key": "gophertrunk_tg_locations"})
        return doc["value"] if doc and isinstance(doc.get("value"), dict) else {}

    async def set_tg_location(self, tg, lat, lon, label=""):
        locs = await self.get_tg_locations()
        locs[str(tg)] = {"lat": float(lat), "lon": float(lon), "label": label or str(tg)}
        await db.settings.update_one({"key": "gophertrunk_tg_locations"},
            {"$set": {"key": "gophertrunk_tg_locations", "value": locs}}, upsert=True)
        return locs

    async def delete_tg_location(self, tg):
        locs = await self.get_tg_locations()
        locs.pop(str(tg), None)
        await db.settings.update_one({"key": "gophertrunk_tg_locations"},
            {"$set": {"key": "gophertrunk_tg_locations", "value": locs}}, upsert=True)
        return locs


gophertrunk = GopherTrunkManager()
