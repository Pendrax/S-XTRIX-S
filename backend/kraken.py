"""KrakenSDR direction finding — azimuth bearings → source location on the map.

Ingests Direction-of-Arrival (DoA) bearings from a KrakenSDR running
krakensdr_doa, then localises the emitter:

  * ingestion : polls the KrakenSDR `DOA_value.html` CSV feed (angle, confidence,
    RSSI, freq, station lat/lon) AND accepts POST (Full-POST / simple JSON) on
    /api/kraken/doa.
  * TRIANGULATION : least-squares intersection of the azimuth lines taken from
    the (moving) receiver positions — Stansfield-style estimator.
  * TRILATERATION (RSSI correlation) : power-weighted centroid of the receiver
    positions, used as a robust fallback / cross-check.

KrakenSDR is local coherent hardware → unavailable in the cloud preview
(status gated). Ingestion, storage, the localisation math and the map overlay
are 100% functional and testable. Nothing is fabricated.
"""
import asyncio
import math
import time
from datetime import datetime, timezone

import httpx

from db import db

DEFAULT = {"base_url": "http://krakensdr.local:8081", "enabled": False,
           "min_confidence": 4.0, "session_id": None}
POLL_S = 0.4
MAX_BEARINGS = 2000
_EARTH = 111320.0


