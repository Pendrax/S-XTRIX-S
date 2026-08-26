"""SIGINT / RF Map — multi-protocol signal detection + RSSI triangulation.

Fuses the two open-source tools the operator asked for:

  * arall/sigint  — a unified catalog of RF *detections* (protocol, freq, RSSI,
    GPS position) and **RSSI triangulation** of an emitter from several receiver
    positions (log-distance path-loss + linearised least-squares trilateration).
  * onticsoluciones/RFMap — scanner *plugins* (PMR-446 power, GSM/BTS, WiFi APs,
    BLE devices) with malicious-device flagging (Karma / Pineapple heuristics),
    plotted on a map.

RTL-SDR / adapter features are gated in the cloud (rtl_power, nmcli, bluetoothctl
absent → clean 400). Ingestion (POST), the detection catalog, the triangulation
math and the map are 100% real and testable. Nothing is fabricated.
"""
import asyncio
import math
import shutil
import time
from datetime import datetime, timezone

from db import db
from scan_engine import DEVICE_HOLDERS

PLUGINS = {
    "pmr_scan":  {"label": "PMR-446 (puissance)", "hw": "rtl-sdr", "protocol": "pmr"},
    "gsm_scan":  {"label": "GSM / BTS", "hw": "session", "protocol": "gsm"},
    "wifi_scan": {"label": "WiFi (SSID/BSSID/RSSI)", "hw": "wifi", "protocol": "wifi"},
    "ble_scan":  {"label": "Bluetooth LE", "hw": "bluetooth", "protocol": "ble"},
}
PMR_CHANNELS = [446.00625 + i * 0.0125 for i in range(16)]   # PMR446 (16 ch, 12.5 kHz)
_EARTH = 111320.0


