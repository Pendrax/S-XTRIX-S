"""Passive scan simulation + correlation engine.

The engine exposes a hardware-adapter abstraction. In this environment a
`MockRTLSDR` adapter synthesises realistic passive GSM observations. On a real
Ubuntu host with an RTL-SDR the same interface would be backed by gr-gsm output
(see `importers.py` for the parsing side already used by file import).
"""
import asyncio
import math
import random
import shutil
import subprocess
from typing import Dict, Optional

from db import db, now_iso, utcnow
from enrichment import operator_name, enrich_cell
from importers import parse_grgsm

LOST_THRESHOLD_S = 12
POWER_SHIFT_DB = 12

BANDS = {
    "GSM900": (1, 124, lambda a: round(935.2 + 0.2 * (a - 1), 3)),
    "DCS1800": (512, 885, lambda a: round(1805.2 + 0.2 * (a - 512), 3)),
}

_FR_OPERATORS = [(208, 1), (208, 10), (208, 15), (208, 20)]


def cell_key(mcc, mnc, lac, cell_id) -> str:
    return f"{mcc}-{mnc}-{lac}-{cell_id}"


def _rand_cell(band: str, base_lat: float, base_lon: float) -> dict:
    lo, hi, f = BANDS.get(band, BANDS["GSM900"])
    arfcn = random.randint(lo, min(hi, lo + 60))
    mcc, mnc = random.choice(_FR_OPERATORS)
    lac = random.randint(1000, 65000)
    cid = random.randint(1000, 65000)
    # ground-truth position within ~2.5 km of the measurement point
    ang = random.random() * 2 * math.pi
    dist = random.uniform(150, 2500)
    dlat = (dist * math.cos(ang)) / 111000.0
    dlon = (dist * math.sin(ang)) / (111000.0 * math.cos(math.radians(base_lat)))
    return {
        "arfcn": arfcn, "mcc": mcc, "mnc": mnc, "lac": lac, "cell_id": cid,
        "frequency_mhz": f(arfcn), "band": band,
        "operator": operator_name(mcc, mnc),
        "true_lat": base_lat + dlat, "true_lon": base_lon + dlon,
        "base_power": random.uniform(-62, -48),
    }


def _haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


async def _get_point(session_id: str):
    return await db.points.find_one({"session_id": session_id}, {"_id": 0}, sort=[("created_at", -1)])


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
                    avg_power=o["power_dbm"], max_power=o["power_dbm"],
                    min_power=o["power_dbm"], enrichment=enrichment)
        doc = cell.model_dump()
        doc["point_stats"] = {}
        _update_estimate(doc, point, o["power_dbm"])
        await db.cells.insert_one(doc)
        await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.cells": 1}})
        await _emit_event(session_id, "new_cell", ckey, "warning",
                          f"Nouvelle cellule détectée {o.get('operator','')} CID {o['cell_id']}",
                          {"arfcn": o["arfcn"], "power_dbm": o["power_dbm"]})
    else:
        n = existing["observation_count"] + 1
        avg = (existing["avg_power"] * existing["observation_count"] + o["power_dbm"]) / n
        updates = {
            "observation_count": n, "last_seen": ts, "avg_power": round(avg, 2),
            "max_power": max(existing["max_power"], o["power_dbm"]),
            "min_power": min(existing["min_power"], o["power_dbm"]),
            "arfcn": o["arfcn"], "frequency_mhz": o["frequency_mhz"],
        }
        if existing.get("status") == "lost":
            updates["status"] = "active"
            await _emit_event(session_id, "reappear", ckey, "warning",
                              f"Réapparition cellule CID {o['cell_id']}", {})
        if existing.get("arfcn") != o["arfcn"]:
            await _emit_event(session_id, "arfcn_change", ckey, "warning",
                              f"Changement ARFCN {existing.get('arfcn')} → {o['arfcn']} (CID {o['cell_id']})",
                              {"from": existing.get("arfcn"), "to": o["arfcn"]})
        if abs(o["power_dbm"] - existing["avg_power"]) >= POWER_SHIFT_DB:
            await _emit_event(session_id, "power_shift", ckey, "info",
                              f"Variation puissance {existing['avg_power']:.0f} → {o['power_dbm']:.0f} dBm (CID {o['cell_id']})",
                              {"from": existing["avg_power"], "to": o["power_dbm"]})
        if session_id not in existing.get("session_ids", []):
            updates["session_ids"] = existing.get("session_ids", []) + [session_id]
        doc = {**existing, **updates}
        doc.setdefault("point_stats", {})
        _update_estimate(doc, point, o["power_dbm"])
        await db.cells.update_one({"cell_key": ckey}, {"$set": {
            **updates,
            "point_stats": doc["point_stats"],
            "est_lat": doc["est_lat"], "est_lon": doc["est_lon"],
            "confidence": doc["confidence"],
        }})

    await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.observations": 1}})
    return obs


