"""Wideband spectrum occupancy survey.

Continuously sweeps a wide range (rtl_power / hackrf_sweep / soapy_power via
sdr_backends) and builds a persistent occupancy profile: per-bin max-hold,
current level and occupancy % (fraction of sweeps above the noise floor). Flags
contiguous carriers as emitters and raises an alert for NEW emitters
(frequencies never seen before this run). Needs a wideband SDR locally → clean
400 in the cloud. /ingest accepts a real rtl_power CSV so the parser is testable
without hardware.
"""
import asyncio
import time
from pathlib import Path
from statistics import median

import sdr_backends
from scan_engine import DEVICE_HOLDERS
from rf_detector import _parse_rtl_power

MAX_BINS = 480


class SurveyManager:
    def __init__(self):
        self._task = None
        self._running = False
        self._bins = {}
        self._sweeps = 0
        self._floor = None
        self._emitters = []
        self._seen = set()
        self._alerts = []
        self._state = self._idle()

    def _idle(self):
        return {"device": None, "range_mhz": None, "bin_khz": None,
                "started_at": None, "error": None}

    def available(self):
        return any(sdr_backends.tool_available(d) for d in sdr_backends.BACKENDS)

    def _fold(self, points, peak_db):
        if not points:
            return
        dbms = [d for _, d in points]
        floor = median(dbms)
        self._floor = round(floor, 1)
        thresh = floor + peak_db
        self._sweeps += 1
        for f_hz, d in points:
            mhz = round(f_hz / 1e6, 3)
            b = self._bins.get(mhz)
            if b is None:
                b = {"cur": d, "max": d, "hits": 0, "sweeps": 0}
                self._bins[mhz] = b
            b["cur"] = d
            b["max"] = max(b["max"], d)
            b["sweeps"] += 1
            if d >= thresh:
                b["hits"] += 1
        self._detect_emitters(thresh)

    def _detect_emitters(self, thresh):
        items = sorted(self._bins.items())
        runs = []
        cur = None
        for mhz, b in items:
            if b["cur"] >= thresh:
                if cur and mhz - cur["_last"] <= 0.05:
                    cur["_last"] = mhz
                    if b["cur"] > cur["peak_dbm"]:
                        cur["peak_dbm"] = b["cur"]
                        cur["freq_mhz"] = mhz
                else:
                    if cur:
                        runs.append(cur)
                    cur = {"freq_mhz": mhz, "_start": mhz, "_last": mhz, "peak_dbm": b["cur"]}
        if cur:
            runs.append(cur)
        out = []
        for e in runs:
            fm = round(e["freq_mhz"], 4)
            item = {"freq_mhz": fm, "peak_dbm": round(e["peak_dbm"], 1),
                    "width_khz": round((e["_last"] - e["_start"]) * 1000, 1),
                    "snr_db": round(e["peak_dbm"] - (self._floor or 0), 1)}
            out.append(item)
            key = round(fm, 2)
            if key not in self._seen:
                self._seen.add(key)
                if self._sweeps > 1:
                    self._alerts.insert(0, {"freq_mhz": fm, "peak_dbm": item["peak_dbm"],
                                            "ts": time.time(), "snr_db": item["snr_db"]})
                    self._alerts = self._alerts[:60]
        out.sort(key=lambda x: -x["peak_dbm"])
        self._emitters = out

    async def start(self, device="rtl-sdr", band=None, lo_mhz=None, hi_mhz=None,
                    bin_khz=50.0, gain=None, peak_db=8.0):
        if self._running:
            raise ValueError("Survey déjà en cours")
        if device not in sdr_backends.BACKENDS:
            raise ValueError(f"SDR inconnu : {device}")
        if not sdr_backends.tool_available(device):
            b = sdr_backends.BACKENDS[device]
            raise ValueError(f"{b['tool']} introuvable — {b['label']} requis (local)")
        allbands = dict(sdr_backends.WIDE_BANDS)
        if band and band in allbands:
            lo_mhz, hi_mhz = allbands[band][0], allbands[band][1]
        b = sdr_backends.BACKENDS[device]
        if lo_mhz is None or hi_mhz is None:
            lo_mhz, hi_mhz = b["lo"], min(b["hi"], b["lo"] + 200)
        lo_mhz = float(lo_mhz)
        hi_mhz = float(hi_mhz)
        if not (b["lo"] <= lo_mhz < hi_mhz <= b["hi"]):
            raise ValueError(f"Plage hors limite {b['label']} ({b['lo']}–{b['hi']} MHz)")
        busy = sorted(DEVICE_HOLDERS)
        if busy:
            raise ValueError(f"SDR occupé par : {', '.join(busy)}")
        DEVICE_HOLDERS.add("survey")
        self._bins.clear()
        self._seen.clear()
        self._emitters = []
        self._alerts = []
        self._sweeps = 0
        self._floor = None
        self._state = {"device": device, "range_mhz": [lo_mhz, hi_mhz],
                       "bin_khz": bin_khz, "started_at": time.time(), "error": None}
        self._running = True
        self._task = asyncio.create_task(self._run(device, lo_mhz, hi_mhz, bin_khz, gain, peak_db))
        return self.status()

    async def _run(self, device, lo, hi, bin_khz, gain, peak_db):
        out = "/tmp/survey_sweep.csv"
        try:
            while self._running:
                cmd = sdr_backends.build_sweep_cmd(device, lo, hi, bin_khz, gain, out)
                try:
                    proc = await asyncio.create_subprocess_exec(
                        *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
                    _, err = await asyncio.wait_for(proc.communicate(), timeout=120)
                except Exception as ex:
                    self._state["error"] = str(ex)
                    break
                try:
                    text = Path(out).read_text()
                except Exception:
                    self._state["error"] = (err or b"").decode(errors="ignore")[-200:]
                    break
                self._fold(_parse_rtl_power(text), peak_db)
                await asyncio.sleep(0.3)
        except Exception as ex:
            self._state["error"] = str(ex)
        finally:
            self._running = False
            DEVICE_HOLDERS.discard("survey")

    def ingest(self, body, peak_db=8.0):
        text = body.get("csv") or body.get("rtl_power") or ""
        pts = _parse_rtl_power(text) if text else []
        if body.get("points"):
            pts += [(float(p[0]), float(p[1])) for p in body["points"]]
        if not pts:
            return {"accepted": 0}
        self._fold(pts, body.get("peak_db", peak_db))
        return {"accepted": len(pts), "sweeps": self._sweeps}

    def _spectrum(self):
        items = sorted(self._bins.items())
        if len(items) > MAX_BINS:
            step = len(items) // MAX_BINS + 1
            items = items[::step]
        sw = max(self._sweeps, 1)
        return [{"freq_mhz": m, "dbm": round(b["cur"], 1), "max_dbm": round(b["max"], 1),
                 "occupancy": round(b["hits"] / sw, 3)} for m, b in items]

    def data(self):
        return {"spectrum": self._spectrum(), "emitters": self._emitters[:120],
                "alerts": self._alerts[:60], "floor_dbm": self._floor,
                "sweeps": self._sweeps, "bins": len(self._bins)}

    def status(self):
        return {**self._state, "running": self._running, "installed": self.available(),
                "sweeps": self._sweeps, "floor_dbm": self._floor,
                "emitters": len(self._emitters), "new_emitters": len(self._alerts),
                "backends": sdr_backends.detect_backends(),
                "wide_bands": {k: {"lo": a, "hi": b, "label": c}
                               for k, (a, b, c) in sdr_backends.WIDE_BANDS.items()}}

    async def stop(self):
        self._running = False
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except Exception:
                self._task.cancel()
        self._task = None
        DEVICE_HOLDERS.discard("survey")
        return self.status()


survey = SurveyManager()
