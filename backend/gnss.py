"""GNSS L1 jamming / interference monitor (GPS L1 ≈ 1575.42 MHz).

Passively measures the in-band RF power and noise floor around GPS L1 with
`rtl_power` (the RTL-SDR reaches ~1766 MHz). It learns a baseline, then flags:
  * JAMMING  — in-band power well above the learned baseline (broadband/CW
    interference that would deny GPS),
  * ANOMALY  — abnormally strong, clean carrier (possible spoofing signature).
This is an interference/threat monitor, not a GNSS receiver. Needs an RTL-SDR
locally → clean 400 in the cloud. /ingest accepts real power samples for tests.
"""
import asyncio
import shutil
import time
from collections import deque
from pathlib import Path
from statistics import median, mean

from scan_engine import DEVICE_HOLDERS

L1_MHZ = 1575.42
L1_LO = 1574.4
L1_HI = 1576.4
BASELINE_N = 8
JAM_DB = 8.0
ANOM_DB = 14.0


def _rtl_power_bin():
    return shutil.which("rtl_power")


class GnssMonitor:
    def __init__(self):
        self._task = None
        self._running = False
        self._series = deque(maxlen=600)
        self._alerts = []
        self._baseline = None
        self._base_samples = []
        self._started_at = None
        self._error = None
        self._status = "idle"

    def available(self):
        return _rtl_power_bin() is not None

    def _classify(self, power):
        if self._baseline is None:
            return "learning"
        rise = power - self._baseline
        if rise >= ANOM_DB:
            return "anomaly"
        if rise >= JAM_DB:
            return "jamming"
        return "nominal"

    def _add_sample(self, power, floor):
        ts = time.time()
        if self._baseline is None:
            self._base_samples.append(power)
            if len(self._base_samples) >= BASELINE_N:
                self._baseline = round(median(self._base_samples), 1)
        status = self._classify(power)
        self._status = status
        snr = round(power - floor, 1) if floor is not None else None
        rec = {"ts": ts, "power_dbm": round(power, 1),
               "floor_dbm": round(floor, 1) if floor is not None else None,
               "snr_db": snr, "baseline_dbm": self._baseline, "status": status}
        self._series.append(rec)
        if status in ("jamming", "anomaly"):
            last = self._alerts[0] if self._alerts else None
            if not last or ts - last["ts"] > 5:
                rise = round(power - self._baseline, 1)
                msg = (f"Brouillage GNSS probable (puissance L1 +{rise} dB au-dessus du repère)"
                       if status == "jamming" else
                       "Anomalie L1 : porteuse anormalement forte (spoofing/overpower possible)")
                self._alerts.insert(0, {"ts": ts, "status": status,
                                        "power_dbm": rec["power_dbm"], "rise_db": rise,
                                        "message": msg})
                self._alerts = self._alerts[:60]
        return rec

    def _measure(self, points):
        if not points:
            return None, None
        inband = [d for f, d in points if L1_LO * 1e6 <= f <= L1_HI * 1e6]
        alld = [d for _, d in points]
        floor = median(alld)
        power = mean(inband) if inband else median(alld)
        return power, floor

    async def start(self, gain=None):
        if self._running:
            raise ValueError("Moniteur GNSS déjà en cours")
        if not _rtl_power_bin():
            raise ValueError("rtl_power introuvable — RTL-SDR + rtl-sdr requis (local)")
        busy = sorted(DEVICE_HOLDERS)
        if busy:
            raise ValueError(f"SDR occupé par : {', '.join(busy)}")
        DEVICE_HOLDERS.add("gnss")
        self._series.clear()
        self._alerts = []
        self._baseline = None
        self._base_samples = []
        self._status = "learning"
        self._started_at = time.time()
        self._error = None
        self._running = True
        self._task = asyncio.create_task(self._run(gain))
        return self.status()

    async def _run(self, gain):
        out = "/tmp/gnss_l1.csv"
        try:
            while self._running:
                cmd = ["rtl_power", "-f", f"{int(L1_LO * 1e6)}:{int(L1_HI * 1e6)}:2000",
                       "-i", "1", "-1", out]
                if gain and str(gain).lower() != "auto":
                    cmd += ["-g", str(gain)]
                try:
                    proc = await asyncio.create_subprocess_exec(
                        *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
                    _, err = await asyncio.wait_for(proc.communicate(), timeout=30)
                except Exception as ex:
                    self._error = str(ex)
                    break
                try:
                    text = Path(out).read_text()
                except Exception:
                    self._error = (err or b"").decode(errors="ignore")[-200:]
                    break
                power, floor = self._measure(_parse_points(text))
                if power is not None:
                    self._add_sample(power, floor)
                await asyncio.sleep(1.0)
        except Exception as ex:
            self._error = str(ex)
        finally:
            self._running = False
            DEVICE_HOLDERS.discard("gnss")

    def ingest(self, body):
        n = 0
        samples = body.get("samples") or ([body] if "power_dbm" in body else [])
        for s in samples:
            p = s.get("power_dbm")
            if p is None:
                continue
            floor = float(s["floor_dbm"]) if s.get("floor_dbm") is not None else None
            self._add_sample(float(p), floor)
            n += 1
        csv = body.get("csv")
        if csv:
            power, floor = self._measure(_parse_points(csv))
            if power is not None:
                self._add_sample(power, floor)
                n += 1
        return {"accepted": n, "status": self._status, "baseline_dbm": self._baseline}

    def data(self, limit=300):
        return {"series": list(self._series)[-limit:], "alerts": self._alerts[:60],
                "baseline_dbm": self._baseline, "status": self._status, "l1_mhz": L1_MHZ}

    def status(self):
        last = self._series[-1] if self._series else None
        return {"running": self._running, "installed": self.available(),
                "status": self._status, "baseline_dbm": self._baseline,
                "started_at": self._started_at, "samples": len(self._series),
                "alerts": len(self._alerts), "l1_mhz": L1_MHZ,
                "last": last, "error": self._error}

    async def stop(self):
        self._running = False
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except Exception:
                self._task.cancel()
        self._task = None
        DEVICE_HOLDERS.discard("gnss")
        return self.status()


def _parse_points(text):
    from rf_detector import _parse_rtl_power
    return _parse_rtl_power(text)


gnss = GnssMonitor()
