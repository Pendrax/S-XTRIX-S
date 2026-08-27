"""ADS-B aviation receiver (1090 MHz) — live aircraft from a real dongle.

Spawns dump1090 (`--net`), which decodes Mode-S/ADS-B and serves the SBS-1
BaseStation CSV feed on TCP 127.0.0.1:30003. A background task parses that feed
into live aircraft state (position, altitude, callsign, speed, track). 100%
passive. Needs dump1090 + an RTL-SDR locally → clean 400 in the cloud. The
/ingest endpoint accepts real SBS lines / records so the parser is testable
without hardware.
"""
import asyncio
import shutil
import time

SBS_PORT = 30003


def adsb_binary():
    for b in ("dump1090", "dump1090-fa", "dump1090-mutability", "readsb"):
        p = shutil.which(b)
        if p:
            return p
    return None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class AdsbManager:
    def __init__(self):
        self._proc = None
        self._reader = None
        self._running = False
        self._ac = {}
        self._started_at = None
        self._msgs = 0
        self._error = None

    def available(self):
        return adsb_binary() is not None

    def _apply_sbs(self, line):
        p = line.strip().split(",")
        if len(p) < 22 or p[0] != "MSG":
            return None
        icao = (p[4] or "").strip().upper()
        if not icao:
            return None
        ac = self._ac.get(icao) or {"icao": icao, "callsign": None, "lat": None, "lon": None,
                                    "alt_ft": None, "speed_kt": None, "track": None,
                                    "vrate_fpm": None, "squawk": None, "msgs": 0,
                                    "first": time.time()}
        cs = (p[10] or "").strip()
        if cs:
            ac["callsign"] = cs
        if _f(p[11]) is not None:
            ac["alt_ft"] = _f(p[11])
        if _f(p[12]) is not None:
            ac["speed_kt"] = _f(p[12])
        if _f(p[13]) is not None:
            ac["track"] = _f(p[13])
        if _f(p[14]) is not None and _f(p[15]) is not None:
            ac["lat"] = _f(p[14])
            ac["lon"] = _f(p[15])
        if _f(p[16]) is not None:
            ac["vrate_fpm"] = _f(p[16])
        sq = (p[17] or "").strip()
        if sq:
            ac["squawk"] = sq
        ac["msgs"] += 1
        ac["seen"] = time.time()
        self._ac[icao] = ac
        self._msgs += 1
        return ac

    def _prune(self, ttl=60):
        now = time.time()
        for k in [k for k, v in self._ac.items() if now - v.get("seen", 0) > ttl]:
            self._ac.pop(k, None)

    async def _read_feed(self):
        reader = writer = None
        for _ in range(20):
            if not self._running:
                return
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", SBS_PORT)
                break
            except Exception:
                await asyncio.sleep(0.5)
        if reader is None:
            self._error = "flux SBS 30003 injoignable (dump1090 n'a pas ouvert le port)"
            return
        try:
            while self._running:
                line = await reader.readline()
                if not line:
                    break
                self._apply_sbs(line.decode(errors="ignore"))
        except Exception as ex:
            self._error = str(ex)
        finally:
            if writer:
                try:
                    writer.close()
                except Exception:
                    pass

    async def start(self, gain=None):
        if self._running:
            raise ValueError("Réception ADS-B déjà en cours")
        binary = adsb_binary()
        if not binary:
            raise ValueError("dump1090 introuvable — installez dump1090 (RTL-SDR requis, local)")
        cmd = [binary, "--net", "--quiet"]
        if gain and str(gain).lower() != "auto":
            cmd += ["--gain", str(gain)]
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        except Exception as ex:
            raise ValueError(f"Lancement dump1090 impossible : {ex}")
        self._running = True
        self._started_at = time.time()
        self._error = None
        self._reader = asyncio.create_task(self._read_feed())
        await asyncio.sleep(2.0)
        if self._proc.returncode is not None:
            self._running = False
            err = b""
            try:
                err = await self._proc.stderr.read()
            except Exception:
                pass
            raise ValueError("dump1090 s'est arrêté immédiatement — "
                             f"{err.decode(errors='ignore')[-400:]}")
        return self.status()

    async def stop(self):
        self._running = False
        if self._reader:
            self._reader.cancel()
            self._reader = None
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
        sbs = body.get("sbs")
        if isinstance(sbs, str):
            for ln in sbs.splitlines():
                if self._apply_sbs(ln):
                    n += 1
        for ac in (body.get("aircraft") or []):
            icao = (ac.get("icao") or "").upper()
            if not icao:
                continue
            cur = self._ac.get(icao) or {"icao": icao, "msgs": 0, "first": time.time()}
            for k in ("callsign", "lat", "lon", "alt_ft", "speed_kt", "track",
                      "vrate_fpm", "squawk"):
                if k in ac:
                    cur[k] = ac[k]
            cur["msgs"] = cur.get("msgs", 0) + 1
            cur["seen"] = time.time()
            self._ac[icao] = cur
            self._msgs += 1
            n += 1
        return {"accepted": n}

    def data(self):
        self._prune()
        now = time.time()
        ac = []
        for a in self._ac.values():
            d = dict(a)
            d["age_s"] = round(now - a.get("seen", now), 1)
            ac.append(d)
        ac.sort(key=lambda x: (x.get("lat") is None, -(x.get("msgs") or 0)))
        with_pos = [a for a in ac if a.get("lat") is not None]
        return {"aircraft": ac, "count": len(ac), "with_position": len(with_pos)}

    def status(self):
        return {"running": self._running, "installed": self.available(),
                "binary": adsb_binary(), "sbs_port": SBS_PORT,
                "started_at": self._started_at, "msgs": self._msgs,
                "tracked": len(self._ac), "error": self._error}

    def clear(self):
        self._ac.clear()
        self._msgs = 0
        return {"cleared": True}


adsb = AdsbManager()
