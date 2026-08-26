"""Counter-surveillance (TSCM) — detect hostile RF scanners/monitors near you.

Python port of sec0ps/rf_surveillance's detection engine: passively sweeps the
spectrum (wideband SDR via sdr_backends) and classifies suspicious activity into
four patterns — sequential scan, random scan, targeted monitoring, active probe
(direction-finding) — with per-device fingerprinting and a 0–10 threat score.
Detections persist to Mongo + optional webhook alert. Live sweeps need the SDR
hardware locally (gated 400 in cloud); the analyzer is also fed via /ingest and
is fully real and testable. Nothing simulated.
"""
import asyncio
import hashlib
import statistics
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from db import db
import sdr_backends
from rf_detector import _parse_rtl_power, _detect_signals

DEFAULT = {
    "enabled": False, "device": "hackrf", "bands": ["lte_b8_dl", "lte_b3_dl"],
    "signal_threshold": -70.0, "active_probe_threshold": -20.0,
    "min_hop_rate": 8.0, "max_dwell_s": 10.0, "gain": "auto", "webhook": True,
}
CLASSES = {"consumer": "Grand public", "commercial": "Commercial", "professional": "Professionnel"}
TYPE_BASE = {"active_probe": 7, "targeted_monitoring": 6, "sequential_scan": 5, "random_scan": 4}


