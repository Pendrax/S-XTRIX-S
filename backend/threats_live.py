"""Unified real-time threat dashboard aggregation.

Merges the latest REAL threats across modules onto one map + one alert feed:
  - Rogue BTS      (threat.assess_campaign over all sessions)
  - Hostile scanners / TSCM   (rf_surveillance detections)
  - Re-paged TMSI targets     (tmsi_mapper target watch alerts)
  - SIGINT detections         (sigint_scan, suspicious / geo-tagged)
Plus the 24/7 station journal as the alert feed. Nothing is simulated: each
source reads only observed data, and a source with no hardware simply yields
nothing (no fabricated markers or positions).
"""
from datetime import datetime, timezone

import threat as threatmod

SEV_FROM_LEVEL = {"critique": "critical", "eleve": "high", "moyen": "warning",
                  "faible": "info", "aucun": "info"}
SEV_COLOR = {"critical": "#EF4444", "high": "#F97316", "warning": "#F59E0B", "info": "#22D3EE"}


def _epoch(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and v:
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0.0
    return 0.0


def _iso(ts):
    try:
        return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None
    except Exception:
        return None


async def _rogue_bts(db):
    out = []
    try:
        camp = await threatmod.assess_campaign(db)
    except Exception:
        return out
    for t in camp.get("threats", []):
        if t.get("level") in ("aucun", "faible"):
            continue
        sev = SEV_FROM_LEVEL.get(t.get("level"), "info")
        ts = _epoch(t.get("last_seen"))
        trig = t.get("triggered") or []
        detail = ", ".join(i["label"] for i in trig[:3]) or "cohérence cellule anormale"
        if t.get("mobile"):
            detail = "IMSI-catcher mobile · " + detail
        out.append({
            "id": f"bts:{t.get('cell_key')}", "source": "rogue_bts", "kind": "Rogue BTS",
            "severity": sev, "score": t.get("score"),
            "label": f"{t.get('operator') or '?'} · CID {t.get('cell_id')}",
            "detail": detail, "lat": t.get("est_lat"), "lon": t.get("est_lon"),
            "cell_key": t.get("cell_key"), "ts": ts, "iso": _iso(ts),
            "meta": {"lac": t.get("lac"), "arfcn": t.get("arfcn"),
                     "mobile": t.get("mobile"), "sessions": t.get("sessions")},
        })
    return out


async def _tscm():
    out = []
    try:
        import rf_surveillance
        res = await rf_surveillance.surveillance.detections(limit=120)
    except Exception:
        return out
    for d in res.get("detections", []):
        sev = d.get("severity") if d.get("severity") in SEV_COLOR else "warning"
        out.append({
            "id": f"tscm:{d.get('device_id')}:{int(d.get('ts', 0))}", "source": "tscm",
            "kind": "Scanner hostile (TSCM)", "severity": sev, "score": d.get("threat_score"),
            "label": f"{d.get('type')} · {d.get('freq_mhz')} MHz",
            "detail": (f"{d.get('class_label')} · pic {d.get('peak_dbm')} dBm "
                       f"· persistance {d.get('persistence')}"),
            "lat": None, "lon": None, "cell_key": None,
            "ts": _epoch(d.get("ts")), "iso": d.get("iso"),
            "meta": {"device_id": d.get("device_id")},
        })
    return out


def _tmsi_targets():
    out = []
    try:
        import tmsi_mapper
        stt = tmsi_mapper.tmsi_mapper.status()
    except Exception:
        return out
    for a in stt.get("target_alerts", []):
        fix = a.get("goniometry") or {}
        loc = []
        if a.get("operator"):
            loc.append(a["operator"])
        if a.get("lac"):
            loc.append(f"LAC {a['lac']}/CI {a.get('cid')}")
        out.append({
            "id": f"tmsi:{a.get('tmsi')}:{int(a.get('ts', 0))}", "source": "tmsi_target",
            "kind": "Cible TMSI re-paginée", "severity": "high", "score": None,
            "label": f"TMSI {a.get('tmsi')}",
            "detail": " · ".join(loc) or "re-pagination de la cible détectée",
            "lat": fix.get("lat"), "lon": fix.get("lon"), "cell_key": None,
            "ts": _epoch(a.get("ts")), "iso": a.get("iso"),
            "meta": {"arfcn": a.get("arfcn"), "gonio": a.get("gonio_msg")},
        })
    return out


async def _sigint():
    out = []
    try:
        import sigint_scan
        res = await sigint_scan.sigint.detections(limit=200)
    except Exception:
        return out
    for d in res.get("detections", []):
        susp = bool(d.get("suspicious"))
        has_geo = d.get("lat") is not None and d.get("lon") is not None
        if not susp and not has_geo:
            continue
        out.append({
            "id": f"sigint:{d.get('id')}", "source": "sigint", "kind": "Détection SIGINT",
            "severity": "high" if susp else "info", "score": None,
            "label": f"{(d.get('protocol') or '?').upper()} · {d.get('name') or '?'}",
            "detail": (d.get("reason") or (f"{d.get('freq_mhz')} MHz · {d.get('rssi')} dBm"
                       if d.get("freq_mhz") else (d.get("protocol") or "détection"))),
            "lat": d.get("lat"), "lon": d.get("lon"), "cell_key": None,
            "ts": _epoch(d.get("ts")), "iso": d.get("iso"),
            "meta": {"protocol": d.get("protocol")},
        })
    return out


async def _guardian():
    try:
        import bts_guardian
        return await bts_guardian.guardian_threats()
    except Exception:
        return []


async def build_live_threats(db, feed_limit=80):
    threats = []
    threats += await _rogue_bts(db)
    threats += await _tscm()
    threats += _tmsi_targets()
    threats += await _sigint()
    threats += await _guardian()

    for t in threats:
        t["color"] = SEV_COLOR.get(t["severity"], "#22D3EE")
    threats.sort(key=lambda t: -(t.get("ts") or 0))

    map_points = [t for t in threats if t.get("lat") is not None and t.get("lon") is not None]

    by_sev = {"critical": 0, "high": 0, "warning": 0, "info": 0}
    by_source = {}
    for t in threats:
        by_sev[t["severity"]] = by_sev.get(t["severity"], 0) + 1
        by_source[t["source"]] = by_source.get(t["source"], 0) + 1

    # ---- alert feed: station journal + notable (non-info) threats, time-ordered ----
    feed = []
    try:
        import station
        ev = await station.station.events(limit=feed_limit)
        for e in ev.get("events", []):
            sev = e.get("severity") if e.get("severity") in SEV_COLOR else "info"
            feed.append({"source": "station", "type": e.get("type"), "severity": sev,
                         "message": e.get("message"), "ts": _epoch(e.get("ts")),
                         "iso": e.get("iso")})
    except Exception:
        pass
    for t in threats:
        if t["severity"] == "info":
            continue
        feed.append({"source": t["source"], "type": t["kind"], "severity": t["severity"],
                     "message": f"{t['label']} — {t['detail']}", "ts": t.get("ts") or 0,
                     "iso": t.get("iso")})
    for f in feed:
        f["color"] = SEV_COLOR.get(f["severity"], "#22D3EE")
    feed.sort(key=lambda f: -(f.get("ts") or 0))
    feed = feed[:feed_limit]

    top_sev = "info"
    for s in ("critical", "high", "warning", "info"):
        if by_sev.get(s):
            top_sev = s
            break

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "threats": threats,
        "map_points": map_points,
        "feed": feed,
        "stats": {"total": len(threats), "on_map": len(map_points),
                  "by_severity": by_sev, "by_source": by_source, "top_severity": top_sev},
    }
