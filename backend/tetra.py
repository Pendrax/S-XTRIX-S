"""TETRA downlink monitor (inspired by TetraEar) — local RTL-SDR only.

Orchestrates the open-source **tetra-kit** pipeline:

    phy (GNU Radio, π/4-DQPSK)  --UDP 42000-->  decoder  --UDP 42100(JSON)-->  (tap)  --UDP 42101-->  recorder

We insert a small async UDP **tap** on the decoder's JSON output: it parses each
packet into a live event feed (talkgroups / SSI / SDS / encryption), then relays
it untouched to the recorder so voice traffic is still saved. The recorder writes
speech to WAV (tetra-kit's internal codec — no proprietary ETSI codec required).

Everything runs on real hardware + a locally built tetra-kit (``TETRA_KIT_DIR``);
blocked (HTTP 400) when unavailable. Nothing is simulated.
"""
import asyncio
import json
import os
import shutil
import time
from collections import deque
from pathlib import Path

from scan_engine import DEVICE_HOLDERS

KIT_DIR = Path(os.environ.get("TETRA_KIT_DIR", "/opt/tetra-kit"))
DEFAULT_FREQ_MHZ = float(os.environ.get("TETRA_DEFAULT_FREQ", "936.4"))
RX_PORT = 42000     # phy -> decoder
JSON_PORT = 42100   # decoder -> our tap
REC_PORT = 42101    # our tap -> recorder


def _decoder_bin():
    return shutil.which("decoder") or (str(KIT_DIR / "decoder" / "decoder")
                                       if (KIT_DIR / "decoder" / "decoder").exists() else None)


def _recorder_bin():
    return shutil.which("recorder") or (str(KIT_DIR / "recorder" / "recorder")
                                        if (KIT_DIR / "recorder" / "recorder").exists() else None)


def _phy_cmd(freq_hz, device, gain):
    tmpl = os.environ.get("TETRA_PHY_CMD")
    if tmpl:
        return tmpl.format(freq_hz=freq_hz, freq_mhz=freq_hz / 1e6, device=device,
                           gain=(gain or "40"), port=RX_PORT).split()
    phy = KIT_DIR / "phy" / "pi4dqpsk_rx.py"
    if not phy.exists():
        return None
    cmd = ["python3", str(phy), "--frequency", str(int(freq_hz))]
    if gain and str(gain).lower() != "auto":
        cmd += ["--gain", str(gain)]
    return cmd


class TetraTap(asyncio.DatagramProtocol):
    """Parse decoder JSON, keep a live feed, and relay to the recorder."""

    def __init__(self, mgr):
        self.mgr = mgr
        self._out = None

    def connection_made(self, transport):
        self.transport = transport
        loop = asyncio.get_event_loop()
        self._sock_task = loop.create_task(self._mk_out())

    async def _mk_out(self):
        loop = asyncio.get_event_loop()
        self._out, _ = await loop.create_datagram_endpoint(
            lambda: asyncio.DatagramProtocol(), remote_addr=("127.0.0.1", REC_PORT))

    def datagram_received(self, data, addr):
        if self._out:
            try:
                self._out.sendto(data)
            except Exception:
                pass
        self.mgr._on_json(data)


