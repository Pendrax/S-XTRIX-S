"""Broadband RF detector — sweep the Sub-GHz spectrum and identify signals.

Two parts:

1. **Base de protocoles** — the bundled *RF Protocol Database*
   (Ringmast4r/RF-Protocol-Database, 692 Sub-GHz device signatures across the
   300–928 MHz ISM spectrum). Pure data → browsable/searchable everywhere,
   used as the base of "flags" to identify what a detected carrier could be.

2. **Balayage RF** — a real spectrum sweep via `rtl_power`: it walks an ISM
   band, detects carriers above the noise floor, and matches each detected
   frequency against the database (exact frequency + same ISM band). Needs the
   RTL-SDR key → blocked (HTTP 400) in the cloud, like every hardware feature.
   Nothing is simulated.
"""
import asyncio
import json
import shutil
import time
from pathlib import Path

import sdr_backends
from statistics import median

from scan_engine import DEVICE_HOLDERS
from gsm_decoder import arfcn_from_freq_dl

DB_PATH = Path(__file__).parent / "data" / "rf_protocols.json"

# Sweep band presets (MHz) — within the RTL-SDR tuning range.
BANDS = {
    "ism315": (313.0, 317.0, "315 MHz ISM"),
    "ism433": (433.0, 434.8, "433 MHz ISM"),
    "ism868": (868.0, 870.0, "868 MHz SRD (EU)"),
    "ism915": (902.0, 928.0, "915 MHz ISM (US)"),
    "gsm900": (935.0, 960.0, "GSM900 DL (→ livemon)"),
    "gsm850": (869.0, 894.0, "GSM850 DL (→ livemon)"),
    "subghz": (300.0, 928.0, "Sub-GHz complet"),
}

# ISM sub-bands used to label a detected frequency and group DB matches.
ISM_BANDS = [
    (300e6, 350e6, "300–350 MHz"),
    (386e6, 400e6, "390 MHz"),
    (400e6, 470e6, "433 MHz ISM"),
    (779e6, 787e6, "780 MHz"),
    (863e6, 873e6, "868 MHz SRD"),
    (900e6, 930e6, "915 MHz ISM"),
]

_DB = None


def _load_db():
    global _DB
    if _DB is None:
        with open(DB_PATH, encoding="utf-8") as f:
            _DB = json.load(f)
    return _DB


def band_label(freq_hz):
    for lo, hi, label in ISM_BANDS:
        if lo <= freq_hz <= hi:
            return label
    return None


def _gsm_hint(freq_hz):
    """If a detected carrier lands on a GSM downlink grid, return its ARFCN."""
    m = arfcn_from_freq_dl(freq_hz / 1e6, tol_khz=120.0)
    if m:
        return {"arfcn": m["arfcn"], "band": m["band"], "offset_khz": m["offset_khz"]}
    return None


def stats():
    db = _load_db()
    devs = db.get("devices", [])
    return {"version": db.get("version"),
            "total": db.get("total_devices") or len(devs),
            "with_frequency": sum(1 for d in devs if d.get("frequency")),
            "categories": db.get("categories", {}),
            "sources": db.get("sources", {}),
            "modulations": sorted({d.get("modulation") for d in devs
                                   if d.get("modulation")})[:60]}


def search(q="", category="", manufacturer="", modulation="", band="", limit=200):
    db = _load_db()
    devs = db.get("devices", [])
    ql = (q or "").lower().strip()
    out = []
    for d in devs:
        name = (d.get("name") or "").lower()
        man = (d.get("manufacturer") or "")
        if ql and ql not in name and ql not in man.lower() \
                and ql not in (d.get("device_id") or "").lower():
            continue
        if category and d.get("category") != category:
            continue
        if manufacturer and man != manufacturer:
            continue
        if modulation and (d.get("modulation") or "") != modulation:
            continue
        if band:
            f = d.get("frequency")
            if not f or band_label(f) != band:
                continue
        out.append(d)
        if len(out) >= limit:
            break
    return {"devices": out, "count": len(out), "total": len(devs)}


