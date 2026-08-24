"""Real grgsm_livemon capture control (local Ubuntu + RTL-SDR only).

Launches gr-gsm's `grgsm_livemon_headless` which tunes the RTL-SDR to one
GSM ARFCN/frequency and streams the demodulated GSMTAP signalling to UDP
127.0.0.1:4729, where Wireshark (filter `gsmtap`) can dissect it live.

SCOPE: broadcast/signalling only (same as gr-gsm). No user-plane decoding.
In this cloud environment there is no RTL-SDR nor gr-gsm, so start is blocked;
the simulator's GSMTAP UDP streamer (server.LiveStreamer) remains available.
"""
import asyncio
import shutil

from gsm_decoder import arfcn_freq_dl

GSMTAP_PORT = 4729


def livemon_binary():
    return shutil.which("grgsm_livemon_headless") or shutil.which("grgsm_livemon")


class LivemonManager:
    def __init__(self):
        self._procs = {}
        self._state = {}

    def status(self, sid):
        p = self._procs.get(sid)
        running = p is not None and p.returncode is None
        base = self._state.get(sid) or {"arfcn": None, "freq_mhz": None, "gain": None,
                                        "target": f"127.0.0.1:{GSMTAP_PORT}", "pid": None}
        return {"running": running, "binary": livemon_binary(), **base}

    async def start(self, sid, arfcn=None, freq_mhz=None, gain=None):
        await self.stop(sid)
        binary = livemon_binary()
        if not binary:
            raise RuntimeError("grgsm_livemon introuvable (gr-gsm non installé)")
        if arfcn and not freq_mhz:
            freq_mhz = arfcn_freq_dl(int(arfcn))
        if not freq_mhz:
            raise RuntimeError("ARFCN ou fréquence requis")
        cmd = [binary, "-f", f"{freq_mhz}M"]
        if gain and str(gain).lower() != "auto":
            cmd += ["-g", str(gain)]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        self._procs[sid] = proc
        self._state[sid] = {"arfcn": arfcn, "freq_mhz": freq_mhz, "gain": gain,
                            "target": f"127.0.0.1:{GSMTAP_PORT}", "pid": proc.pid}
        return self.status(sid)

    async def stop(self, sid):
        p = self._procs.pop(sid, None)
        if p and p.returncode is None:
            try:
                p.terminate()
                await asyncio.wait_for(p.wait(), timeout=2)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        self._state.pop(sid, None)


livemon = LivemonManager()
