"""Passive scan + correlation engine.

The engine drives a real RTL-SDR through gr-gsm (`grgsm_scanner`) — see
`RealRTLSDR`. There is no simulated data source: a passive scan requires real
hardware and is blocked otherwise. `importers.py` handles the file-import side.
"""
import asyncio
import logging
import os
import shutil
import subprocess
import time
from typing import Dict, Optional

from db import db, now_iso, utcnow
from enrichment import operator_name, enrich_cell
from importers import parse_grgsm

LOST_THRESHOLD_S = 12
POWER_SHIFT_DB = 12

log = logging.getLogger("scan_engine")

BANDS = {
    "GSM900": (1, 124, lambda a: round(935.2 + 0.2 * (a - 1), 3)),
    "DCS1800": (512, 885, lambda a: round(1805.2 + 0.2 * (a - 512), 3)),
}

_FR_OPERATORS = [(208, 1), (208, 10), (208, 15), (208, 20)]

# Raw output of the last grgsm_scanner sweep per session (diagnostics only).
SCAN_DIAG: Dict[str, dict] = {}

# Components currently holding the RTL-SDR ("scan", "livemon"): while non-empty
# nothing else may open the dongle (rtl_test included).
DEVICE_HOLDERS: set = set()

_DETECT_CACHE = {"ts": 0.0, "value": False, "raw": ""}
_DETECT_TTL = 45.0


def cell_key(mcc, mnc, lac, cell_id) -> str:
    return f"{mcc}-{mnc}-{lac}-{cell_id}"


async def _get_point(session_id: str):
    return await db.points.find_one({"session_id": session_id}, {"_id": 0}, sort=[("created_at", -1)])


async def latest_point(session_id: str):
    """Most recent measurement point of a session (None if the position is
    unknown — no position is ever fabricated here)."""
    return await _get_point(session_id)


async def _emit_event(session_id, etype, ckey, severity, message, details=None):
    from models import Event
    ev = Event(session_id=session_id, type=etype, cell_key=ckey,
               severity=severity, message=message, details=details or {})
    await db.events.insert_one(ev.model_dump())
    await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.events": 1}})


async def ingest_observation(session_id: str, o: dict, point: Optional[dict] = None):
    """Store an observation, upsert its cell, run correlation and emit events."""
    from models import Observation, Cell

    ckey = cell_key(o["mcc"], o["mnc"], o["lac"], o["cell_id"])
    o = {**o, "cell_key": ckey}
    if point:
        o["point_id"] = point.get("id")
    p = o.get("power_dbm")  # may be None: level not reported by the source
    obs = Observation(session_id=session_id, **{k: v for k, v in o.items()
                                                 if k in Observation.model_fields})
    await db.observations.insert_one(obs.model_dump())

    existing = await db.cells.find_one({"cell_key": ckey}, {"_id": 0})
    ts = now_iso()

    if not existing:
        enrichment = enrich_cell(o["mcc"], o["mnc"], o["lac"], o["cell_id"])
        cell = Cell(cell_key=ckey, session_ids=[session_id], mcc=o["mcc"], mnc=o["mnc"],
                    lac=o["lac"], cell_id=o["cell_id"], arfcn=o["arfcn"],
                    frequency_mhz=o["frequency_mhz"], operator=o.get("operator", ""),
                    band=o.get("band", ""), observation_count=1,
                    avg_power=p, max_power=p, min_power=p,
                    power_samples=1 if p is not None else 0, enrichment=enrichment)
        doc = cell.model_dump()
        doc["point_stats"] = {}
        from gsm_decoder import real_broadcast as _rb
        doc["broadcast"] = _rb(o.get("neighbors"), o.get("ciphering"), o.get("cro"),
                               si=o.get("si"))
        _update_estimate(doc, point, p)
        await db.cells.insert_one(doc)
        await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.cells": 1}})
        await _emit_event(session_id, "new_cell", ckey, "warning",
                          f"Nouvelle cellule détectée {o.get('operator','')} CID {o['cell_id']}",
                          {"arfcn": o["arfcn"], "power_dbm": p})
    else:
        n = existing["observation_count"] + 1
        prev_avg = existing.get("avg_power")
        updates = {
            "observation_count": n, "last_seen": ts,
            "arfcn": o["arfcn"], "frequency_mhz": o["frequency_mhz"],
        }
        if p is not None:
            samples = existing.get("power_samples")
            if samples is None:
                samples = existing["observation_count"] if prev_avg is not None else 0
            updates["power_samples"] = samples + 1
            updates["avg_power"] = round(((prev_avg or 0.0) * samples + p) / (samples + 1), 2)
            mx, mn = existing.get("max_power"), existing.get("min_power")
            updates["max_power"] = p if mx is None else max(mx, p)
            updates["min_power"] = p if mn is None else min(mn, p)
        if existing.get("status") == "lost":
            updates["status"] = "active"
            await _emit_event(session_id, "reappear", ckey, "warning",
                              f"Réapparition cellule CID {o['cell_id']}", {})
        if existing.get("arfcn") != o["arfcn"]:
            await _emit_event(session_id, "arfcn_change", ckey, "warning",
                              f"Changement ARFCN {existing.get('arfcn')} → {o['arfcn']} (CID {o['cell_id']})",
                              {"from": existing.get("arfcn"), "to": o["arfcn"]})
        if p is not None and prev_avg is not None and abs(p - prev_avg) >= POWER_SHIFT_DB:
            await _emit_event(session_id, "power_shift", ckey, "info",
                              f"Variation puissance {prev_avg:.0f} → {p:.0f} dBm (CID {o['cell_id']})",
                              {"from": prev_avg, "to": p})
        if session_id not in existing.get("session_ids", []):
            updates["session_ids"] = existing.get("session_ids", []) + [session_id]
        if any(o.get(k) for k in ("neighbors", "ciphering", "cro", "si")):
            from gsm_decoder import real_broadcast as _rb2
            updates["broadcast"] = _merge_broadcast(
                existing.get("broadcast"),
                _rb2(o.get("neighbors"), o.get("ciphering"), o.get("cro"), si=o.get("si")))
        doc = {**existing, **updates}
        doc.setdefault("point_stats", {})
        _update_estimate(doc, point, p)
        await db.cells.update_one({"cell_key": ckey}, {"$set": {
            **updates,
            "point_stats": doc["point_stats"],
            "est_lat": doc["est_lat"], "est_lon": doc["est_lon"],
            "confidence": doc["confidence"],
        }})

    await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.observations": 1}})
    return obs