def match_frequency(freq_hz, tol_hz=200e3, limit=10):
    """Return DB device signatures that could match a detected carrier."""
    db = _load_db()
    exact, bandm = [], []
    lbl = band_label(freq_hz)
    for d in db.get("devices", []):
        f = d.get("frequency")
        if not f:
            continue
        if abs(f - freq_hz) <= tol_hz:
            exact.append(d)
        elif lbl and band_label(f) == lbl:
            bandm.append(d)
    return {"band": lbl,
            "exact": [_slim(d) for d in exact[:limit]], "exact_count": len(exact),
            "band_matches": [_slim(d) for d in bandm[:limit]], "band_count": len(bandm)}


def _slim(d):
    return {"name": d.get("name"), "manufacturer": d.get("manufacturer"),
            "category": d.get("category"), "modulation": d.get("modulation"),
            "frequency": d.get("frequency"), "device_id": d.get("device_id")}


# ------------------------------- live sweep -------------------------------
def _rtl_power_bin():
    return shutil.which("rtl_power")


def _parse_rtl_power(text: str):
    """Parse rtl_power CSV → list of (freq_hz, dbm)."""
    points = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        try:
            low = float(parts[2]); step = float(parts[4])
            vals = [float(v) for v in parts[6:] if v not in ("", "-nan", "nan")]
        except ValueError:
            continue
        for i, dbm in enumerate(vals):
            points.append((low + step * i, dbm))
    return points


def _detect_signals(points, peak_db=8.0, tol_hz=200e3):
    if len(points) < 8:
        return [], None
    points.sort(key=lambda p: p[0])
    dbms = [d for _, d in points]
    floor = median(dbms)
    thresh = floor + peak_db
    signals = []
    cur = None
    for f, d in points:
        if d >= thresh:
            if cur and f - cur["last_f"] <= tol_hz * 4:
                cur["last_f"] = f
                if d > cur["peak_dbm"]:
                    cur["peak_dbm"] = d; cur["center_hz"] = f
            else:
                if cur:
                    signals.append(cur)
                cur = {"start_f": f, "last_f": f, "center_hz": f, "peak_dbm": d}
        # else: gap
    if cur:
        signals.append(cur)
    out = []
    for s in signals:
        out.append({"freq_hz": s["center_hz"], "freq_mhz": round(s["center_hz"] / 1e6, 4),
                    "peak_dbm": round(s["peak_dbm"], 1),
                    "bandwidth_khz": round((s["last_f"] - s["start_f"]) / 1e3, 1),
                    "snr_db": round(s["peak_dbm"] - floor, 1),
                    "gsm": _gsm_hint(s["center_hz"]),
                    "match": match_frequency(s["center_hz"])})
    out.sort(key=lambda x: -x["peak_dbm"])
    return out, round(floor, 1)


