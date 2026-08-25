"""Record a real IQ capture (.cfile) from the RTL-SDR, kept for offline decoding.

`grgsm_decode` reads a capture file. This module lets the user record one on the
fly from the RTL-SDR (`rtl_sdr -f <freq> -s <rate> -n <samples>`), converts the
uint8 I/Q stream to a GNU Radio cfile (complex64) and **keeps it** in
`captures/` so it shows up in the decoder file list and can be decoded with any
mode / timeslot / Kc afterwards.

Everything is a real recording of real samples — nothing simulated.
"""
import asyncio
import os
import re
import shutil
import time
from collections import deque
from pathlib import Path

from grgsm_decode import CAPTURE_DIR, safe_name
from gsm_decoder import arfcn_band, arfcn_freq_dl, arfcn_from_freq_dl
from scan_engine import DEVICE_HOLDERS
from sdcch import convert_iq_u8_to_cfile

TMP_DIR = Path("/tmp/sdr_iq_capture")
_STRIP_EXT = re.compile(
    r"\.(cfile|cf32|c64|complex|bin|iq|raw|u8|dat|bursts|burst)$", re.IGNORECASE)


class IqCaptureManager:
    def __init__(self):
        self._task = None
        self._proc = None
        self._stop = False
        self._log = deque(maxlen=120)
        self._state = self._idle()

    def _idle(self) -> dict:
        return {"phase": "idle", "arfcn": None, "freq_mhz": None, "band": None,
                "seconds": None, "samp_rate": None, "gain": None,
                "filename": None, "size": 0, "progress": None, "error": None,
                "started_at": None}

    def status(self) -> dict:
        running = self._task is not None and not self._task.done()
        return {**self._state, "running": running,
                "rtl_sdr": shutil.which("rtl_sdr") is not None,
                "log": list(self._log)[-40:]}

    def _say(self, msg: str):
        self._log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    # ---------- control ----------
    async def start(self, arfcn=None, freq_mhz=None, seconds=20, samp_rate=1000000,
                    gain=None, name=None):
        if self._task is not None and not self._task.done():
            raise ValueError("Un enregistrement est déjà en cours")
        if not shutil.which("rtl_sdr"):
            raise ValueError("rtl_sdr introuvable (paquet rtl-sdr) — disponible en "
                             "local Ubuntu / Docker")
        if DEVICE_HOLDERS:
            raise ValueError(f"Clé RTL-SDR occupée par : {', '.join(sorted(DEVICE_HOLDERS))} "
                             "— arrêtez le scan / grgsm_livemon / balayage / SDCCH d'abord")

        arfcn, freq = self._resolve_freq(arfcn, freq_mhz)
        seconds = max(5, min(120, int(seconds)))
        samp_rate = max(250000, min(3200000, int(samp_rate)))
        filename = self._build_name(name, arfcn)

        self._stop = False
        self._log.clear()
        self._state = {**self._idle(),
                       "phase": "starting", "arfcn": arfcn, "freq_mhz": freq,
                       "band": arfcn_band(arfcn) if arfcn is not None else None,
                       "seconds": seconds, "samp_rate": samp_rate,
                       "gain": gain, "filename": filename, "started_at": time.time()}
        est_mb = samp_rate * seconds * 8 / 1e6
        self._say(f"{filename} · {freq:.4f} MHz"
                  + (f" (ARFCN {arfcn})" if arfcn is not None else "")
                  + f" · {seconds} s · {samp_rate} éch/s · ≈ {est_mb:.0f} Mo")
        self._task = asyncio.create_task(
            self._run(arfcn, freq, seconds, samp_rate, gain, filename))
        return self.status()

    async def stop(self):
        self._stop = True
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.kill()
            except ProcessLookupError:
                pass
        task = self._task
        if task and not task.done():
            self._say("arrêt demandé…")
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=10)
            except Exception:
                pass
        if self._state["phase"] not in ("done", "error"):
            self._state["phase"] = "cancelled"
        return self.status()

    # ---------- helpers ----------
    @staticmethod
    def _resolve_freq(arfcn, freq_mhz):
        if arfcn is not None and str(arfcn).strip() != "":
            arfcn = int(arfcn)
            if not 0 <= arfcn <= 1023:
                raise ValueError("ARFCN hors bornes (0-1023)")
            return arfcn, arfcn_freq_dl(arfcn)
        if freq_mhz is not None and str(freq_mhz).strip() != "":
            freq = float(str(freq_mhz).replace(",", "."))
            if not 10.0 <= freq <= 6000.0:
                raise ValueError("Fréquence hors bornes (10-6000 MHz)")
            hit = arfcn_from_freq_dl(freq)
            return (hit["arfcn"] if hit else None), freq
        raise ValueError("Indiquez un ARFCN ou une fréquence (MHz)")

    @staticmethod
    def _build_name(name, arfcn):
        if name and str(name).strip():
            base = _STRIP_EXT.sub("", str(name).strip())
            base = safe_name(base)
        else:
            tag = f"arfcn{arfcn}" if arfcn is not None else "iq"
            base = f"capture_{tag}_{time.strftime('%Y%m%d_%H%M%S')}"
        return base + ".cfile"

    # ---------- worker ----------
    async def _run(self, arfcn, freq, seconds, samp_rate, gain, filename):
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        raw = TMP_DIR / "rec.bin"
        dst = CAPTURE_DIR / filename
        freq_hz = int(round(freq * 1e6))
        target_bytes = samp_rate * seconds * 2  # uint8 I + Q
        DEVICE_HOLDERS.add("iq-capture")
        try:
            # 1) record real IQ
            self._state["phase"] = "capturing"
            cmd = ["rtl_sdr", "-f", str(freq_hz), "-s", str(samp_rate),
                   "-n", str(samp_rate * seconds)]
            if gain and str(gain).lower() != "auto":
                cmd += ["-g", str(gain)]
            cmd.append(str(raw))
            self._say("$ " + " ".join(cmd))
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            watcher = asyncio.create_task(self._watch(raw, target_bytes))
            try:
                _, err = await asyncio.wait_for(
                    self._proc.communicate(), timeout=seconds + 45)
            finally:
                watcher.cancel()
            for line in (err or b"").decode(errors="ignore").splitlines()[-6:]:
                if line.strip():
                    self._say(f"rtl_sdr: {line.strip()}")
            size = raw.stat().st_size if raw.exists() else 0
            if size < samp_rate:  # < 0.5 s of I/Q
                raise RuntimeError(f"Enregistrement IQ vide ou trop court ({size} octets) "
                                   "— clé occupée ou absente ?")
            self._say(f"IQ enregistré : {size / 1e6:.1f} Mo")

            # 2) uint8 IQ → cfile complex64, kept in captures/
            self._state["phase"] = "converting"
            n = await asyncio.to_thread(convert_iq_u8_to_cfile, str(raw), str(dst))
            self._state["size"] = dst.stat().st_size if dst.exists() else 0
            self._say(f"cfile écrit : {dst.name} · {n / 1e6:.1f} M échantillons "
                      f"({self._state['size'] / 1e6:.1f} Mo)")
            self._state["phase"] = "done"
        except asyncio.CancelledError:
            self._state["phase"] = "cancelled"
            self._cleanup(dst)
            raise
        except Exception as e:
            self._state["phase"] = "error"
            self._state["error"] = str(e)
            self._say(f"erreur : {e}")
            self._cleanup(dst)
        finally:
            self._proc = None
            DEVICE_HOLDERS.discard("iq-capture")
            try:
                if raw.exists():
                    raw.unlink()
            except OSError:
                pass

    @staticmethod
    def _cleanup(dst: Path):
        try:
            if dst.exists():
                dst.unlink()
        except OSError:
            pass

    async def _watch(self, path: Path, target_bytes: float):
        while True:
            await asyncio.sleep(1)
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            self._state["progress"] = round(min(1.0, size / max(1.0, target_bytes)), 3)
            self._state["size"] = size


iq_capture = IqCaptureManager()
