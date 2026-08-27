"""AIS maritime receiver (161.975 / 162.025 MHz) — live ships from a real dongle.

Spawns `rtl_ais`, which demodulates AIS and emits NMEA AIVDM sentences to
UDP 127.0.0.1:10110. A background task decodes them with `pyais` into live ship
state (position, MMSI, name, course, speed). 100% passive. Needs rtl_ais + an
RTL-SDR locally → clean 400 in the cloud. /ingest accepts real AIVDM sentences
so the decoder is testable without hardware.
"""
import asyncio
import shutil
import time

from pyais import decode as ais_decode

AIS_UDP_PORT = 10110


def ais_binary():
    return shutil.which("rtl_ais")


class _UdpProto(asyncio.DatagramProtocol):
    def __init__(self, on_line):
        self._on_line = on_line

    def datagram_received(self, data, addr):
        for ln in data.decode(errors="ignore").splitlines():
            ln = ln.strip()
            if ln.startswith("!AIVDM") or ln.startswith("!AIVDO"):
                self._on_line(ln)


class AisManager:
    def __init__(self):
        self._proc = None
        self._transport = None
        self._running = False
        self._ships = {}
        self._frag = {}
        self._started_at = None
        self._msgs = 0
        self._error = None

    def available(self):
        return ais_binary() is not None

    def _apply(self, sentence):
        try:
            parts = sentence.split(",")
            total = int(parts[1])
            idx = int(parts[2])
            seq = parts[3]
        except Exception:
            return None
        try:
            if total > 1:
                buf = self._frag.setdefault(seq or "_", {})
                buf[idx] = sentence
                if len(buf) < total:
                    return None
                sentences = [buf[i] for i in sorted(buf)]
                self._frag.pop(seq or "_", None)
                msg = ais_decode(*[s.encode() for s in sentences])
            else:
                msg = ais_decode(sentence.encode())
        except Exception:
            return None
        mmsi = getattr(msg, "mmsi", None)
        if mmsi is None:
            return None
        mmsi = str(mmsi)
        sh = self._ships.get(mmsi) or {"mmsi": mmsi, "name": None, "lat": None, "lon": None,
                                       "sog": None, "cog": None, "heading": None,
                                       "ship_type": None, "msgs": 0, "first": time.time()}
        lat = getattr(msg, "lat", None)
        lon = getattr(msg, "lon", None)
        if isinstance(lat, (int, float)) and abs(lat) <= 90:
            sh["lat"] = round(lat, 6)
        if isinstance(lon, (int, float)) and abs(lon) <= 180:
            sh["lon"] = round(lon, 6)
        sog = getattr(msg, "speed", None)
        if isinstance(sog, (int, float)):
            sh["sog"] = float(sog)
        cog = getattr(msg, "course", None)
        if isinstance(cog, (int, float)):
            sh["cog"] = float(cog)
        hdg = getattr(msg, "heading", None)
        if isinstance(hdg, (int, float)) and hdg != 511:
            sh["heading"] = float(hdg)
        name = getattr(msg, "shipname", None)
        if name:
            sh["name"] = str(name).strip()
        st = getattr(msg, "ship_type", None)
        if st is not None:
            sh["ship_type"] = str(st)
        sh["msgs"] += 1
        sh["seen"] = time.time()
        self._ships[mmsi] = sh
        self._msgs += 1
        return sh

    def _prune(self, ttl=900):
        now = time.time()
        for k in [k for k, v in self._ships.items() if now - v.get("seen", 0) > ttl]:
            self._ships.pop(k, None)

    async def start(self, gain=None):
        if self._running:
            raise ValueError("Réception AIS déjà en cours")
        binary = ais_binary()
        if not binary:
            raise ValueError("rtl_ais introuvable — installez rtl-ais (RTL-SDR requis, local)")
        loop = asyncio.get_event_loop()
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProto(self._apply), local_addr=("127.0.0.1", AIS_UDP_PORT))
        cmd = [binary, "-h", "127.0.0.1", "-P", str(AIS_UDP_PORT)]
        if gain and str(gain).lower() != "auto":
            cmd += ["-g", str(gain)]
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        except Exception as ex:
            self._transport.close()
            self._transport = None
            raise ValueError(f"Lancement rtl_ais impossible : {ex}")
        self._running = True
        self._started_at = time.time()
        self._error = None
        await asyncio.sleep(2.0)
        if self._proc.returncode is not None:
            self._running = False
            if self._transport:
                self._transport.close()
                self._transport = None
            err = b""
            try:
                err = await self._proc.stderr.read()
            except Exception:
                pass
            raise ValueError("rtl_ais s'est arrêté immédiatement — "
                             f"{err.decode(errors='ignore')[-400:]}")
        return self.status()

    async def stop(self):
        self._running = False
        if self._transport:
            self._transport.close()
            self._transport = None
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
        return self.status()

    def ingest(self, body):
        n = 0
        nmea = body.get("nmea")
        lines = nmea if isinstance(nmea, list) else [nmea] if isinstance(nmea, str) else []
        for ln in lines:
            for s in str(ln).splitlines():
                if self._apply(s.strip()):
                    n += 1
        return {"accepted": n}

    def data(self):
        self._prune()
        now = time.time()
        ships = []
        for s in self._ships.values():
            d = dict(s)
            d["age_s"] = round(now - s.get("seen", now), 1)
            ships.append(d)
        ships.sort(key=lambda x: (x.get("lat") is None, -(x.get("msgs") or 0)))
        with_pos = [s for s in ships if s.get("lat") is not None]
        return {"ships": ships, "count": len(ships), "with_position": len(with_pos)}

    def status(self):
        return {"running": self._running, "installed": self.available(),
                "binary": ais_binary(), "udp_port": AIS_UDP_PORT,
                "started_at": self._started_at, "msgs": self._msgs,
                "tracked": len(self._ships), "error": self._error}

    def clear(self):
        self._ships.clear()
        self._frag.clear()
        self._msgs = 0
        return {"cleared": True}


ais = AisManager()