class TetraManager:
    def __init__(self):
        self._procs = {}     # name -> proc
        self._tap = None
        self._readers = []
        self._events = deque(maxlen=300)
        self._ssi = set()
        self._talkgroups = set()
        self._sds = deque(maxlen=100)
        self._encrypted = 0
        self._frames = 0
        self._state = self._idle()

    def _idle(self):
        return {"freq_mhz": None, "device": None, "started_at": None, "error": None}

    # ---------------- JSON parsing ----------------
    def _on_json(self, data: bytes):
        self._frames += 1
        try:
            obj = json.loads(data.decode("utf-8", errors="ignore"))
        except Exception:
            return
        if not isinstance(obj, dict):
            return
        flat = {str(k).lower(): v for k, v in obj.items()}
        for k, v in flat.items():
            if "ssi" in k and isinstance(v, (int, str)) and str(v).isdigit():
                self._ssi.add(int(v))
            if k in ("gssi", "talkgroup", "tg") and str(v).isdigit():
                self._talkgroups.add(int(v))
        if any("crypt" in k or k == "security" for k in flat):
            if any(bool(flat[k]) for k in flat if "crypt" in k or k == "security"):
                self._encrypted += 1
        sds = flat.get("sds") or flat.get("text") or flat.get("message") or flat.get("infos")
        if sds and isinstance(sds, str) and sds.strip():
            self._sds.append({"ts": time.time(), "text": sds[:300],
                              "ssi": flat.get("ssi") or flat.get("calling_ssi")})
        label = (flat.get("service") or flat.get("pdu") or flat.get("type")
                 or flat.get("name") or "TETRA")
        self._events.append({"ts": time.time(), "label": str(label)[:60],
                             "ssi": flat.get("ssi") or flat.get("calling_ssi"),
                             "gssi": flat.get("gssi") or flat.get("talkgroup"),
                             "raw": obj if len(data) < 400 else {"_truncated": True}})

    # ---------------- lifecycle ----------------
    def status(self):
        running = any(p.returncode is None for p in self._procs.values())
        return {**self._state, "running": running,
                "installed": bool(_decoder_bin() and _recorder_bin()),
                "kit_dir": str(KIT_DIR), "default_freq_mhz": DEFAULT_FREQ_MHZ,
                "frames": self._frames, "ssi_count": len(self._ssi),
                "talkgroups": sorted(self._talkgroups)[:60],
                "encrypted_frames": self._encrypted,
                "sds": list(self._sds)[-40:],
                "events": list(self._events)[-60:],
                "procs": {n: (p.returncode is None) for n, p in self._procs.items()}}

    async def _drain(self, name, proc):
        while True:
            line = await proc.stderr.readline()
            if not line:
                return
            t = line.decode(errors="ignore").rstrip()
            if t and name == "phy":
                self._events.append({"ts": time.time(), "label": f"phy: {t[:80]}", "raw": {}})

    async def start(self, freq_mhz=None, device="0", gain=None, samp_rate=None):
        if any(p.returncode is None for p in self._procs.values()):
            raise ValueError("TETRA déjà en cours")
        dec, rec = _decoder_bin(), _recorder_bin()
        if not dec or not rec:
            raise ValueError(f"tetra-kit introuvable ({KIT_DIR}) — build local requis "
                             "(git clone tetra-kit && ./build.sh)")
        freq_mhz = float(freq_mhz or DEFAULT_FREQ_MHZ)
        phy = _phy_cmd(int(freq_mhz * 1e6), device, gain)
        if not phy:
            raise ValueError("Couche phy tetra-kit introuvable — définissez TETRA_PHY_CMD "
                             "ou placez phy/pi4dqpsk_rx.py dans TETRA_KIT_DIR")
        if DEVICE_HOLDERS:
            raise ValueError(f"Clé RTL-SDR occupée par : {', '.join(sorted(DEVICE_HOLDERS))}")

        self._reset_counters()
        loop = asyncio.get_event_loop()
        self._tap, _ = await loop.create_datagram_endpoint(
            lambda: TetraTap(self), local_addr=("127.0.0.1", JSON_PORT))
        await self._spawn("recorder", [rec, "-r", str(REC_PORT)], cwd=KIT_DIR / "recorder")
        await self._spawn("decoder", [dec, "-r", str(RX_PORT), "-t", str(JSON_PORT)], cwd=KIT_DIR / "decoder")
        await self._spawn("phy", phy, cwd=KIT_DIR / "phy")
        DEVICE_HOLDERS.add("tetra")
        self._state = {"freq_mhz": freq_mhz, "device": device,
                       "started_at": time.time(), "error": None}
        await asyncio.sleep(2.5)
        if self._procs.get("phy") and self._procs["phy"].returncode is not None:
            err = self._state.copy()
            await self.stop()
            raise ValueError("La couche phy s'est arrêtée immédiatement — vérifiez la clé / TETRA_PHY_CMD")
        return self.status()

    def _reset_counters(self):
        self._events.clear(); self._sds.clear(); self._ssi.clear()
        self._talkgroups.clear(); self._encrypted = 0; self._frames = 0

    async def _spawn(self, name, cmd, cwd=None):
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(cwd) if cwd and Path(cwd).exists() else None,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        self._procs[name] = proc
        self._readers.append(asyncio.create_task(self._drain(name, proc)))

    async def stop(self):
        for t in self._readers:
            t.cancel()
        self._readers.clear()
        for p in self._procs.values():
            if p.returncode is None:
                try:
                    p.terminate()
                    await asyncio.wait_for(p.wait(), timeout=2)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
        self._procs.clear()
        if self._tap:
            self._tap.close()
            self._tap = None
        DEVICE_HOLDERS.discard("tetra")
        await self._convert_voice()
        self._state["started_at"] = None
        return self.status()

    async def _convert_voice(self):
        script = KIT_DIR / "recorder" / "raw" / "raw2wav.sh"
        if script.exists():
            try:
                p = await asyncio.create_subprocess_exec(
                    "bash", str(script), cwd=str(script.parent),
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                await asyncio.wait_for(p.wait(), timeout=30)
            except Exception:
                pass

    def voices(self):
        wav_dir = KIT_DIR / "recorder" / "wav"
        out = []
        if wav_dir.exists():
            for f in sorted(wav_dir.glob("*.wav"), key=lambda x: -x.stat().st_mtime)[:60]:
                out.append({"name": f.name, "size": f.stat().st_size,
                            "mtime": f.stat().st_mtime})
        return {"wav_dir": str(wav_dir), "files": out}

    def voice_path(self, name: str):
        safe = os.path.basename(name)
        p = KIT_DIR / "recorder" / "wav" / safe
        return p if p.exists() and p.suffix == ".wav" else None


tetra = TetraManager()
