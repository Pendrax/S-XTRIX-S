"""Real SDCCH capture → the only way to actually observe the A5 ciphering.

The A5 algorithm is never broadcast on the BCCH: it is announced in the
`Cipher Mode Command` RR message sent on a dedicated channel (SDCCH). gr-gsm's
`grgsm_livemon` only demaps BCCH/CCCH, and `grgsm_decode` (which can demap
SDCCH8 / BCCH+SDCCH4) only reads a capture file. So the real workflow is:

  1. record raw IQ from the RTL-SDR with `rtl_sdr` (N seconds on the ARFCN)
  2. convert the uint8 IQ stream to a GNU Radio cfile (complex64)
  3. run `grgsm_decode -m SDCCH8 -t <timeslot> -c <cfile>` which streams the
     decoded frames as GSMTAP to UDP 4729 → captured/decoded by capture.py

Everything here is real signal processing on real samples; nothing simulated.
"""
import asyncio
import os
import shutil
import time
from collections import deque

import numpy as np

from grgsm_apps import prepare
from gsm_decoder import arfcn_freq_dl
from scan_engine import DEVICE_HOLDERS

TMP_DIR = "/tmp/sdr_sdcch"
MODES = ("SDCCH8", "BCCH_SDCCH4")


def convert_iq_u8_to_cfile(src: str, dst: str, chunk: int = 1 << 22) -> int:
    """uint8 I/Q (rtl_sdr) → complex64 cfile (GNU Radio)."""
    total = 0
    with open(src, "rb") as f, open(dst, "wb") as g:
        while True:
            raw = f.read(chunk)
            if not raw:
                break
            if len(raw) % 2:
                raw = raw[:-1]
            a = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
            a = (a - 127.5) / 127.5
            c = (a[0::2] + 1j * a[1::2]).astype(np.complex64)
            g.write(c.tobytes())
            total += c.size
    return total