def _update_estimate(cell_doc: dict, point: Optional[dict], power_dbm: float):
    ps = cell_doc.setdefault("point_stats", {})
    if point:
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


class MockRTLSDR:
    """Synthesises passive GSM observations around the measurement point."""

    def __init__(self, session: dict, point: dict):
        bands = session.get("bands") or ["GSM900"]
        self.cells = [_rand_cell(random.choice(bands), point["lat"], point["lon"])
                      for _ in range(random.randint(4, 7))]
        self.point = point
        self.frame = 0

    def sweep(self) -> list:
        self.frame += 51
        out = []
        for c in self.cells:
            if random.random() < 0.12:
                continue  # intermittent fade
            d = max(_haversine(self.point["lat"], self.point["lon"], c["true_lat"], c["true_lon"]), 30)
            power = c["base_power"] - 10 * 3.2 * math.log10(d / 100.0) + random.uniform(-3, 3)
            power = round(max(-110, min(-40, power)), 1)
            neighbors = [x["arfcn"] for x in random.sample(self.cells, min(3, len(self.cells)))
                         if x["arfcn"] != c["arfcn"]]
            out.append({
                "arfcn": c["arfcn"], "mcc": c["mcc"], "mnc": c["mnc"], "lac": c["lac"],
                "cell_id": c["cell_id"], "frequency_mhz": c["frequency_mhz"],
                "band": c["band"], "operator": c["operator"], "power_dbm": power,
                "neighbors": neighbors, "frame_number": self.frame,
                "raw": f"ARFCN:{c['arfcn']} CID:{c['cell_id']} LAC:{c['lac']} "
                       f"MCC:{c['mcc']} MNC:{c['mnc']} Pwr:{power}",
            })
        return out

    def maybe_mutate(self):
        r = random.random()
        if r < 0.10 and len(self.cells) < 9:
            self.cells.append(_rand_cell(self.cells[0]["band"], self.point["lat"], self.point["lon"]))
        elif r < 0.16 and len(self.cells) > 3:
            self.cells.pop(random.randrange(len(self.cells)))
        elif r < 0.24:
            c = random.choice(self.cells)
            lo, hi, f = BANDS.get(c["band"], BANDS["GSM900"])
            c["arfcn"] = random.randint(lo, min(hi, lo + 60))
            c["frequency_mhz"] = f(c["arfcn"])


def detect_rtlsdr() -> bool:
    """Return True if a real RTL-SDR device is present (via rtl_test)."""
    if not shutil.which("rtl_test"):
        return False
    out = ""
    try:
        r = subprocess.run(["rtl_test", "-t"], capture_output=True, timeout=5, text=True)
        out = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        for chunk in (e.stdout, e.stderr, getattr(e, "output", None)):
            if chunk:
                out += chunk.decode(errors="ignore") if isinstance(chunk, bytes) else str(chunk)
    except Exception:
        return False
    return ("Found" in out) and ("No supported devices" not in out)


def hardware_ready() -> bool:
    """Real scan requires both an RTL-SDR device and gr-gsm's grgsm_scanner."""
    return detect_rtlsdr() and shutil.which("grgsm_scanner") is not None


class RealRTLSDR:
    """Drives a real RTL-SDR via gr-gsm (grgsm_scanner) for passive GSM cell scan.

    Runs grgsm_scanner per configured band each sweep and parses the detected
    cells into the same observation schema used by the simulator, so the whole
    downstream pipeline (cells / events / PCAP / map) is identical.
    """

    def __init__(self, session: dict, point: dict):
        self.bands = session.get("bands") or ["GSM900"]
        self.gain = session.get("gain")
        self.point = point
        self.errors = 0

    async def sweep(self) -> list:
        out = []
        for band in self.bands:
            cmd = ["grgsm_scanner", "-b", band]
            if self.gain and str(self.gain).lower() != "auto":
                cmd += ["-g", str(self.gain)]
            proc = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=180)
                out.extend(parse_grgsm(stdout.decode(errors="ignore")))
                self.errors = 0
            except Exception:
                self.errors += 1
                if proc:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        return out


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
        point = await _get_point(session_id)
        if not point:
            from models import MeasurementPoint
            mp = MeasurementPoint(session_id=session_id, name="Position par défaut",
                                  lat=48.8566, lon=2.3522, source="manual",
                                  notes="Créé automatiquement (pas de GPS)")
            await db.points.insert_one(mp.model_dump())
            point = mp.model_dump()
        mode = session.get("mode", "simulator")
        hardware = mode == "hardware"
        adapter = RealRTLSDR(session, point) if hardware else MockRTLSDR(session, point)
        try:
            while True:
                point = await _get_point(session_id) or point
                adapter.point = point
                if hardware:
                    rows = await adapter.sweep()
                else:
                    adapter.maybe_mutate()
                    rows = adapter.sweep()
                for o in rows:
                    await ingest_observation(session_id, o, point)
                await self._check_lost(session_id)
                await asyncio.sleep(3.0 if hardware else 2.0)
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
