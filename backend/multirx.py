"""Multi-receiver — monitor several GSM ARFCNs at once (local RTL-SDR only).

Inspired by GR-MultipleReceivers. Two real modes:

* ``dongles``  : one ``grgsm_livemon_headless`` per RTL-SDR key, each tuned to a
  different ARFCN (``--args rtl=<index|serial>``). Robust, one channel per key.
* ``wideband`` : ONE key captures a wide slice of spectrum; a generated GNU Radio
  flowgraph frequency-shifts + resamples each requested ARFCN into its own
  ``grgsm.receiver`` (a channeliser). CPU-heavy, experimental.

Both feed their demodulated GSMTAP to UDP 127.0.0.1:4729, where ``capture.py``
ingests the frames live (so every channel populates cells / paging / ciphering
exactly like the single-channel path). Requires real RTL-SDR + gr-gsm locally;
blocked otherwise. Nothing is simulated.
"""
import asyncio
import os
import shutil
import time
from collections import deque
from pathlib import Path

from gsm_decoder import arfcn_freq_dl
from grgsm_apps import prepare, DUMMY_PORT
from livemon import livemon_binary
from scan_engine import DEVICE_HOLDERS

FLOWGRAPH_DIR = Path("/tmp/sdr_multirx")
GSM_OSR = 4
GSM_SPS = GSM_OSR * 270833  # grgsm receiver input rate


def _gr_python():
    return shutil.which("python3", path="/usr/local/bin:/usr/bin:/bin") or "/usr/bin/python3"


def _have_gnuradio() -> bool:
    import subprocess
    try:
        r = subprocess.run([_gr_python(), "-c", "import gnuradio, grgsm"],
                           capture_output=True, timeout=8)
        return r.returncode == 0
    except Exception:
        return False