class RfSweeper:
    def __init__(self):
        self._task = None
        self._running = False
        self._state = self._idle()
        self._seen = {}     # freq_mhz -> best signal seen

    def _idle(self):
        return {"band": None, "range_mhz": None, "started_at": None,
                "sweeps": 0, "noise_floor_dbm": None, "signals": [],
                "error": None, "log": []}

    def status(self):
        seen = sorted(self._seen.values(), key=lambda s: -s["peak_dbm"])
        allbands = {**BANDS, **{k: (a, b, c) for k, (a, b, c) in sdr_backends.WIDE_BANDS.items()}}
        return {**self._state, "running": self._running,
                "installed": bool(_rtl_power_bin()),
                "device": self._state.get("device", "rtl-sdr"),
                "backends": sdr_backends.detect_backends(),
                "bands": {k: {"lo": v[0], "hi": v[1], "label": v[2]} for k, v in allbands.items()},
                "seen": seen[:200]}

    def _log(self, msg):
        self._state["log"] = (self._state["log"] + [f"{time.strftime('%H:%M:%S')} {msg}"])[-60:]

    async def start(self, band="ism433", lo_mhz=None, hi_mhz=None, bin_khz=10.0,
                    gain=None, peak_db=8.0, device="rtl-sdr"):
        if self._running:
            raise ValueError("Balayage RF déjà en cours")
        if device not in sdr_backends.BACKENDS:
            raise ValueError(f"SDR inconnu : {device}")
        b = sdr_backends.BACKENDS[device]
        if not sdr_backends.tool_available(device):
            raise ValueError(f"{b['tool']} introuvable — {b['label']} requis (local)")
        allbands = {**BANDS, **sdr_backends.WIDE_BANDS}
        if band in allbands:
            lo_mhz, hi_mhz = allbands[band][0], allbands[band][1]
        lo_mhz = float(lo_mhz); hi_mhz = float(hi_mhz)
        if not (b["lo"] <= lo_mhz < hi_mhz <= b["hi"]):
            raise ValueError(f"Plage hors limite {b['label']} ({b['lo']}–{b['hi']} MHz)")
        busy = sorted(DEVICE_HOLDERS)
        if busy:
            raise ValueError(f"SDR occupé par : {', '.join(busy)}")
        DEVICE_HOLDERS.add("rf")
        self._state = self._idle()
        self._seen.clear()
        self._state.update({"band": band, "range_mhz": [lo_mhz, hi_mhz],
                            "device": device, "started_at": time.time()})
        self._running = True
        self._task = asyncio.create_task(self._run(lo_mhz, hi_mhz, bin_khz, gain, peak_db, device))
        self._log(f"Balayage {lo_mhz}-{hi_mhz} MHz ({b['label']}) démarré")
        return self.status()

    async def _run(self, lo, hi, bin_khz, gain, peak_db, device="rtl-sdr"):
        try:
            while self._running:
                text = await self._one_sweep(lo, hi, bin_khz, gain, device)
                if text is None:
                    break
                pts = _parse_rtl_power(text)
                sigs, floor = _detect_signals(pts, peak_db=peak_db)
                self._state["signals"] = sigs
                self._state["noise_floor_dbm"] = floor
                self._state["sweeps"] += 1
                for s in sigs:
                    k = round(s["freq_mhz"], 3)
                    if k not in self._seen or s["peak_dbm"] > self._seen[k]["peak_dbm"]:
                        self._seen[k] = s
                self._log(f"Sweep #{self._state['sweeps']} : {len(sigs)} signal(aux), plancher {floor} dBm")
                await asyncio.sleep(0.3)
        except Exception as ex:
            self._state["error"] = str(ex)
            self._log(f"Erreur : {ex}")
        finally:
            self._running = False
            DEVICE_HOLDERS.discard("rf")

    async def _one_sweep(self, lo_mhz, hi_mhz, bin_khz, gain, device="rtl-sdr"):
        out = "/tmp/rf_sweep.csv"
        cmd = sdr_backends.build_sweep_cmd(device, lo_mhz, hi_mhz, bin_khz, gain, out)
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            _, err = await asyncio.wait_for(proc.communicate(), timeout=90)
        except Exception as ex:
            self._state["error"] = str(ex)
            return None
        try:
            return Path(out).read_text()
        except Exception:
            self._state["error"] = (err or b"").decode(errors="ignore")[-200:]
            return None

    async def stop(self):
        self._running = False
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except Exception:
                self._task.cancel()
        self._task = None
        DEVICE_HOLDERS.discard("rf")
        return self.status()


def _rtl433_bin():
    return shutil.which("rtl_433")


async def rtl433_scan(freq_mhz, duration_s=8):
    """Decode real Sub-GHz devices at a frequency with rtl_433 (one-shot)."""
    if not _rtl433_bin():
        raise ValueError("rtl_433 introuvable — installez-le en local (apt install rtl-433)")
    freq_mhz = float(freq_mhz)
    if not (24.0 <= freq_mhz <= 1766.0):
        raise ValueError("Fréquence hors limite RTL-SDR (24–1766 MHz)")
    duration_s = max(3, min(int(duration_s), 30))
    busy = sorted(DEVICE_HOLDERS)
    if busy:
        raise ValueError(f"Clé RTL-SDR occupée par : {', '.join(busy)}")
    DEVICE_HOLDERS.add("rtl433")
    try:
        cmd = ["rtl_433", "-f", str(int(freq_mhz * 1e6)), "-F", "json", "-T", str(duration_s)]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=duration_s + 20)
        events = []
        for line in out.decode(errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    events.append(json.loads(line))
                except Exception:
                    pass
        return {"freq_mhz": freq_mhz, "duration_s": duration_s,
                "count": len(events), "events": events[:200]}
    finally:
        DEVICE_HOLDERS.discard("rtl433")


sweeper = RfSweeper()