def _merge_broadcast(old: Optional[dict], new: dict) -> dict:
    """Keep previously observed SI values when the new frame did not carry them."""
    if not old:
        return new
    out = dict(old)
    for k, v in new.items():
        if isinstance(v, dict):
            merged = dict(out.get(k) or {})
            merged.update({kk: vv for kk, vv in v.items()
                           if vv is not None or kk not in merged})
            out[k] = merged
        elif isinstance(v, list):
            out[k] = v or out.get(k) or []
        elif v is not None:
            out[k] = v
    return out


def _update_estimate(cell_doc: dict, point: Optional[dict], power_dbm: Optional[float]):
    ps = cell_doc.setdefault("point_stats", {})
    if point and power_dbm is not None:
        pid = point.get("id", "default")
        pw_lin = 10 ** (power_dbm / 10.0)
        entry = ps.get(pid, {"lat": point["lat"], "lon": point["lon"], "pw_sum": 0.0, "n": 0})
        entry["pw_sum"] += pw_lin
        entry["n"] += 1
        entry["lat"], entry["lon"] = point["lat"], point["lon"]
        ps[pid] = entry
    if ps:
        tot = sum(e["pw_sum"] for e in ps.values()) or 1.0
        cell_doc["est_lat"] = round(sum(e["lat"] * e["pw_sum"] for e in ps.values()) / tot, 6)
        cell_doc["est_lon"] = round(sum(e["lon"] * e["pw_sum"] for e in ps.values()) / tot, 6)
    n_points = len(ps)
    total_obs = cell_doc.get("observation_count", 0)
    base = min(total_obs / 40.0, 0.5)
    conf = base + min(n_points * 0.2, 0.45)
    if n_points <= 1:
        conf = min(conf, 0.35)  # single vantage point stays indicative only
    cell_doc["confidence"] = round(min(conf, 0.95), 2)


def detect_rtlsdr() -> bool:
    """Return True if a real RTL-SDR device is present (via rtl_test).

    Result is cached: `rtl_test` OPENS the dongle, so polling it from the UI
    would keep the device busy and make grgsm_livemon / grgsm_scanner fail with
    `usb_claim_interface error`. While the dongle is held by a scan or livemon,
    the last known state is returned instead of touching the hardware.
    """
    now = time.time()
    if now - _DETECT_CACHE["ts"] < _DETECT_TTL:
        return _DETECT_CACHE["value"]
    if DEVICE_HOLDERS:
        return _DETECT_CACHE["value"]
    if not shutil.which("rtl_test"):
        _DETECT_CACHE.update(ts=now, value=False, raw="rtl_test introuvable")
        return False
    out = ""
    try:
        r = subprocess.run(["rtl_test", "-t"], capture_output=True, timeout=5, text=True)
        out = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        for chunk in (e.stdout, e.stderr, getattr(e, "output", None)):
            if chunk:
                out += chunk.decode(errors="ignore") if isinstance(chunk, bytes) else str(chunk)
    except Exception as e:
        _DETECT_CACHE.update(ts=now, value=False, raw=f"rtl_test: {e}")
        return False
    value = ("Found" in out) and ("No supported devices" not in out)
    _DETECT_CACHE.update(ts=now, value=value, raw=out.strip()[-1500:])
    return value


