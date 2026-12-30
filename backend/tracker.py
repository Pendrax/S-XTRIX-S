"""Unified Tactical Tracker — fuses every REAL positional source into tracks.

Sources (all real, nothing fabricated):
  - ADS-B aircraft (adsb)          kind=aircraft
  - AIS ships (ais)                kind=ship
  - SIGINT geo-tagged emitters     kind=rf
  - Rogue BTS geolocated (threat)  kind=bts
  - TMSI target goniometry fix     kind=cellular
  - KrakenSDR triangulated source  kind=rf (source=kraken)
  - generic operator ingest        kind=<given>

Each track carries a fading trail (history), a light constant-velocity Kalman
filter (velocity vector + predicted position at T+horizon), a threat level, an
optional target lock and a detail sheet. Geofence zones raise enter/exit alerts
(and can trigger the 24/7 station webhook). A track exists only when a real
sensor reports a position — in the cloud preview no hardware feeds it, so it
stays empty and is tested via /api/tracker/ingest (real operator/sensor data).
"""
import asyncio
import math
import time
from collections import deque
from datetime import datetime, timezone

import numpy as np

from db import db

DEFAULT_CFG = {"horizon_s": 30.0, "fuse_radius_m": 60.0, "trail_len": 120,
               "track_ttl_s": 120.0}
_EARTH = 111320.0
HISTORY_TTL_S = 7 * 86400          # replay retention chosen by the operator (7 days)
HISTORY_MAX_POINTS = 40000
EMERGENCY_SQUAWK = {"7500": "détournement", "7600": "panne radio", "7700": "urgence générale"}
_SEV_RANK = {"critical": 3, "high": 2, "warning": 1, "info": 0}


def _now():
    return time.time()


def _iso(ts):
    try:
        return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None
    except Exception:
        return None


def _dt(ts):
    try:
        return datetime.fromtimestamp(ts, timezone.utc)
    except Exception:
        return None


def _f(x):
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def _kt_ms(kt):
    v = _f(kt)
    return round(v * 0.514444, 2) if v is not None else None


def _sev_rank(s):
    return _SEV_RANK.get(s, 0)


def _haversine(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _point_in_zone(lat, lon, z):
    if z.get("type") == "circle":
        if z.get("lat") is None or z.get("radius_m") is None:
            return False
        return _haversine(lat, lon, z["lat"], z["lon"]) <= z["radius_m"]
    if z.get("type") == "polygon":
        pts = z.get("points") or []
        if len(pts) < 3:
            return False
        inside = False
        n = len(pts)
        j = n - 1
        for i in range(n):
            yi, xi = pts[i][0], pts[i][1]
            yj, xj = pts[j][0], pts[j][1]
            if ((yi > lat) != (yj > lat)) and \
               (lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi):
                inside = not inside
            j = i
        return inside
    return False


class _KF:
    """Light constant-velocity Kalman filter in local ENU metres.

    State x = [east, north, v_east, v_north]. Measurements = position (E, N).
    """

    def __init__(self, lat0, lon0):
        self.lat0 = lat0
        self.lon0 = lon0
        self.coslat = math.cos(math.radians(lat0)) or 1e-6
        self.x = None
        self.P = None
        self.t = None

    def _to_en(self, lat, lon):
        e = (lon - self.lon0) * _EARTH * self.coslat
        n = (lat - self.lat0) * _EARTH
        return e, n

    def _to_ll(self, e, n):
        lon = self.lon0 + e / (_EARTH * self.coslat)
        lat = self.lat0 + n / _EARTH
        return lat, lon

    def update(self, ts, lat, lon):
        e, n = self._to_en(lat, lon)
        z = np.array([e, n], dtype=float)
        if self.x is None:
            self.x = np.array([e, n, 0.0, 0.0], dtype=float)
            self.P = np.diag([25.0, 25.0, 100.0, 100.0]).astype(float)
            self.t = ts
            return
        dt = ts - self.t
        if dt <= 0:
            dt = 1e-3
        dt = min(dt, 60.0)
        self.t = ts
        F = np.array([[1, 0, dt, 0], [0, 1, 0, dt], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
        G = np.array([[0.5 * dt * dt, 0], [0, 0.5 * dt * dt], [dt, 0], [0, dt]], dtype=float)
        q = 4.0                       # accel process-noise variance (m/s^2)^2
        Q = G @ G.T * q
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q
        H = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], dtype=float)
        R = np.diag([30.0, 30.0]).astype(float)
        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(4) - K @ H) @ self.P

    def velocity(self):
        if self.x is None:
            return 0.0, 0.0
        return float(self.x[2]), float(self.x[3])

    def predict(self, horizon):
        if self.x is None:
            return None
        e = self.x[0] + self.x[2] * horizon
        n = self.x[1] + self.x[3] * horizon
        return self._to_ll(e, n)