class SurveillanceMonitor:
    def __init__(self):
        self._cfg = None
        self._task = None
        self._running = False
        self._hist = deque(maxlen=4000)   # (ts, freq_mhz, dbm)
        self._dwell = {}                  # freq_mhz -> {first_ts,last_ts,peaks[]}
        self._devices = {}                # device_id -> tracking
        self._log = []
        self._sweeps = 0
        self._last_error = None

    async def _load(self):
        if self._cfg is None:
            doc = await db.settings.find_one({"key": "surveillance_config"})
            val = doc["value"] if doc and isinstance(doc.get("value"), dict) else {}
            self._cfg = {**DEFAULT, **val}
        return self._cfg

    async def _save(self):
        await db.settings.update_one({"key": "surveillance_config"},
            {"$set": {"key": "surveillance_config", "value": self._cfg}}, upsert=True)

    async def set_config(self, payload):
        cfg = await self._load()
        if payload.get("device"):
            if payload["device"] not in sdr_backends.BACKENDS:
                raise ValueError(f"SDR inconnu : {payload['device']}")
            cfg["device"] = payload["device"]
        if isinstance(payload.get("bands"), list) and payload["bands"]:
            cfg["bands"] = [b for b in payload["bands"] if b in sdr_backends.WIDE_BANDS]
        for k in ("signal_threshold", "active_probe_threshold", "min_hop_rate", "max_dwell_s"):
            if k in payload:
                cfg[k] = float(payload[k])
        if "gain" in payload:
            cfg["gain"] = payload["gain"]
        if "webhook" in payload:
            cfg["webhook"] = bool(payload["webhook"])
        await self._save()
        return await self.status()

    # -------- fingerprint + threat --------
    def _fingerprint(self, freq, peak, bw_khz):
        band = round(freq, 1)
        lvl = int((peak or -99) // 5) * 5
        raw = f"{band}|{lvl}|{round((bw_khz or 0) / 12.5) * 12.5}"
        dev_id = "RF_SCAN_" + hashlib.sha1(raw.encode()).hexdigest()[:12]
        if peak >= -20:
            soph = "professional"
        elif peak >= -50:
            soph = "commercial"
        else:
            soph = "consumer"
        return dev_id, soph

    def _threat(self, dtype, soph, persistence, peak):
        s = TYPE_BASE.get(dtype, 3) + {"professional": 2, "commercial": 1, "consumer": 0}[soph]
        s += 1 if persistence >= 5 else 0
        s += 1 if peak >= -20 else 0
        s = max(1, min(10, s))
        sev = "critical" if s >= 8 else "high" if s >= 6 else "warning" if s >= 4 else "info"
        return s, sev

    def _make(self, ts, dtype, freq, peak, bw_khz, extra=None):
        dev_id, soph = self._fingerprint(freq, peak, bw_khz)
        tr = self._devices.setdefault(dev_id, {"first_ts": ts, "count": 0, "behaviors": {}})
        tr["last_ts"] = ts
        tr["count"] += 1
        tr["behaviors"][dtype] = tr["behaviors"].get(dtype, 0) + 1
        score, sev = self._threat(dtype, soph, tr["count"], peak)
        return {"ts": ts, "iso": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
                "type": dtype, "freq_mhz": round(freq, 4), "peak_dbm": round(peak, 1),
                "device_id": dev_id, "sophistication": soph, "class_label": CLASSES[soph],
                "threat_score": score, "severity": sev, "persistence": tr["count"],
                "first_seen": tr["first_ts"], "extra": extra or {}}

    async def analyze_batch(self, signals, ts=None):
        ts = ts or time.time()
        cfg = await self._load()
        dets = []
        strong = []
        for s in signals:
            try:
                f = float(s.get("freq_mhz"))
                pk = float(s.get("peak_dbm", s.get("power_dbm", s.get("rssi", -99))))
            except (TypeError, ValueError):
                continue
            if pk < cfg["signal_threshold"]:
                continue
            self._hist.append((ts, f, pk))
            strong.append((f, pk, s))
            d = self._dwell.setdefault(round(f, 3), {"first_ts": ts, "last_ts": ts, "peaks": []})
            d["last_ts"] = ts
            d["peaks"] = (d["peaks"] + [pk])[-40:]

        # active probes (strong brief emissions — DF / probe equipment)
        for f, pk, s in strong:
            if pk >= cfg["active_probe_threshold"]:
                dets.append(self._make(ts, "active_probe", f, pk, s.get("bandwidth_khz"),
                                        {"snr_db": s.get("snr_db")}))

        # scan detection over the last 5 s
        recent = [(t, f, p) for (t, f, p) in self._hist if ts - t <= 5.0]
        distinct = sorted({round(f, 3) for _, f, _ in recent})
        hop_rate = len(distinct) / 5.0
        spacings = [round(distinct[i + 1] - distinct[i], 4) for i in range(len(distinct) - 1)]
        med = statistics.median(spacings) if spacings else 0
        regular = len(spacings) >= 3 and med > 0 and statistics.pstdev(spacings) < 0.4 * med
        if hop_rate >= cfg["min_hop_rate"] and len(distinct) >= 6 and strong:
            dtype = "sequential_scan" if regular else "random_scan"
            fmax = max(strong, key=lambda x: x[1])
            dets.append(self._make(ts, dtype, fmax[0], fmax[1], fmax[2].get("bandwidth_khz"),
                                    {"hop_rate": round(hop_rate, 1), "channels": len(distinct),
                                     "spacing_khz": round(med * 1000, 1) if med else None}))

        # targeted monitoring (sustained low-variance presence on one frequency)
        for fk, d in list(self._dwell.items()):
            dwell = d["last_ts"] - d["first_ts"]
            if dwell >= cfg["max_dwell_s"] and len(d["peaks"]) >= 5:
                var = statistics.pstdev(d["peaks"]) if len(d["peaks"]) > 1 else 0
                if var < 5.0:
                    dets.append(self._make(ts, "targeted_monitoring", fk, max(d["peaks"]), None,
                                            {"dwell_s": round(dwell, 1), "power_var_db": round(var, 1)}))
                    d["first_ts"] = ts   # reset window to avoid repeat spam

        for det in dets:
            await self._persist(det, cfg)
        return {"analyzed": len(signals), "detections": dets,
                "hop_rate": round(hop_rate, 2), "distinct_freqs": len(distinct)}

    async def _persist(self, det, cfg):
        try:
            await db.surveillance_detections.insert_one(dict(det))
        except Exception:
            pass
        self._log = (self._log + [f"{time.strftime('%H:%M:%S')} {det['type']} "
                                  f"{det['freq_mhz']}MHz S{det['threat_score']}"])[-80:]
        if cfg.get("webhook") and det["threat_score"] >= 6:
            try:
                import station
                await station.station._dispatch(
                    "surveillance", det["severity"],
                    f"Scanner hostile détecté : {det['type']} @ {det['freq_mhz']} MHz "
                    f"(menace {det['threat_score']}/10, {det['class_label']})", det)
            except Exception:
                pass

    async def detections(self, limit=300, dtype=None):
        q = {"type": dtype} if dtype else {}
        try:
            docs = await db.surveillance_detections.find(q, {"_id": 0}).sort("ts", -1).to_list(limit)
        except Exception:
            docs = []
        by = {}
        for d in docs:
            by[d["type"]] = by.get(d["type"], 0) + 1
        devs = sorted(self._devices.items(), key=lambda kv: -kv[1]["count"])[:50]
        return {"detections": docs, "count": len(docs), "by_type": by,
                "devices": [{"device_id": k, **v} for k, v in devs]}

    async def clear(self):
        try:
            await db.surveillance_detections.delete_many({})
        except Exception:
            pass
        self._hist.clear(); self._dwell.clear(); self._devices.clear()
        self._log = []; self._sweeps = 0
        return {"cleared": True}

    async def status(self):
        cfg = await self._load()
        return {**cfg, "running": self._running,
                "backend_available": sdr_backends.tool_available(cfg["device"]),
                "backends": sdr_backends.detect_backends(),
                "sweeps": self._sweeps, "tracked_devices": len(self._devices),
                "log": self._log[-40:], "error": self._last_error}

    # -------- live sweep loop (hardware) --------
    async def start(self):
        from scan_engine import DEVICE_HOLDERS
        cfg = await self._load()
        if self._running:
            return await self.status()
        if not sdr_backends.tool_available(cfg["device"]):
            b = sdr_backends.BACKENDS[cfg["device"]]
            raise ValueError(f"{b['tool']} introuvable — {b['label']} requis (local)")
        busy = DEVICE_HOLDERS - {"surveillance"}
        if busy:
            raise ValueError(f"SDR occupé par : {', '.join(sorted(busy))}")
        DEVICE_HOLDERS.add("surveillance")
        self._running = True
        cfg["enabled"] = True
        await self._save()
        self._task = asyncio.create_task(self._run())
        return await self.status()

    async def _run(self):
        from scan_engine import DEVICE_HOLDERS
        cfg = self._cfg
        try:
            while self._running:
                for bk in cfg["bands"]:
                    if not self._running:
                        break
                    rng = sdr_backends.WIDE_BANDS.get(bk)
                    if not rng:
                        continue
                    lo, hi, _ = rng
                    out = "/tmp/surv_sweep.csv"
                    try:
                        cmd = sdr_backends.build_sweep_cmd(cfg["device"], lo, hi, 100.0, cfg.get("gain"), out)
                        proc = await asyncio.create_subprocess_exec(
                            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
                        await asyncio.wait_for(proc.communicate(), timeout=120)
                        text = Path(out).read_text()
                    except Exception as e:
                        self._last_error = str(e)[:160]
                        continue
                    pts = _parse_rtl_power(text)
                    sigs, _floor = _detect_signals(pts, peak_db=6.0)
                    await self.analyze_batch(sigs)
                    self._sweeps += 1
                    await asyncio.sleep(0.3)
                await asyncio.sleep(0.5)
        except Exception as e:
            self._last_error = str(e)[:160]
        finally:
            self._running = False
            DEVICE_HOLDERS.discard("surveillance")

    async def stop(self):
        from scan_engine import DEVICE_HOLDERS
        self._running = False
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except Exception:
                self._task.cancel()
        self._task = None
        DEVICE_HOLDERS.discard("surveillance")
        cfg = await self._load()
        cfg["enabled"] = False
        await self._save()
        return await self.status()

    async def resume_on_startup(self):
        cfg = await self._load()
        if cfg.get("enabled") and sdr_backends.tool_available(cfg["device"]):
            try:
                await self.start()
            except Exception:
                pass


surveillance = SurveillanceMonitor()