class MultiRxManager:
    def __init__(self):
        self._procs = []      # [{proc, arfcn, device, log}]
        self._readers = []
        self._mode = None
        self._state = self._idle()

    def _idle(self):
        return {"mode": None, "channels": [], "error": None, "started_at": None}

    def status(self):
        running = any(p["proc"].returncode is None for p in self._procs)
        chans = []
        for p in self._procs:
            chans.append({"arfcn": p["arfcn"], "freq_mhz": p["freq_mhz"],
                          "device": p["device"], "pid": p["proc"].pid,
                          "alive": p["proc"].returncode is None,
                          "log": list(p["log"])[-6:]})
        return {**self._state, "running": running, "channels": chans,
                "livemon": livemon_binary() is not None,
                "gnuradio": None}  # gnuradio probe done lazily on start (slow)

    async def _drain(self, proc, dq):
        while True:
            line = await proc.stderr.readline()
            if not line:
                return
            t = line.decode(errors="ignore").rstrip()
            if t:
                dq.append(t)

    async def start(self, body: dict):
        if any(p["proc"].returncode is None for p in self._procs):
            raise ValueError("Multi-récepteur déjà en cours")
        if DEVICE_HOLDERS:
            raise ValueError(f"Clé(s) RTL-SDR occupée(s) par : {', '.join(sorted(DEVICE_HOLDERS))} "
                             "— arrêtez scan / livemon / balayage / SDCCH / capture d'abord")
        mode = body.get("mode", "dongles")
        gain = body.get("gain")
        if mode == "dongles":
            await self._start_dongles(body.get("channels") or [], gain)
        elif mode == "wideband":
            await self._start_wideband(body, gain)
        else:
            raise ValueError("Mode inconnu (dongles | wideband)")
        self._mode = mode
        self._state = {"mode": mode, "channels": [c["arfcn"] for c in self._procs],
                       "error": None, "started_at": time.time()}
        DEVICE_HOLDERS.add("multirx")
        await asyncio.sleep(3)
        dead = [p for p in self._procs if p["proc"].returncode is not None]
        if dead and len(dead) == len(self._procs):
            logs = "\n".join(l for p in dead for l in list(p["log"])[-8:])
            await self.stop()
            raise ValueError(f"Tous les récepteurs se sont arrêtés — {logs[-800:] or 'aucune sortie'}")
        return self.status()

    async def _launch(self, cmd, arfcn, freq_mhz, device):
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        dq = deque(maxlen=60)
        self._procs.append({"proc": proc, "arfcn": arfcn, "freq_mhz": freq_mhz,
                            "device": device, "log": dq, "cmd": " ".join(cmd)})
        self._readers.append(asyncio.create_task(self._drain(proc, dq)))

    async def _start_dongles(self, channels, gain):
        binary = livemon_binary()
        if not binary:
            raise ValueError("grgsm_livemon introuvable (gr-gsm non installé)")
        if not channels:
            raise ValueError("Aucun canal fourni (liste {device, arfcn})")
        argv, _ = prepare(binary)
        for ch in channels:
            arfcn = int(ch["arfcn"])
            device = str(ch.get("device", "0"))
            freq = arfcn_freq_dl(arfcn)
            if not freq:
                raise ValueError(f"ARFCN {arfcn} hors plage GSM")
            dev_args = device if "=" in device else f"rtl={device}"
            cmd = argv + ["--args", dev_args, "-f", f"{freq}M", "--serverport", str(DUMMY_PORT)]
            g = ch.get("gain", gain)
            if g and str(g).lower() != "auto":
                cmd += ["-g", str(g)]
            await self._launch(cmd, arfcn, freq, device)

    async def _start_wideband(self, body, gain):
        if not _have_gnuradio():
            raise ValueError("GNU Radio / grgsm (Python) introuvable — mode large bande "
                             "indisponible (local Docker requis)")
        arfcns = [int(a) for a in (body.get("arfcns") or [])]
        if len(arfcns) < 1:
            raise ValueError("Fournissez au moins un ARFCN")
        device = str(body.get("device", "0"))
        samp_rate = int(body.get("samp_rate", 2000000))
        freqs = {a: arfcn_freq_dl(a) for a in arfcns}
        if any(v is None for v in freqs.values()):
            raise ValueError("Un ARFCN est hors plage GSM")
        fc = sum(freqs.values()) / len(freqs)  # centre on the channel cluster
        span = (max(freqs.values()) - min(freqs.values())) + 0.4
        if span > samp_rate / 1e6:
            raise ValueError(f"Écart des ARFCN ({span:.1f} MHz) > bande passante "
                             f"({samp_rate / 1e6:.1f} MHz) — augmentez samp_rate ou réduisez la liste")
        script = self._render_wideband(fc, samp_rate, freqs, device, gain)
        FLOWGRAPH_DIR.mkdir(parents=True, exist_ok=True)
        path = FLOWGRAPH_DIR / "wideband.py"
        path.write_text(script)
        cmd = [_gr_python(), str(path)]
        await self._launch(cmd, arfcns, round(fc, 4), device)

    @staticmethod
    def _render_wideband(fc, samp_rate, freqs, device, gain):
        dev_args = device if "=" in device else f"rtl={device}"
        chan_lines = []
        for i, (arfcn, f) in enumerate(sorted(freqs.items())):
            offset = int(round((f - fc) * 1e6))
            chan_lines.append(f"""
        xlate_{i} = filter.freq_xlating_fir_filter_ccc(decim, taps, {offset}, samp_rate)
        rs_{i} = filter.rational_resampler_ccc(interpolation=int(gsm_sps), decimation=int(samp_rate/decim))
        rx_{i} = grgsm.receiver(4, ([0]), ([]))
        inp_{i} = grgsm.gsm_input(ppm=0, osr=4, fc={f}e6, samp_rate_in=gsm_sps)
        cf_{i} = grgsm.cfile_source if False else None
        self.connect(src, xlate_{i}, rs_{i}, inp_{i}, rx_{i})
        self.msg_connect(rx_{i}, 'C0', sink, 'in')
        self.msg_connect(rx_{i}, 'CX', sink, 'in')""")
        gain_line = (f"src.set_gain({gain})" if gain and str(gain).lower() != "auto"
                     else "src.set_gain_mode(True, 0)")
        return f'''#!/usr/bin/env python3
"""Auto-generated wideband GSM channeliser (S XTRIX S PASSIF multi-receiver)."""
import signal, sys
from gnuradio import gr, blocks, filter
from gnuradio.filter import firdes
import osmosdr
import grgsm

samp_rate = {samp_rate}
gsm_sps = {GSM_SPS}
decim = max(1, int(samp_rate / (gsm_sps * 1)))
taps = firdes.low_pass(1, samp_rate, 125e3, 25e3)


class Wideband(gr.top_block):
    def __init__(self):
        gr.top_block.__init__(self, "sxtrix_wideband")
        src = osmosdr.source(args="numchan=1 {dev_args}")
        src.set_sample_rate(samp_rate)
        src.set_center_freq({fc}e6, 0)
        {gain_line}
        sink = grgsm.gsmtap_sink('127.0.0.1', 4729, False)
{''.join(chan_lines)}


def main():
    tb = Wideband()
    def _stop(*_):
        tb.stop(); tb.wait(); sys.exit(0)
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    tb.start()
    tb.wait()


if __name__ == "__main__":
    main()
'''

    async def stop(self):
        for t in self._readers:
            t.cancel()
        self._readers.clear()
        for p in self._procs:
            proc = p["proc"]
            if proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._procs.clear()
        DEVICE_HOLDERS.discard("multirx")
        if self._state.get("started_at"):
            self._state["mode"] = None
        return self.status()


multirx = MultiRxManager()