def detect_raw() -> str:
    return _DETECT_CACHE["raw"]


def hardware_ready() -> bool:
    """Real scan requires both an RTL-SDR device and gr-gsm's grgsm_scanner."""
    return detect_rtlsdr() and shutil.which("grgsm_scanner") is not None


class RealRTLSDR:
    """Drives a real RTL-SDR via gr-gsm (grgsm_scanner) for passive GSM cell scan.

    Runs grgsm_scanner per configured band each sweep and parses the detected
    cells into the shared observation schema, so the whole downstream pipeline
    (cells / events / PCAP / map) is identical.
    """

    def __init__(self, session: dict, point: dict):
        self.session_id = session.get("id")
        self.bands = session.get("bands") or ["GSM900"]
        self.gain = session.get("gain")
        self.point = point
        self.errors = 0

    async def sweep(self) -> list:
        out = []
        diag = {}
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        DEVICE_HOLDERS.add("scan")
        try:
            for band in self.bands:
                out.extend(await self._sweep_band(band, env, diag))
        finally:
            DEVICE_HOLDERS.discard("scan")
        if self.session_id:
            SCAN_DIAG[self.session_id] = {"ts": now_iso(), "bands": diag}
        return out

    async def _sweep_band(self, band: str, env: dict, diag: dict) -> list:
        cmd = ["grgsm_scanner", "-b", band]
        if self.gain and str(self.gain).lower() != "auto":
            cmd += ["-g", str(self.gain)]
        rows_out, raw_lines, stderr_tail, error, proc, found = [], [], "", None, None, 0
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env=env)
            loop = asyncio.get_event_loop()
            deadline = loop.time() + 150
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                try:
                    line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                if not line:
                    break  # EOF : grgsm_scanner a terminé le balayage
                text = line.decode(errors="ignore").rstrip()
                if text.strip():
                    raw_lines.append(text)
                rows = parse_grgsm(text)
                rows_out.extend(rows)
                found += len(rows)
            try:
                err = await asyncio.wait_for(proc.stderr.read(4000), timeout=1.5)
                stderr_tail = err.decode(errors="ignore").strip()
            except Exception:
                pass
            self.errors = 0
            log.info("grgsm_scanner band=%s -> %d cellule(s) (%d ligne(s) brutes)",
                     band, found, len(raw_lines))
        except Exception as e:
            self.errors += 1
            error = str(e)
            log.warning("grgsm_scanner erreur (band=%s): %s", band, e)
        finally:
            if proc and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
        diag[band] = {
            "cmd": " ".join(cmd),
            "returncode": proc.returncode if proc else None,
            "cells_parsed": found,
            "raw_lines": raw_lines[-25:],
            "stderr_tail": stderr_tail[-2500:],
            "error": error,
        }
        return rows_out


class ScanManager:
    def __init__(self):
        self._tasks: Dict[str, asyncio.Task] = {}

    def is_running(self, session_id: str) -> bool:
        t = self._tasks.get(session_id)
        return t is not None and not t.done()

    async def start(self, session_id: str):
        if self.is_running(session_id):
            return
        self._tasks[session_id] = asyncio.create_task(self._loop(session_id))

    async def stop(self, session_id: str):
        t = self._tasks.pop(session_id, None)
        if t:
            t.cancel()

    async def _loop(self, session_id: str):
        session = await db.sessions.find_one({"id": session_id}, {"_id": 0})
        # No position is ever fabricated: without a measurement point the cells
        # are still recorded, simply without an estimated location.
        point = await _get_point(session_id)
        if not hardware_ready():
            await db.sessions.update_one(
                {"id": session_id},
                {"$set": {"status": "stopped", "stopped_at": now_iso()}})
            return
        adapter = RealRTLSDR(session, point)
        try:
            while True:
                point = await _get_point(session_id) or point
                adapter.point = point
                rows = await adapter.sweep()
                for o in rows:
                    await ingest_observation(session_id, o, point)
                await self._check_lost(session_id)
                await asyncio.sleep(3.0)
        except asyncio.CancelledError:
            pass

    async def _check_lost(self, session_id: str):
        cutoff = utcnow().timestamp() - LOST_THRESHOLD_S
        cursor = db.cells.find({"status": "active", "session_ids": session_id}, {"_id": 0})
        async for c in cursor:
            try:
                from datetime import datetime
                last = datetime.fromisoformat(c["last_seen"]).timestamp()
            except Exception:
                continue
            if last < cutoff:
                await db.cells.update_one({"cell_key": c["cell_key"]}, {"$set": {"status": "lost"}})
                await _emit_event(session_id, "lost", c["cell_key"], "critical",
                                  f"Perte cellule CID {c['cell_id']}", {})


manager = ScanManager()