class KrakenManager:
    def __init__(self):
        self._cfg = dict(DEFAULT)
        self._bearings = []          # recent bearings (in memory)
        self._task = None
        self._seq = 0
        self._last_epoch = None
        self._last_error = None
        self._last_poll = None
        self._loaded = False

    # ---------------- config ----------------
    async def _load(self):
        if self._loaded:
            return
        doc = await db.settings.find_one({"key": "kraken_config"})
        if doc and isinstance(doc.get("value"), dict):
            self._cfg = {**DEFAULT, **doc["value"]}
        self._loaded = True

    async def _save(self):
        await db.settings.update_one({"key": "kraken_config"},
                                     {"$set": {"key": "kraken_config", "value": self._cfg}}, upsert=True)

    async def set_config(self, payload):
        await self._load()
        if payload.get("base_url"):
            url = str(payload["base_url"]).strip().rstrip("/")
            if not url.startswith(("http://", "https://")):
                raise ValueError("base_url invalide (http:// ou https:// requis)")
            self._cfg["base_url"] = url
        if "min_confidence" in payload:
            self._cfg["min_confidence"] = float(payload["min_confidence"])
        if "session_id" in payload:
            self._cfg["session_id"] = payload["session_id"]
        if "enabled" in payload:
            self._cfg["enabled"] = bool(payload["enabled"])
        await self._save()
        if self._cfg["enabled"]:
            self._ensure_poll()
        return await self.status()

    def _ensure_poll(self):
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def status(self):
        await self._load()
        reachable = False
        err = self._last_error
        try:
            async with httpx.AsyncClient(timeout=2.5) as cli:
                r = await cli.get(f"{self._cfg['base_url']}/DOA_value.html")
                reachable = r.status_code == 200
        except Exception as e:
            err = str(e)[:150]
        return {**self._cfg, "installed": reachable, "polling": self._task is not None and not self._task.done(),
                "bearings": len(self._bearings), "last_poll": self._last_poll,
                "last_error": err, "fix": self.compute_fix()}

    # ---------------- ingestion ----------------
    async def ingest(self, b: dict, source="post"):
        """Store one bearing. Fields: azimuth, confidence, rssi, freq_mhz, lat, lon."""
        try:
            az = float(b.get("azimuth"))
        except (TypeError, ValueError):
            return None
        conf = float(b.get("confidence", 0) or 0)
        if conf < float(self._cfg.get("min_confidence", 0) or 0):
            return None
        lat, lon = b.get("lat"), b.get("lon")
        if lat is None or lon is None:
            return None
        self._seq += 1
        rec = {"id": self._seq, "ts": b.get("ts") or time.time(),
               "azimuth": az % 360.0, "confidence": conf,
               "rssi": float(b.get("rssi", 0) or 0),
               "freq_mhz": (float(b["freq_mhz"]) if b.get("freq_mhz") else None),
               "lat": float(lat), "lon": float(lon),
               "station_id": b.get("station_id"), "source": source}
        self._bearings.append(rec)
        if len(self._bearings) > MAX_BEARINGS:
            self._bearings = self._bearings[-MAX_BEARINGS:]
        try:
            await db.kraken_bearings.insert_one({**rec, "session_id": self._cfg.get("session_id"),
                                                 "iso": datetime.now(timezone.utc).isoformat()})
        except Exception:
            pass
        return rec

    def _parse_doa_csv(self, text: str):
        """Parse a KrakenSDR DOA_value.html CSV line (Kraken App DOA format)."""
        parts = [p.strip() for p in text.strip().split(",")]
        if len(parts) < 10:
            return None
        try:
            epoch = parts[0]
            if epoch == self._last_epoch:
                return None
            self._last_epoch = epoch
            return {"ts": float(epoch) / 1000.0, "azimuth": float(parts[1]),
                    "confidence": float(parts[2]), "rssi": float(parts[3]),
                    "freq_mhz": float(parts[4]) / 1e6 if parts[4] else None,
                    "station_id": parts[7], "lat": float(parts[8]), "lon": float(parts[9])}
        except (ValueError, IndexError):
            return None

    async def _run(self):
        while self._cfg.get("enabled"):
            self._last_poll = time.time()
            try:
                async with httpx.AsyncClient(timeout=2.0) as cli:
                    r = await cli.get(f"{self._cfg['base_url']}/DOA_value.html")
                    b = self._parse_doa_csv(r.text)
                    if b:
                        await self.ingest(b, source="poll")
                    self._last_error = None
            except Exception as e:
                self._last_error = str(e)[:150]
                await asyncio.sleep(3)
            await asyncio.sleep(POLL_S)

    # ---------------- localisation math ----------------
    def _recent(self, limit=120):
        return self._bearings[-limit:]

    def compute_fix(self, limit=120):
        bs = self._recent(limit)
        if len(bs) < 2:
            return {"available": False, "reason": "≥2 relèvements requis", "bearings": len(bs)}
        lat0 = sum(b["lat"] for b in bs) / len(bs)
        lon0 = sum(b["lon"] for b in bs) / len(bs)
        mlat = _EARTH
        mlon = _EARTH * math.cos(math.radians(lat0))

        def to_xy(lat, lon):
            return ((lon - lon0) * mlon, (lat - lat0) * mlat)

        def to_ll(x, y):
            return (lat0 + y / mlat, lon0 + x / mlon)

        # --- triangulation: least-squares intersection of azimuth lines ---
        a11 = a12 = a22 = b1 = b2 = 0.0
        distinct = set()
        for b in bs:
            x, y = to_xy(b["lat"], b["lon"])
            distinct.add((round(x, 1), round(y, 1)))
            ar = math.radians(b["azimuth"])
            dx, dy = math.sin(ar), math.cos(ar)        # east, north (compass)
            w = max(0.1, b["confidence"] / 99.0)       # weight by confidence
            p11, p12, p22 = 1 - dx * dx, -dx * dy, 1 - dy * dy
            a11 += w * p11; a12 += w * p12; a22 += w * p22
            b1 += w * (p11 * x + p12 * y)
            b2 += w * (p12 * x + p22 * y)
        tri = None
        det = a11 * a22 - a12 * a12
        if len(distinct) >= 2 and abs(det) > 1e-6:
            px = (a22 * b1 - a12 * b2) / det
            py = (a11 * b2 - a12 * b1) / det
            # residual RMS (perpendicular distances)
            res = []
            for b in bs:
                x, y = to_xy(b["lat"], b["lon"])
                ar = math.radians(b["azimuth"])
                dx, dy = math.sin(ar), math.cos(ar)
                vx, vy = px - x, py - y
                perp = abs(vx * dy - vy * dx)           # |v × d|
                res.append(perp)
            rms = (sum(r * r for r in res) / len(res)) ** 0.5
            flat, flon = to_ll(px, py)
            # covariance ellipse: C = s² · A⁻¹ (tightens as bearings/geometry grow)
            s2 = (sum(r * r for r in res) / max(1, len(res) - 2))
            inv11, inv12, inv22 = a22 / det, -a12 / det, a11 / det
            cxx, cxy, cyy = s2 * inv11, s2 * inv12, s2 * inv22
            tr = (cxx + cyy) / 2.0
            dsc = math.sqrt(max(0.0, ((cxx - cyy) / 2.0) ** 2 + cxy * cxy))
            lam1, lam2 = tr + dsc, max(0.0, tr - dsc)
            k = 2.0                                    # ~2σ display ellipse
            a_m = k * math.sqrt(max(0.0, lam1))
            b_m = k * math.sqrt(max(0.0, lam2))
            ang = math.degrees(0.5 * math.atan2(2 * cxy, cxx - cyy))
            tri = {"lat": round(flat, 6), "lon": round(flon, 6),
                   "error_m": round(rms, 1), "n": len(bs),
                   "ellipse": {"a_m": round(min(a_m, 5000), 1), "b_m": round(min(b_m, 5000), 1),
                               "angle_deg": round(ang, 1)}}

        # --- trilateration by RSSI correlation: power-weighted centroid ---
        wsum = sx = sy = 0.0
        for b in bs:
            x, y = to_xy(b["lat"], b["lon"])
            p = 10 ** (b["rssi"] / 20.0) if b["rssi"] else 1.0   # relative amplitude
            wsum += p; sx += p * x; sy += p * y
        tril = None
        if wsum > 0:
            tlat, tlon = to_ll(sx / wsum, sy / wsum)
            tril = {"lat": round(tlat, 6), "lon": round(tlon, 6), "n": len(bs)}

        # --- receiver GPS track (path traced as the KrakenSDR moves) ---
        path = []
        for b in bs:
            p = [round(b["lat"], 6), round(b["lon"], 6)]
            if not path or path[-1] != p:
                path.append(p)

        return {"available": tri is not None, "triangulation": tri,
                "trilateration": tril, "bearings": len(bs),
                "distinct_positions": len(distinct), "path": path}

    def bearings(self, limit=300):
        return {"bearings": self._recent(limit), "count": len(self._bearings)}

    async def clear(self):
        self._bearings = []
        self._seq = 0
        self._last_epoch = None
        try:
            await db.kraken_bearings.delete_many({})
        except Exception:
            pass
        return {"cleared": True}


kraken = KrakenManager()