class TrackManager:
    def __init__(self):
        self._tracks = {}
        self._locked = set()
        self._zones = {}
        self._events = deque(maxlen=400)
        self._alerts = deque(maxlen=100)
        self._cfg = dict(DEFAULT_CFG)
        self._zone_state = {}
        self._pred_fired = set()
        self._gonio_fired = set()
        self._hist_buf = []
        self._watch_task = None
        self._loaded = False
        self._last_refresh = None
        self._lock = asyncio.Lock()

    # ---------------- persistence ----------------
    async def _load(self):
        if self._loaded:
            return
        try:
            doc = await db.settings.find_one({"key": "tracker_config"})
            if doc and isinstance(doc.get("value"), dict):
                self._cfg = {**DEFAULT_CFG, **doc["value"]}
            lk = await db.settings.find_one({"key": "tracker_locks"})
            if lk and isinstance(lk.get("value"), list):
                self._locked = set(lk["value"])
            zs = await db.tracker_zones.find({}, {"_id": 0}).to_list(300)
            self._zones = {z["id"]: z for z in zs}
        except Exception:
            pass
        try:
            await db.tracker_history.create_index("at", expireAfterSeconds=HISTORY_TTL_S)
            await db.tracker_history.create_index([("ts", 1)])
        except Exception:
            pass
        self._loaded = True
        self._ensure_watcher()

    def _ensure_watcher(self):
        """24/7 background loop: keeps evaluating predictions and auto-goniometry
        while at least one track is locked (zones optional), so the alarm / DF
        fires even when the tracker page is not open."""
        if self._watch_task and not self._watch_task.done():
            return
        if not self._locked:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._watch_task = loop.create_task(self._watch())

    async def _watch(self):
        try:
            while self._locked:
                await asyncio.sleep(5.0)
                try:
                    await self.refresh()
                except Exception:
                    pass
        finally:
            self._watch_task = None

    # ---------------- track upsert ----------------
    def _upsert(self, source, key, kind, label, lat, lon, ts=None, **extra):
        lat = _f(lat)
        lon = _f(lon)
        if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
            return None
        ts = _f(ts) or _now()
        tid = f"{source}:{key}"
        tr = self._tracks.get(tid)
        if tr is None:
            tr = {"id": tid, "source": source, "key": str(key), "kind": kind or "rf",
                  "label": label or str(key), "first_seen": ts,
                  "history": deque(maxlen=int(self._cfg["trail_len"])),
                  "kf": _KF(lat, lon)}
            self._tracks[tid] = tr
        if kind:
            tr["kind"] = kind
        if label:
            tr["label"] = label
        tr["lat"] = lat
        tr["lon"] = lon
        tr["last_seen"] = ts
        if extra.get("severity"):
            tr["severity"] = extra["severity"]
        for k in ("alt_ft", "reported_speed", "reported_course", "detail",
                  "error_m", "cell_key", "meta"):
            if extra.get(k) is not None:
                tr[k] = extra[k]
        hist = tr["history"]
        moved = (not hist) or _haversine(hist[-1][1], hist[-1][2], lat, lon) >= 3.0
        aged = (not hist) or (ts - hist[-1][0]) >= 1.0
        if moved or aged:
            hist.append((ts, lat, lon))
            tr["kf"].update(ts, lat, lon)
        self._record(tr, ts, lat, lon)
        return tr

    # ---------------- replay history (real fixes only) ----------------
    def _record(self, tr, ts, lat, lon):
        """Queue a real fix for the replay timeline: on movement (>=5 m, >=5 s)
        or as a 60 s heartbeat while the track is still reported."""
        p = tr.get("persisted")
        if p is not None and ts - p[0] < 60.0 and not (
                ts - p[0] >= 5.0 and _haversine(p[1], p[2], lat, lon) >= 5.0):
            return
        at = _dt(ts)
        if at is None:
            return
        tr["persisted"] = (ts, lat, lon)
        self._hist_buf.append({"tid": tr["id"], "src": tr["source"], "kind": tr.get("kind"),
                               "label": tr.get("label"), "sev": tr.get("severity", "info"),
                               "lat": lat, "lon": lon, "ts": ts, "at": at})

    async def _flush_history(self):
        if not self._hist_buf:
            return
        docs, self._hist_buf = self._hist_buf, []
        try:
            await db.tracker_history.insert_many(docs, ordered=False)
        except Exception:
            pass

    async def history(self, hours=24.0):
        """Recorded real positions over the last `hours`, grouped per track and
        down-sampled (last fix per time bucket) so long windows stay light."""
        await self._load()
        await self._flush_history()
        hours = max(0.1, min(_f(hours) or 24.0, HISTORY_TTL_S / 3600.0))
        end = _now()
        start = end - hours * 3600.0
        q = {"ts": {"$gte": start, "$lte": end}, "hidden": {"$ne": True}}
        lo = await db.tracker_history.find_one(q, {"_id": 0, "ts": 1}, sort=[("ts", 1)])
        hi = await db.tracker_history.find_one(q, {"_id": 0, "ts": 1}, sort=[("ts", -1)])
        span = (hi["ts"] - lo["ts"]) if lo and hi else 0.0
        bucket = max(5.0, span / 1500.0)
        pipeline = [
            {"$match": q},
            {"$sort": {"ts": 1}},
            {"$group": {"_id": {"tid": "$tid", "b": {"$floor": {"$divide": ["$ts", bucket]}}},
                        "ts": {"$last": "$ts"}, "lat": {"$last": "$lat"},
                        "lon": {"$last": "$lon"}, "src": {"$last": "$src"},
                        "kind": {"$last": "$kind"}, "label": {"$last": "$label"},
                        "sev": {"$last": "$sev"}}},
            {"$sort": {"ts": -1}},
            {"$limit": HISTORY_MAX_POINTS},
        ]
        rows = await db.tracker_history.aggregate(
            pipeline, allowDiskUse=True).to_list(HISTORY_MAX_POINTS)
        rows.reverse()
        tracks = {}
        for r in rows:
            tid = r["_id"]["tid"]
            t = tracks.get(tid)
            if t is None:
                t = tracks[tid] = {"id": tid, "points": []}
            t.update({"source": r.get("src"), "kind": r.get("kind"),
                      "label": r.get("label") or tid, "severity": r.get("sev") or "info"})
            t["points"].append([round(r["ts"], 1), round(r["lat"], 6), round(r["lon"], 6)])
        out = sorted(tracks.values(), key=lambda t: t["points"][0][0])
        return {"hours": hours, "start": start, "end": end, "bucket_s": round(bucket, 1),
                "tracks": out, "points": len(rows),
                "first_ts": rows[0]["ts"] if rows else None,
                "last_ts": rows[-1]["ts"] if rows else None,
                "truncated": len(rows) >= HISTORY_MAX_POINTS,
                "retention_days": HISTORY_TTL_S // 86400}

    async def hide_history(self):
        """Operator action: withdraw the recorded history from the replay (soft
        delete — the documents expire on their own with the retention TTL)."""
        await self._load()
        self._hist_buf = []
        res = await db.tracker_history.update_many(
            {"hidden": {"$ne": True}}, {"$set": {"hidden": True}})
        return {"hidden": res.modified_count}

    # ---------------- live source ingest ----------------
    async def refresh(self):
        await self._load()
        async with self._lock:
            self._pull_adsb()
            self._pull_ais()
            await self._pull_sigint()
            await self._pull_rogue_bts()
            self._pull_tmsi()
            self._pull_kraken()
            now = _now()
            self._prune(now)
            self._fuse()
            await self._geofence(now)
            await self._auto_goniometry(now)
            self._last_refresh = now
            snap = self._snapshot()
        await self._flush_history()
        self._ensure_watcher()
        return snap

    def _pull_adsb(self):
        try:
            import adsb
            for a in adsb.adsb.data().get("aircraft", []):
                if a.get("lat") is None:
                    continue
                sq = a.get("squawk")
                sev = "critical" if sq in EMERGENCY_SQUAWK else "info"
                self._upsert("adsb", a["icao"], "aircraft",
                             a.get("callsign") or a.get("icao"), a["lat"], a["lon"],
                             ts=a.get("seen"), severity=sev,
                             alt_ft=a.get("alt_ft"),
                             reported_speed=_kt_ms(a.get("speed_kt")),
                             reported_course=a.get("track"),
                             meta={"squawk": sq, "icao": a.get("icao"),
                                   "emergency": EMERGENCY_SQUAWK.get(sq),
                                   "vrate_fpm": a.get("vrate_fpm")})
        except Exception:
            pass

    def _pull_ais(self):
        try:
            import ais
            for s in ais.ais.data().get("ships", []):
                if s.get("lat") is None:
                    continue
                self._upsert("ais", s["mmsi"], "ship",
                             s.get("name") or f"MMSI {s.get('mmsi')}", s["lat"], s["lon"],
                             ts=s.get("seen"), severity="info",
                             reported_speed=_kt_ms(s.get("sog")),
                             reported_course=s.get("cog"),
                             meta={"mmsi": s.get("mmsi"), "ship_type": s.get("ship_type"),
                                   "heading": s.get("heading")})
        except Exception:
            pass

    async def _pull_sigint(self):
        try:
            import sigint_scan
            res = await sigint_scan.sigint.detections(limit=200)
            for d in res.get("detections", []):
                if d.get("lat") is None or d.get("lon") is None:
                    continue
                key = d.get("name") or f"det{d.get('id')}"
                sev = "high" if d.get("suspicious") else "info"
                self._upsert("sigint", key, "rf",
                             f"{(d.get('protocol') or '?').upper()} · {d.get('name') or d.get('id')}",
                             d["lat"], d["lon"], ts=d.get("ts"), severity=sev,
                             detail=d.get("reason"),
                             meta={"protocol": d.get("protocol"), "rssi": d.get("rssi"),
                                   "freq_mhz": d.get("freq_mhz")})
        except Exception:
            pass

    async def _pull_rogue_bts(self):
        try:
            import threat as threatmod
            camp = await threatmod.assess_campaign(db)
            sevmap = {"critique": "critical", "eleve": "high", "moyen": "warning",
                      "faible": "info"}
            for t in camp.get("threats", []):
                if t.get("est_lat") is None or t.get("level") == "aucun":
                    continue
                self._upsert("rogue_bts", t.get("cell_key"), "bts",
                             f"{t.get('operator') or '?'} · CID {t.get('cell_id')}",
                             t["est_lat"], t["est_lon"],
                             severity=sevmap.get(t.get("level"), "info"),
                             detail="Rogue BTS" + (" mobile" if t.get("mobile") else ""),
                             cell_key=t.get("cell_key"),
                             meta={"lac": t.get("lac"), "arfcn": t.get("arfcn"),
                                   "score": t.get("score"), "level": t.get("level"),
                                   "mobile": t.get("mobile")})
        except Exception:
            pass

    def _pull_tmsi(self):
        try:
            import tmsi_mapper
            stt = tmsi_mapper.tmsi_mapper.status()
            for a in stt.get("target_alerts", []):
                fix = a.get("goniometry") or {}
                if fix.get("lat") is None:
                    continue
                self._upsert("tmsi", a.get("tmsi"), "cellular", f"TMSI {a.get('tmsi')}",
                             fix["lat"], fix["lon"], ts=a.get("ts"), severity="high",
                             detail="Cible TMSI re-paginée", error_m=fix.get("error_m"),
                             meta={"arfcn": a.get("arfcn"), "operator": a.get("operator"),
                                   "lac": a.get("lac"), "cid": a.get("cid")})
        except Exception:
            pass

    def _pull_kraken(self):
        try:
            import kraken
            fix = kraken.kraken.compute_fix()
            tri = (fix or {}).get("triangulation")
            if tri and tri.get("lat") is not None:
                self._upsert("kraken", "fix", "rf", "Source KrakenSDR (DoA)",
                             tri["lat"], tri["lon"], severity="high",
                             error_m=tri.get("error_m"), detail="Radiogoniométrie KrakenSDR",
                             meta={"error_m": tri.get("error_m"),
                                   "bearings": fix.get("bearings")})
        except Exception:
            pass

    # ---------------- housekeeping ----------------
    def _prune(self, now):
        ttl = self._cfg["track_ttl_s"]
        for tid in list(self._tracks):
            tr = self._tracks[tid]
            if tid in self._locked:
                continue
            if now - tr.get("last_seen", 0) > ttl:
                self._tracks.pop(tid, None)
                for k in [k for k in self._zone_state if k[0] == tid]:
                    self._zone_state.pop(k, None)

    def _fuse(self):
        """Group tracks from DIFFERENT sources within fuse_radius_m (union-find)."""
        r = self._cfg["fuse_radius_m"]
        tracks = [t for t in self._tracks.values() if t.get("lat") is not None]
        parent = {t["id"]: t["id"] for t in tracks}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for i, a in enumerate(tracks):
            for b in tracks[i + 1:]:
                if a["source"] == b["source"]:
                    continue
                if _haversine(a["lat"], a["lon"], b["lat"], b["lon"]) <= r:
                    union(a["id"], b["id"])
        roots = {}
        gid = 0
        for t in tracks:
            root = find(t["id"])
            roots.setdefault(root, []).append(t)
        for root, members in roots.items():
            if len(members) >= 2:
                gid += 1
                for m in members:
                    m["group_id"] = gid
            else:
                members[0]["group_id"] = None

    async def _geofence(self, now):
        for tr in self._tracks.values():
            if tr.get("lat") is None:
                continue
            for zid, z in self._zones.items():
                inside = _point_in_zone(tr["lat"], tr["lon"], z)
                key = (tr["id"], zid)
                was = self._zone_state.get(key)
                self._zone_state[key] = inside
                if was is None:
                    continue
                if inside and not was and z.get("alert_on") in ("enter", "both"):
                    await self._zone_event("enter", tr, z, now)
                elif not inside and was and z.get("alert_on") in ("exit", "both"):
                    await self._zone_event("exit", tr, z, now)
        # --- predictive intrusion for LOCKED tracks (alarm before arrival) ---
        active = set()
        for tr in self._tracks.values():
            pi = self._predicted_intrusion(tr)
            if not pi:
                continue
            key = (tr["id"], pi["zone_id"])
            active.add(key)
            if key not in self._pred_fired:
                self._pred_fired.add(key)
                await self._pred_alert(tr, pi, now)
        self._pred_fired &= active

    def _predicted_intrusion(self, tr):
        """Return the first zone a LOCKED, moving track is predicted to enter
        (but is not yet inside), with a rough ETA — else None."""
        if tr.get("id") not in self._locked or tr.get("lat") is None:
            return None
        pred = tr["kf"].predict(self._cfg["horizon_s"])
        if not pred:
            return None
        vx, vy = tr["kf"].velocity()
        speed = math.hypot(vx, vy)
        for zid, z in self._zones.items():
            if z.get("alert_on") not in ("enter", "both"):
                continue
            if _point_in_zone(tr["lat"], tr["lon"], z):
                continue
            if _point_in_zone(pred[0], pred[1], z):
                eta = None
                if z.get("type") == "circle" and speed > 0.3:
                    d = _haversine(tr["lat"], tr["lon"], z["lat"], z["lon"])
                    eta = round(max(0.0, (d - z["radius_m"]) / speed), 1)
                elif z.get("type") == "polygon" and speed > 0.3:
                    h = self._cfg["horizon_s"]
                    for i in range(1, 31):
                        p = tr["kf"].predict(h * i / 30.0)
                        if _point_in_zone(p[0], p[1], z):
                            eta = round(h * i / 30.0, 1)
                            break
                return {"zone_id": zid, "zone_name": z.get("name"), "eta_s": eta,
                        "pred_lat": round(pred[0], 6), "pred_lon": round(pred[1], 6)}
        return None

    async def _pred_alert(self, tr, pi, ts):
        eta = pi.get("eta_s")
        eta_txt = f" (ETA ~{int(eta)} s)" if eta is not None else ""
        msg = (f"INTRUSION PRÉDITE — la piste verrouillée « {tr.get('label')} » devrait "
               f"entrer dans la zone « {pi['zone_name']} »{eta_txt}")
        alert = {"id": f"pred:{tr['id']}:{pi['zone_id']}:{int(ts)}",
                 "type": "zone_predicted", "severity": "critical",
                 "track_id": tr["id"], "track_label": tr.get("label"),
                 "zone_id": pi["zone_id"], "zone_name": pi["zone_name"],
                 "eta_s": eta, "lat": tr["lat"], "lon": tr["lon"],
                 "message": msg, "ts": ts, "iso": _iso(ts)}
        self._alerts.appendleft(alert)
        self._events.appendleft(alert)
        try:
            import station
            await station.station._dispatch("tracker_predicted", "critical", msg, alert)
        except Exception:
            pass

    def alerts(self, limit=50):
        return {"alerts": list(self._alerts)[:limit], "count": len(self._alerts)}

    # ---------------- auto direction finding on critical locked tracks ----------------
    async def _auto_goniometry(self, now):
        """As soon as a LOCKED track becomes CRITICAL, automatically trigger
        KrakenSDR direction finding and raise an alert with the estimated fix."""
        active = set()
        for tr in self._tracks.values():
            if tr.get("id") not in self._locked or tr.get("severity") != "critical":
                continue
            active.add(tr["id"])
            if tr["id"] in self._gonio_fired:
                continue
            self._gonio_fired.add(tr["id"])
            await self._fire_gonio(tr, now)
        self._gonio_fired &= active

    async def _fire_gonio(self, tr, ts):
        label = tr.get("label")
        res = {}
        try:
            import ai_assistant
            res = await ai_assistant._start_goniometry({"cell_key": f"piste {label}"})
        except Exception:
            res = {}
        fix = (res or {}).get("fix")
        if fix and fix.get("lat") is not None:
            msg = (f"AUTO-GONIOMÉTRIE — piste verrouillée critique « {label} » : "
                   f"source estimée {fix['lat']:.5f}, {fix['lon']:.5f} "
                   f"(±{fix.get('error_m', '?')} m)")
        else:
            msg = (f"AUTO-GONIOMÉTRIE déclenchée — piste verrouillée critique « {label} » "
                   f"(KrakenSDR activé, en attente de relèvements DoA)")
        alert = {"id": f"gonio:{tr['id']}:{int(ts)}", "type": "gonio_auto",
                 "severity": "critical", "track_id": tr["id"], "track_label": label,
                 "lat": tr.get("lat"), "lon": tr.get("lon"), "fix": fix,
                 "message": msg, "ts": ts, "iso": _iso(ts)}
        self._alerts.appendleft(alert)
        self._events.appendleft(alert)

    async def _zone_event(self, kind, tr, z, ts):
        verb = "est entrée dans" if kind == "enter" else "est sortie de"
        msg = f"{tr.get('label')} {verb} la zone « {z.get('name')} »"
        sev = z.get("severity") or "warning"
        ev = {"type": f"zone_{kind}", "severity": sev, "message": msg,
              "track_id": tr["id"], "track_label": tr.get("label"),
              "zone_id": z["id"], "zone_name": z.get("name"),
              "lat": tr["lat"], "lon": tr["lon"], "ts": ts, "iso": _iso(ts)}
        self._events.appendleft(ev)
        try:
            import station
            await station.station._dispatch("tracker_zone", sev, msg, ev)
        except Exception:
            pass

    # ---------------- snapshot ----------------
    def _snapshot(self):
        horizon = self._cfg["horizon_s"]
        out = []
        for tr in self._tracks.values():
            if tr.get("lat") is None:
                continue
            vx, vy = tr["kf"].velocity()
            speed = math.hypot(vx, vy)
            heading = (math.degrees(math.atan2(vx, vy)) % 360) if speed > 0.3 else None
            pred = tr["kf"].predict(horizon) if speed > 0.3 else None
            out.append({
                "id": tr["id"], "source": tr["source"], "key": tr["key"],
                "kind": tr.get("kind"), "label": tr.get("label"),
                "lat": round(tr["lat"], 6), "lon": round(tr["lon"], 6),
                "severity": tr.get("severity", "info"),
                "first_seen": tr.get("first_seen"), "last_seen": tr.get("last_seen"),
                "first_iso": _iso(tr.get("first_seen")), "last_iso": _iso(tr.get("last_seen")),
                "age_s": round(_now() - tr.get("last_seen", 0), 1),
                "alt_ft": tr.get("alt_ft"),
                "speed_ms": round(speed, 1), "speed_kmh": round(speed * 3.6, 1),
                "heading": round(heading, 1) if heading is not None else None,
                "reported_speed": tr.get("reported_speed"),
                "reported_course": tr.get("reported_course"),
                "predicted": ({"lat": round(pred[0], 6), "lon": round(pred[1], 6),
                               "horizon_s": horizon} if pred else None),
                "predicted_intrusion": self._predicted_intrusion(tr),
                "trail": [[round(la, 6), round(lo, 6)] for (_, la, lo) in tr["history"]],
                "trail_len": len(tr["history"]),
                "locked": tr["id"] in self._locked,
                "group_id": tr.get("group_id"),
                "detail": tr.get("detail"), "error_m": tr.get("error_m"),
                "cell_key": tr.get("cell_key"), "meta": tr.get("meta") or {},
            })
        out.sort(key=lambda t: (not t["locked"], -_sev_rank(t["severity"]),
                                -(t["last_seen"] or 0)))
        by_kind, by_source = {}, {}
        by_sev = {"critical": 0, "high": 0, "warning": 0, "info": 0}
        groups = {}
        for t in out:
            by_kind[t["kind"]] = by_kind.get(t["kind"], 0) + 1
            by_source[t["source"]] = by_source.get(t["source"], 0) + 1
            by_sev[t["severity"]] = by_sev.get(t["severity"], 0) + 1
            if t["group_id"]:
                groups.setdefault(t["group_id"], []).append(t["id"])
        fused = {str(g): ids for g, ids in groups.items() if len(ids) >= 2}
        pred_intrusions = [t for t in out if t.get("predicted_intrusion")]
        return {
            "generated_at": _iso(_now()),
            "config": self._cfg,
            "tracks": out,
            "zones": list(self._zones.values()),
            "events": list(self._events)[:120],
            "alerts": list(self._alerts)[:50],
            "fused": fused,
            "stats": {"total": len(out), "locked": sum(1 for t in out if t["locked"]),
                      "fused_groups": len(fused), "on_map": len(out),
                      "predicting": sum(1 for t in out if t["predicted"]),
                      "predicted_intrusions": len(pred_intrusions),
                      "by_kind": by_kind, "by_source": by_source, "by_severity": by_sev},
        }

    async def state(self):
        return await self.refresh()

    # ---------------- generic operator ingest ----------------
    async def ingest(self, body):
        await self._load()
        obs = body.get("observations")
        if obs is None and body.get("lat") is not None:
            obs = [body]
        n = 0
        async with self._lock:
            for o in (obs or []):
                source = o.get("source") or "manual"
                key = o.get("key") or o.get("id") or o.get("label")
                if key is None:
                    continue
                tr = self._upsert(
                    source, key, o.get("kind") or "rf", o.get("label") or str(key),
                    o.get("lat"), o.get("lon"), ts=o.get("ts"),
                    severity=o.get("severity") or "info", alt_ft=_f(o.get("alt_ft")),
                    reported_speed=_f(o.get("speed_ms")),
                    reported_course=_f(o.get("course")),
                    detail=o.get("detail"), meta=o.get("meta"))
                if tr:
                    n += 1
            self._fuse()
            await self._geofence(_now())
        await self._flush_history()
        return {"accepted": n, "tracks": len(self._tracks)}

    # ---------------- lock ----------------
    async def lock(self, track_id, locked=True):
        await self._load()
        if not track_id:
            raise ValueError("track_id requis")
        if locked:
            self._locked.add(track_id)
        else:
            self._locked.discard(track_id)
        try:
            await db.settings.update_one(
                {"key": "tracker_locks"},
                {"$set": {"key": "tracker_locks", "value": sorted(self._locked)}}, upsert=True)
        except Exception:
            pass
        self._ensure_watcher()
        return {"locked": sorted(self._locked)}

    # ---------------- zones ----------------
    async def zones(self):
        await self._load()
        return {"zones": list(self._zones.values())}

    async def add_zone(self, body):
        await self._load()
        ztype = body.get("type", "circle")
        z = {"id": body.get("id") or f"zone-{int(_now() * 1000)}",
             "name": (body.get("name") or "Zone").strip()[:60],
             "type": ztype,
             "alert_on": body.get("alert_on") if body.get("alert_on") in ("enter", "exit", "both") else "both",
             "severity": body.get("severity") if body.get("severity") in _SEV_RANK else "warning",
             "color": body.get("color") or "#F59E0B"}
        if ztype == "circle":
            lat, lon, rad = _f(body.get("lat")), _f(body.get("lon")), _f(body.get("radius_m"))
            if lat is None or lon is None or not rad or rad <= 0:
                raise ValueError("zone cercle : lat, lon et radius_m (>0) requis")
            z.update({"lat": lat, "lon": lon, "radius_m": min(rad, 500000.0)})
        elif ztype == "polygon":
            pts = body.get("points") or []
            if len(pts) < 3:
                raise ValueError("zone polygone : au moins 3 points requis")
            if len(pts) > 500:
                raise ValueError("zone polygone : 500 points maximum")
            try:
                z["points"] = [[float(p[0]), float(p[1])] for p in pts]
            except (TypeError, ValueError, IndexError):
                raise ValueError("zone polygone : points invalides ([lat, lon] attendus)")
            if any(abs(p[0]) > 90 or abs(p[1]) > 180 for p in z["points"]):
                raise ValueError("zone polygone : coordonnées hors limites")
        else:
            raise ValueError("type de zone invalide (circle | polygon)")
        self._zones[z["id"]] = z
        try:
            await db.tracker_zones.update_one({"id": z["id"]}, {"$set": z}, upsert=True)
        except Exception:
            pass
        self._ensure_watcher()
        return {"zone": z, "zones": list(self._zones.values())}

    async def delete_zone(self, zid):
        await self._load()
        self._zones.pop(zid, None)
        for k in [k for k in self._zone_state if k[1] == zid]:
            self._zone_state.pop(k, None)
        try:
            await db.tracker_zones.delete_one({"id": zid})
        except Exception:
            pass
        return {"zones": list(self._zones.values())}

    # ---------------- config ----------------
    async def set_config(self, body):
        await self._load()
        bounds = {"horizon_s": (5, 600), "fuse_radius_m": (5, 5000),
                  "trail_len": (10, 500), "track_ttl_s": (10, 3600)}
        for k, (lo, hi) in bounds.items():
            if body.get(k) is not None:
                v = _f(body[k])
                if v is not None:
                    self._cfg[k] = max(lo, min(hi, v))
        self._cfg["trail_len"] = int(self._cfg["trail_len"])
        try:
            await db.settings.update_one(
                {"key": "tracker_config"},
                {"$set": {"key": "tracker_config", "value": self._cfg}}, upsert=True)
        except Exception:
            pass
        return {"config": self._cfg}

    # ---------------- AI ----------------
    async def ai_analyze(self, track_id):
        snap = self._snapshot()
        tr = next((t for t in snap["tracks"] if t["id"] == track_id), None)
        if not tr:
            raise ValueError("piste introuvable")
        import ai_assistant
        res = await ai_assistant.analyze_track(tr)
        return {"track_id": track_id, **res}

    async def clear(self):
        async with self._lock:
            self._tracks.clear()
            self._zone_state.clear()
            self._events.clear()
            self._alerts.clear()
            self._pred_fired.clear()
            self._gonio_fired.clear()
        return {"cleared": True}


tracker = TrackManager()