class SdcchManager:
    def __init__(self):
        self._task = None
        self._log = deque(maxlen=80)
        self._state = {"phase": "idle"}

    # ---------- status ----------
    def status(self) -> dict:
        running = self._task is not None and not self._task.done()
        return {**self._state, "running": running, "log": list(self._log)[-16:],
                "rtl_sdr": shutil.which("rtl_sdr") is not None,
                "grgsm_decode": shutil.which("grgsm_decode") is not None}

    def _say(self, msg: str):
        self._log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    # ---------- control ----------
    async def start(self, session_id, arfcn, seconds=20, mode="auto", timeslots=None,
                    gain=None, samp_rate=1000000):
        if self._task is not None and not self._task.done():
            raise RuntimeError("Une capture SDCCH est déjà en cours")
        if not shutil.which("rtl_sdr"):
            raise RuntimeError("rtl_sdr introuvable (paquet rtl-sdr)")
        decode = shutil.which("grgsm_decode")
        if not decode:
            raise RuntimeError("grgsm_decode introuvable (gr-gsm non installé)")
        if DEVICE_HOLDERS:
            raise RuntimeError(f"Clé RTL-SDR occupée par : {', '.join(sorted(DEVICE_HOLDERS))} "
                               "— arrêtez le scan / grgsm_livemon d'abord")
        arfcn = int(arfcn)
        seconds = max(5, min(120, int(seconds)))
        if mode == "auto":
            from capture import capture as gsmtap_capture
            si = next((r for r in gsmtap_capture.si_snapshot() if r["arfcn"] == arfcn), None)
            combined = bool(si and si.get("ccch_conf") and "combin" in si["ccch_conf"])
            mode = "BCCH_SDCCH4" if combined else "SDCCH8"
            timeslots = timeslots or ([0] if combined else [1])
        if mode not in MODES:
            raise RuntimeError(f"Mode invalide : {mode}")
        timeslots = [int(t) for t in (timeslots or [1])][:4]
        self._log.clear()
        self._state = {"phase": "starting", "session_id": session_id, "arfcn": arfcn,
                       "freq_mhz": arfcn_freq_dl(arfcn), "seconds": seconds, "mode": mode,
                       "timeslots": timeslots, "samp_rate": samp_rate,
                       "cipher_frames": 0, "ciphering": None, "error": None,
                       "started_at": time.time()}
        self._task = asyncio.create_task(
            self._run(session_id, arfcn, seconds, mode, timeslots, gain, samp_rate, decode))
        return self.status()

    async def stop(self):
        if self._task and not self._task.done():
            self._task.cancel()
            self._say("annulé par l'utilisateur")
        self._state["phase"] = "idle"
        return self.status()

    # ---------- worker ----------
    async def _run(self, sid, arfcn, seconds, mode, timeslots, gain, samp_rate, decode_bin):
        from capture import capture as gsmtap_capture
        os.makedirs(TMP_DIR, exist_ok=True)
        raw = os.path.join(TMP_DIR, f"iq_{arfcn}.bin")
        cfile = os.path.join(TMP_DIR, f"iq_{arfcn}.cfile")
        freq_hz = int(arfcn_freq_dl(arfcn) * 1e6)
        before = gsmtap_capture.cipher_frames()
        DEVICE_HOLDERS.add("sdcch")
        try:
            # 1) record real IQ
            self._state["phase"] = "capturing"
            cmd = ["rtl_sdr", "-f", str(freq_hz), "-s", str(int(samp_rate)),
                   "-n", str(int(samp_rate * seconds))]
            if gain and str(gain).lower() != "auto":
                cmd += ["-g", str(gain)]
            cmd.append(raw)
            self._say("enregistrement IQ : " + " ".join(cmd))
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            watcher = asyncio.create_task(self._watch_file(raw, samp_rate * seconds * 2))
            try:
                _, err = await asyncio.wait_for(proc.communicate(), timeout=seconds + 45)
            finally:
                watcher.cancel()
            for line in (err or b"").decode(errors="ignore").splitlines()[-6:]:
                if line.strip():
                    self._say(f"rtl_sdr: {line.strip()}")
            size = os.path.getsize(raw) if os.path.exists(raw) else 0
            if size < samp_rate:  # less than 0.5 s of I/Q
                raise RuntimeError(f"Enregistrement IQ vide ou trop court ({size} octets) — "
                                   "clé occupée ou absente ?")
            self._say(f"IQ enregistré : {size / 1e6:.1f} Mo")

            # 2) uint8 IQ → cfile complex64
            self._state["phase"] = "converting"
            n = await asyncio.to_thread(convert_iq_u8_to_cfile, raw, cfile)
            self._say(f"conversion cfile : {n / 1e6:.1f} M échantillons")
            os.remove(raw)

            # 3) decode each timeslot, GSMTAP → UDP 4729 → capture.py
            argv, info = prepare(decode_bin)
            if info.get("patched"):
                self._say(f"grgsm_decode corrigé (UDP_SERVER → {info['udp_server_port']})")
            for ts in timeslots:
                self._state["phase"] = f"decoding TS{ts}"
                cmd = argv + ["-c", cfile, "-a", str(arfcn), "-s", str(int(samp_rate)),
                              "-m", mode, "-t", str(ts)]
                self._say("décodage : " + " ".join(cmd[-10:]))
                p = await asyncio.create_subprocess_exec(
                    *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                try:
                    out, _ = await asyncio.wait_for(p.communicate(), timeout=seconds * 6 + 120)
                except asyncio.TimeoutError:
                    p.kill()
                    out = b""
                    self._say(f"TS{ts} : délai dépassé")
                for line in (out or b"").decode(errors="ignore").splitlines()[-6:]:
                    if line.strip():
                        self._say(f"TS{ts}: {line.strip()}")
                self._state["cipher_frames"] = gsmtap_capture.cipher_frames() - before

            si = next((r for r in gsmtap_capture.si_snapshot() if r["arfcn"] == arfcn), None)
            self._state["ciphering"] = (si or {}).get("ciphering")
            self._state["phase"] = "done"
            self._say(f"terminé — {self._state['cipher_frames']} trame(s) Cipher Mode, "
                      f"chiffrement : {self._state['ciphering'] or 'non observé'}")
        except asyncio.CancelledError:
            self._state["phase"] = "cancelled"
            raise
        except Exception as e:
            self._state["phase"] = "error"
            self._state["error"] = str(e)
            self._say(f"erreur : {e}")
        finally:
            DEVICE_HOLDERS.discard("sdcch")
            for f in (raw, cfile):
                try:
                    if os.path.exists(f):
                        os.remove(f)
                except OSError:
                    pass

    async def _watch_file(self, path: str, target_bytes: float):
        while True:
            await asyncio.sleep(1)
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            self._state["progress"] = round(min(1.0, size / max(1.0, target_bytes)), 3)
            self._state["bytes"] = size


sdcch = SdcchManager()