class SigintManager:
    def __init__(self):
        self._seq = 0

    # ---------------- detections store ----------------
    async def _add(self, det: dict, session_id=None):
        self._seq += 1
        rec = {"id": self._seq, "ts": det.get("ts") or time.time(),
               "protocol": det.get("protocol", "unknown"),
               "name": det.get("name"), "freq_mhz": det.get("freq_mhz"),
               "rssi": det.get("rssi"), "lat": det.get("lat"), "lon": det.get("lon"),
               "suspicious": bool(det.get("suspicious")), "reason": det.get("reason"),
               "meta": det.get("meta") or {}, "source": det.get("source", "scan")}
        try:
            await db.sigint_detections.insert_one({**rec, "session_id": session_id,
                "iso": datetime.now(timezone.utc).isoformat()})
        except Exception:
            pass
        return rec

    async def ingest(self, det: dict, session_id=None):
        det = dict(det)
        self._flag_suspicious(det)
        rec = await self._add(det, session_id)
        return rec

    def _flag_suspicious(self, det):
        proto = det.get("protocol")
        meta = det.get("meta") or {}
        if proto == "wifi":
            if meta.get("ssid") in (None, "", "<hidden>") and det.get("name") in (None, ""):
                det["suspicious"] = True; det["reason"] = "SSID caché"
            if meta.get("karma") or meta.get("pineapple"):
                det["suspicious"] = True; det["reason"] = "Karma/Pineapple probable"

    async def detections(self, limit=500, protocol=None, session_id=None):
        q = {}
        if protocol:
            q["protocol"] = protocol
        if session_id:
            q["session_id"] = session_id
        try:
            docs = await db.sigint_detections.find(q, {"_id": 0}).sort("ts", -1).to_list(limit)
        except Exception:
            docs = []
        by = {}
        for d in docs:
            by[d.get("protocol", "?")] = by.get(d.get("protocol", "?"), 0) + 1
        return {"detections": docs, "count": len(docs), "by_protocol": by,
                "suspicious": sum(1 for d in docs if d.get("suspicious"))}

    async def clear(self):
        try:
            await db.sigint_detections.delete_many({})
        except Exception:
            pass
        self._seq = 0
        return {"cleared": True}

    def plugin_list(self):
        avail = {"pmr_scan": bool(shutil.which("rtl_power")), "gsm_scan": True,
                 "wifi_scan": bool(shutil.which("nmcli") or shutil.which("iw")),
                 "ble_scan": bool(shutil.which("bluetoothctl"))}
        return {"plugins": [{"id": k, "label": v["label"], "protocol": v["protocol"],
                             "hw": v["hw"], "available": avail.get(k, False)}
                            for k, v in PLUGINS.items()],
                "device_busy": sorted(DEVICE_HOLDERS)}

    # ---------------- scanner plugins ----------------
    async def scan(self, plugin, params=None, session_id=None):
        params = params or {}
        if plugin not in PLUGINS:
            raise ValueError(f"plugin inconnu : {plugin}")
        lat, lon = params.get("lat"), params.get("lon")
        if plugin == "pmr_scan":
            return await self._pmr_scan(lat, lon, session_id)
        if plugin == "gsm_scan":
            return await self._gsm_scan(lat, lon, session_id)
        if plugin == "wifi_scan":
            return await self._wifi_scan(lat, lon, session_id)
        if plugin == "ble_scan":
            return await self._ble_scan(lat, lon, session_id)

    async def _pmr_scan(self, lat, lon, session_id):
        if not shutil.which("rtl_power"):
            raise ValueError("rtl_power introuvable — nécessite RTL-SDR local")
        if DEVICE_HOLDERS:
            raise ValueError(f"Clé RTL-SDR occupée par : {', '.join(sorted(DEVICE_HOLDERS))}")
        DEVICE_HOLDERS.add("sigint")
        try:
            out = "/tmp/pmr_scan.csv"
            cmd = ["rtl_power", "-f", "446000000:446200000:12500", "-i", "2", "-1", out]
            proc = await asyncio.create_subprocess_exec(*cmd,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(proc.communicate(), timeout=40)
            from pathlib import Path
            pts = []
            for line in Path(out).read_text().splitlines():
                p = [x.strip() for x in line.split(",")]
                if len(p) < 7:
                    continue
                low = float(p[2]); step = float(p[4])
                for i, v in enumerate(p[6:]):
                    try:
                        pts.append((low + step * i, float(v)))
                    except ValueError:
                        pass
            dets = []
            for ch, f_mhz in enumerate(PMR_CHANNELS, 1):
                hz = f_mhz * 1e6
                near = [v for (fr, v) in pts if abs(fr - hz) <= 6250]
                if not near:
                    continue
                power = round(max(near), 1)
                rec = await self._add({"protocol": "pmr", "name": f"PMR {ch}",
                    "freq_mhz": round(f_mhz, 4), "rssi": power, "lat": lat, "lon": lon,
                    "meta": {"channel": ch}}, session_id)
                dets.append(rec)
            return {"plugin": "pmr_scan", "count": len(dets), "detections": dets}
        finally:
            DEVICE_HOLDERS.discard("sigint")

    async def _gsm_scan(self, lat, lon, session_id):
        q = {"session_ids": session_id} if session_id else {}
        try:
            cells = await db.cells.find(q, {"_id": 0}).sort("power", -1).to_list(60)
        except Exception:
            cells = []
        dets = []
        for c in cells:
            f = None
            try:
                from gsm_decoder import arfcn_freq_dl
                f = arfcn_freq_dl(c.get("arfcn"))
            except Exception:
                f = None
            rec = await self._add({"protocol": "gsm", "name": c.get("cell_key"),
                "freq_mhz": round(f, 3) if f else None, "rssi": c.get("power"),
                "lat": c.get("lat") or lat, "lon": c.get("lon") or lon,
                "suspicious": (c.get("score") or 0) >= 50,
                "reason": "Rogue BTS suspecté" if (c.get("score") or 0) >= 50 else None,
                "meta": {"arfcn": c.get("arfcn"), "lac": c.get("lac"), "cid": c.get("cid"),
                         "score": c.get("score")}}, session_id)
            dets.append(rec)
        return {"plugin": "gsm_scan", "count": len(dets), "detections": dets}

    async def _wifi_scan(self, lat, lon, session_id):
        binp = shutil.which("nmcli") or shutil.which("iw")
        if not binp:
            raise ValueError("nmcli/iw introuvable — nécessite un adaptateur WiFi local")
        try:
            proc = await asyncio.create_subprocess_exec("nmcli", "-t", "-f",
                "SSID,BSSID,SIGNAL,FREQ", "dev", "wifi", "list", "--rescan", "yes",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=25)
        except Exception as e:
            raise ValueError(f"scan WiFi échoué : {e}")
        rows, ssid_bssids = [], {}
        for line in out.decode(errors="ignore").splitlines():
            parts = line.split(":")
            if len(parts) < 4:
                continue
            ssid = parts[0]; bssid = ":".join(parts[1:7]) if len(parts) >= 7 else parts[1]
            rows.append((ssid, bssid, parts[-2], parts[-1]))
            ssid_bssids.setdefault(ssid or "<hidden>", set()).add(bssid)
        dets = []
        for ssid, bssid, sig, freq in rows:
            karma = ssid and len(ssid_bssids.get(ssid, set())) >= 3
            rec = await self.ingest({"protocol": "wifi", "name": ssid or "<hidden>",
                "freq_mhz": (float(freq) if freq.replace('.', '', 1).isdigit() else None),
                "rssi": (float(sig) - 100 if sig.isdigit() else None), "lat": lat, "lon": lon,
                "meta": {"ssid": ssid, "bssid": bssid, "karma": karma}}, session_id)
            dets.append(rec)
        return {"plugin": "wifi_scan", "count": len(dets), "detections": dets}

    async def _ble_scan(self, lat, lon, session_id):
        if not shutil.which("bluetoothctl"):
            raise ValueError("bluetoothctl introuvable — nécessite un adaptateur Bluetooth local")
        try:
            proc = await asyncio.create_subprocess_exec("bash", "-c",
                "bluetoothctl --timeout 8 scan on 2>/dev/null; bluetoothctl devices",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
        except Exception as e:
            raise ValueError(f"scan BLE échoué : {e}")
        dets = []
        for line in out.decode(errors="ignore").splitlines():
            if line.startswith("Device "):
                p = line.split(" ", 2)
                mac = p[1] if len(p) > 1 else "?"
                name = p[2] if len(p) > 2 else mac
                rec = await self._add({"protocol": "ble", "name": name, "lat": lat, "lon": lon,
                    "meta": {"mac": mac}}, session_id)
                dets.append(rec)
        return {"plugin": "ble_scan", "count": len(dets), "detections": dets}

    # ---------------- RSSI triangulation (arall/sigint) ----------------
    async def triangulate(self, protocol, key, session_id=None, p0=-40.0, n_exp=2.5):
        q = {"protocol": protocol, "name": key, "rssi": {"$ne": None},
             "lat": {"$ne": None}, "lon": {"$ne": None}}
        if session_id:
            q["session_id"] = session_id
        try:
            docs = await db.sigint_detections.find(q, {"_id": 0}).to_list(500)
        except Exception:
            docs = []
        pts = [(d["lat"], d["lon"], d["rssi"]) for d in docs]
        distinct = {(round(la, 5), round(lo, 5)) for la, lo, _ in pts}
        if len(distinct) < 3:
            return {"available": False, "reason": "≥3 positions distinctes avec RSSI requises",
                    "positions": len(distinct), "samples": len(pts)}
        lat0 = sum(p[0] for p in pts) / len(pts)
        lon0 = sum(p[1] for p in pts) / len(pts)
        mlat, mlon = _EARTH, _EARTH * math.cos(math.radians(lat0))
        obs = []
        for la, lo, rssi in pts:
            x = (lo - lon0) * mlon; y = (la - lat0) * mlat
            d = 10 ** ((p0 - rssi) / (10.0 * n_exp))     # log-distance path loss (m)
            obs.append((x, y, d))
        # linearised trilateration: subtract the strongest-RSSI reference equation
        ref = min(range(len(obs)), key=lambda i: obs[i][2])   # closest (smallest d)
        x1, y1, d1 = obs[ref]
        A11 = A12 = A22 = B1 = B2 = 0.0
        rows = 0
        for i, (xi, yi, di) in enumerate(obs):
            if i == ref:
                continue
            ax = 2 * (xi - x1); ay = 2 * (yi - y1)
            bb = (xi * xi - x1 * x1) + (yi * yi - y1 * y1) + (d1 * d1 - di * di)
            A11 += ax * ax; A12 += ax * ay; A22 += ay * ay
            B1 += ax * bb; B2 += ay * bb; rows += 1
        det = A11 * A22 - A12 * A12
        if rows < 2 or abs(det) < 1e-6:
            return {"available": False, "reason": "géométrie insuffisante", "positions": len(distinct)}
        px = (A22 * B1 - A12 * B2) / det
        py = (A11 * B2 - A12 * B1) / det
        # residual (distance error) RMS
        res = [abs(math.hypot(px - xi, py - yi) - di) for (xi, yi, di) in obs]
        rms = (sum(r * r for r in res) / len(res)) ** 0.5
        flat = lat0 + py / mlat; flon = lon0 + px / mlon
        return {"available": True, "protocol": protocol, "key": key,
                "lat": round(flat, 6), "lon": round(flon, 6),
                "error_m": round(rms, 1), "positions": len(distinct), "samples": len(pts)}


sigint = SigintManager()
