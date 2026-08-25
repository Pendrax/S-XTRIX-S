"""Real grgsm_livemon capture control (local Ubuntu + RTL-SDR only).

Launches gr-gsm's `grgsm_livemon_headless` which tunes the RTL-SDR to one
GSM ARFCN/frequency and streams the demodulated GSMTAP signalling to UDP
127.0.0.1:4729, where Wireshark (filter `gsmtap`) can dissect it live.

SCOPE: broadcast/signalling only (same as gr-gsm). No user-plane decoding.
Requires a real RTL-SDR + gr-gsm locally; start is blocked otherwise. The
frames streamed to UDP 127.0.0.1:4729 are captured live by `capture.py`.
"""
import asyncio
import shutil
from collections import deque

from gsm_decoder import arfcn_freq_dl
from grgsm_apps import prepare
from scan_engine import DEVICE_HOLDERS

GSMTAP_PORT = 4729


def livemon_binary():
    return shutil.which("grgsm_livemon_headless") or shutil.which("grgsm_livemon")


class LivemonManager:
    def __init__(self):
        self._procs = {}
        self._state = {}
        self._logs = {}
        self._readers = {}

    def status(self, sid):
        p = self._procs.get(sid)
        running = p is not None and p.returncode is None
        base = self._state.get(sid) or {"arfcn": None, "freq_mhz": None, "gain": None,
                                        "target": f"127.0.0.1:{GSMTAP_PORT}", "pid": None,
                                        "cmd": None}
        dq = self._logs.get(sid)
        return {"running": running, "binary": livemon_binary(),
                "exit_code": (p.returncode if p is not None else None),
                "stderr_tail": (list(dq)[-14:] if dq else []), **base}

    async def _drain(self, proc, dq):
        while True:
            line = await proc.stderr.readline()
            if not line:
                return
            txt = line.decode(errors="ignore").rstrip()
            if txt:
                dq.append(txt)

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
        # grgsm_livemon also binds UDP 4729 (its own GSMTAP sink server) which
        # clashes with our live listener → run a copy with that port moved.
        argv, patch = prepare(binary)
        cmd = argv + cmd[1:]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        dq = deque(maxlen=80)
        self._procs[sid] = proc
        self._logs[sid] = dq
        self._readers[sid] = asyncio.create_task(self._drain(proc, dq))
        DEVICE_HOLDERS.add("livemon")
        self._state[sid] = {"arfcn": arfcn, "freq_mhz": freq_mhz, "gain": gain,
                            "target": f"127.0.0.1:{GSMTAP_PORT}", "pid": proc.pid,
                            "cmd": " ".join(cmd), "patched": patch.get("patched", False)}
        # Surface an immediate crash (device busy, missing bindings…) instead of
        # reporting a "started" process that already died.
        await asyncio.sleep(2.5)
        if proc.returncode is not None:
            await asyncio.sleep(0.2)
            DEVICE_HOLDERS.discard("livemon")
            detail = "\n".join(dq) or f"code de sortie {proc.returncode}"
            raise RuntimeError(f"grgsm_livemon s'est arrêté immédiatement — {detail[-900:]}")
        return self.status(sid)

    async def stop(self, sid):
        task = self._readers.pop(sid, None)
        if task:
            task.cancel()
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
        if not any(x is not None and x.returncode is None for x in self._procs.values()):
            DEVICE_HOLDERS.discard("livemon")
        self._state.pop(sid, None)


livemon = LivemonManager()
