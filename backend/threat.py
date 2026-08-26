"""Rogue BTS / IMSI-catcher threat detector.

Combines multiple PASSIVE indicators (broadcast metadata + signal + temporal
behaviour) into a weighted threat score and level per detected cell, with
detailed per-indicator evidence and correlation grouping (per session and
across the whole campaign / all sessions).

All indicators derive from openly broadcast / observed information — no
interception, NO fabricated data and NO external registry. Scoring relies
solely on the internal coherence of the cells detected by the user's own
scans (RTL-SDR / S XTRIX) and is fully user-tunable (weights + thresholds
persisted in db.settings).
"""
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone

SETTINGS_KEY = "threat_config"

DEFAULT_CONFIG = {
    "weights": {
        "no_encryption": 30, "strong_signal": 22, "lac_anomaly": 22,
        "forced_reselection": 20, "paging_flood": 25, "weak_neighbors": 15,
        "flapping": 15, "cell_barred": 10, "low_confidence": 3,
    },
    "levels": {"critique": 65, "eleve": 45, "moyen": 25, "faible": 1},
    "params": {
        "strong_signal_dbm": -55, "cro_threshold": 20,
        "mobile_spread_m": 500, "spatial_cluster_m": 400,
    },
}


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _to_epoch(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (ValueError, TypeError):
        try:
            return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError):
            return None


# ---------------- tunable config (persisted in db.settings) ----------------
def _merge_config(cfg) -> dict:
    d = DEFAULT_CONFIG
    cfg = cfg or {}
    return {
        "weights": {**d["weights"], **(cfg.get("weights") or {})},
        "levels": {**d["levels"], **(cfg.get("levels") or {})},
        "params": {**d["params"], **(cfg.get("params") or {})},
    }


async def get_threat_config(db) -> dict:
    doc = await db.settings.find_one({"key": SETTINGS_KEY}, {"_id": 0, "key": 0})
    return _merge_config(doc)


def _clamp(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


async def save_threat_config(db, body) -> dict:
    d = DEFAULT_CONFIG
    cur = await get_threat_config(db)
    body = body or {}
    w_in = body.get("weights") or {}
    weights = {k: int(_clamp(w_in.get(k, cur["weights"].get(k, dv)), 0, 60, dv))
               for k, dv in d["weights"].items()}
    lv_in = body.get("levels") or {}
    levels = {k: int(_clamp(lv_in.get(k, cur["levels"].get(k, dv)), 1, 100, dv))
              for k, dv in d["levels"].items()}
    p_in = body.get("params") or {}
    cp = cur["params"]
    dp = d["params"]
    params = {
        "strong_signal_dbm": int(_clamp(p_in.get("strong_signal_dbm", cp["strong_signal_dbm"]), -120, -20, dp["strong_signal_dbm"])),
        "cro_threshold": int(_clamp(p_in.get("cro_threshold", cp["cro_threshold"]), 0, 63, dp["cro_threshold"])),
        "mobile_spread_m": int(_clamp(p_in.get("mobile_spread_m", cp["mobile_spread_m"]), 50, 50000, dp["mobile_spread_m"])),
        "spatial_cluster_m": int(_clamp(p_in.get("spatial_cluster_m", cp["spatial_cluster_m"]), 50, 50000, dp["spatial_cluster_m"])),
    }
    cfg = {"weights": weights, "levels": levels, "params": params}
    await db.settings.update_one({"key": SETTINGS_KEY},
                                 {"$set": {**cfg, "key": SETTINGS_KEY}}, upsert=True)
    return cfg


async def reset_threat_config(db) -> dict:
    await db.settings.delete_one({"key": SETTINGS_KEY})
    return _merge_config(None)


def level_from(score: int, levels: dict) -> str:
    for name, thr in sorted(levels.items(), key=lambda kv: -kv[1]):
        if score >= thr:
            return name
    return "aucun"


RECO = {
    "critique": "Menace critique : plusieurs indices d'IMSI-catcher. Éviter la zone, ne pas s'attacher, documenter et signaler.",
    "eleve": "Menace élevée : cellule très suspecte. Corréler avec d'autres points de mesure avant conclusion.",
    "moyen": "Anomalies notables : surveiller l'évolution et re-mesurer depuis plusieurs positions.",
    "faible": "Écart mineur : probablement légitime, à confirmer.",
    "aucun": "Aucune anomalie significative — cohérente avec une BTS légitime.",
}


def _assess_cell(c: dict, op_lac, op_count, ev_by_cell, cfg) -> dict:
    """Score a single cell from REAL observed indicators only. No data
    fabrication, no external registry: relies solely on internal cell coherence.
    Weights and thresholds come from the user-tunable config."""
    w = cfg["weights"]
    p = cfg["params"]
    bp = c.get("broadcast") or {}
    ciph = bp.get("cell_options_bcch", {}).get("ciphering")          # None if not observed
    cro = bp.get("cell_selection_parameters", {}).get("cell_reselect_offset_db")
    ba = bp.get("ba_list_neighbours", []) or []
    barred = bp.get("rach_control_parameters", {}).get("cell_barred", False)
    op = c["operator"]
    lat, lon = c.get("est_lat"), c.get("est_lon")

    inds = []

    def add(iid, label, severity, weight, triggered, detail):
        inds.append({"id": iid, "label": label, "severity": severity, "weight": weight,
                     "triggered": bool(triggered), "detail": detail})

    no_enc = ciph == "A5/0"
    add("no_encryption", "Chiffrement désactivé (A5/0)", "critical", w["no_encryption"], no_enc,
        (f"Chiffrement observé sur BCCH : {ciph}" if ciph else "Chiffrement non observé (SI3 indisponible)"))

    mp = c.get("max_power")
    # A GSM downlink read by an RTL-SDR is always well below 0 dBm: a value at
    # or above -1 dBm means the frame carried no signal level (not observed).
    strong = mp is not None and p["strong_signal_dbm"] < mp <= -1
    add("strong_signal", "Signal anormalement fort", "warning", w["strong_signal"], strong,
        (f"pic {mp} dBm (seuil {p['strong_signal_dbm']} dBm · moy {c.get('avg_power')} dBm)"
         if mp is not None and mp <= -1 else "niveau de signal non observé"))

    dom_lac, dom_n = (op_lac[op].most_common(1)[0] if op_lac[op] else (None, 0))
    lac_anom = (op_count[op] >= 4 and dom_lac is not None
                and dom_n / op_count[op] >= 0.4 and c["lac"] != dom_lac)
    add("lac_anomaly", "LAC incohérent avec le voisinage", "warning", w["lac_anomaly"], lac_anom,
        f"LAC {c['lac']} vs LAC dominant {dom_lac} pour {op}")

    forced = cro is not None and cro >= p["cro_threshold"]
    add("forced_reselection", "Réselection forcée (CRO élevé)", "warning", w["forced_reselection"], forced,
        (f"Cell Reselect Offset = {cro} dB (seuil {p['cro_threshold']} dB)" if cro is not None else "CRO non observé"))

    types = ev_by_cell.get(c["cell_key"], set())
    paging_flood = "paging_flood" in types
    add("paging_flood", "Paging anormalement élevé", "critical", w["paging_flood"], paging_flood,
        ("Débit de Paging Request suspect sur cette cellule (possible IMSI-catcher / StingRay)"
         if paging_flood else "débit de paging normal / non observé"))

    weak_nb = 0 < len(ba) < 2
    add("weak_neighbors", "Liste de voisinage anormalement courte", "warning", w["weak_neighbors"], weak_nb,
        (f"{len(ba)} ARFCN voisin(s) annoncé(s) (BA list)" if ba else "voisinage non observé"))

    flap = ("lost" in types and "reappear" in types)
    add("flapping", "Apparition/disparition suspecte", "info", w["flapping"], flap,
        ("événements : " + ", ".join(sorted(types))) if types else "aucun événement")

    add("cell_barred", "Cellule barrée (RACH)", "info", w["cell_barred"], barred, "RACH cell_barred = 1")

    lowc = (c.get("confidence") or 0) < 0.3
    add("low_confidence", "Localisation peu fiable", "info", w["low_confidence"], lowc,
        f"confiance estimation {int((c.get('confidence') or 0) * 100)}%")

    score = min(100, sum(i["weight"] for i in inds if i["triggered"]))
    level = level_from(score, cfg["levels"])

    return {
        "cell_key": c["cell_key"], "operator": op, "cell_id": c["cell_id"], "lac": c["lac"],
        "arfcn": c["arfcn"], "band": c.get("band"), "frequency_mhz": c.get("frequency_mhz"),
        "avg_power": c.get("avg_power"), "max_power": c.get("max_power"),
        "confidence": c.get("confidence"), "status_radio": c.get("status"),
        "observation_count": c.get("observation_count"),
        "first_seen": c.get("first_seen"), "last_seen": c.get("last_seen"),
        "ciphering": ciph or "non observé", "cro": cro, "ba_count": len(ba),
        "est_lat": lat, "est_lon": lon,
        "score": score, "level": level, "indicators": inds,
        "triggered": [i for i in inds if i["triggered"]],
        "events": sorted(types), "recommendation": RECO[level],
    }


async def assess_session_threats(db, session_id: str) -> dict:
    cfg = await get_threat_config(db)
    cells = await db.cells.find({"session_ids": session_id}, {"_id": 0}) \
        .sort("last_seen", -1).to_list(3000)

    op_lac = defaultdict(Counter)
    op_count = Counter()
    for c in cells:
        op_lac[c["operator"]][c["lac"]] += 1
        op_count[c["operator"]] += 1

    evs = await db.events.find({"session_id": session_id}, {"_id": 0, "cell_key": 1, "type": 1}).to_list(8000)
    ev_by_cell = defaultdict(set)
    for e in evs:
        ev_by_cell[e.get("cell_key", "")].add(e["type"])

    threats = [_assess_cell(c, op_lac, op_count, ev_by_cell, cfg) for c in cells]
    threats.sort(key=lambda t: -t["score"])
    counts = Counter(t["level"] for t in threats)
    return {
        "threats": threats,
        "counts": {k: counts.get(k, 0) for k in ["critique", "eleve", "moyen", "faible", "aucun"]},
        "total": len(threats),
        "config": cfg,
        "correlations": _correlate(threats, cfg),
    }


def _position_spread(point_stats: dict):
    """Max distance (m) between the observed positions of a cell + the list."""
    pts, positions = [], []
    for v in (point_stats or {}).values():
        la, lo = v.get("lat"), v.get("lon")
        if la is None or lo is None:
            continue
        pts.append((la, lo))
        positions.append({"lat": la, "lon": lo, "n": v.get("n", 0)})
    spread = 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            spread = max(spread, haversine(pts[i][0], pts[i][1], pts[j][0], pts[j][1]))
    return spread, positions


async def assess_campaign(db) -> dict:
    """Cross-session correlation over ALL sessions: persistence in time,
    mobile IMSI-catcher (same cell seen at distant positions) and aggregated
    campaign threats."""
    cfg = await get_threat_config(db)
    cells = await db.cells.find({}, {"_id": 0}).sort("last_seen", -1).to_list(5000)

    op_lac = defaultdict(Counter)
    op_count = Counter()
    for c in cells:
        op_lac[c["operator"]][c["lac"]] += 1
        op_count[c["operator"]] += 1

    evs = await db.events.find({}, {"_id": 0, "cell_key": 1, "type": 1}).to_list(20000)
    ev_by_cell = defaultdict(set)
    for e in evs:
        ev_by_cell[e.get("cell_key", "")].add(e["type"])

    mobile_m = cfg["params"]["mobile_spread_m"]
    threats = []
    for c in cells:
        t = _assess_cell(c, op_lac, op_count, ev_by_cell, cfg)
        sids = c.get("session_ids", [])
        t["sessions"] = len(sids)
        t["session_ids"] = sids
        spread, positions = _position_spread(c.get("point_stats") or {})
        t["position_spread_m"] = round(spread)
        t["positions"] = positions
        t["mobile"] = spread > mobile_m and t["level"] != "aucun"
        threats.append(t)

    threats.sort(key=lambda t: (-t["score"], -t["sessions"]))
    counts = Counter(t["level"] for t in threats)

    persistent = sorted([t for t in threats if t["sessions"] >= 2 and t["level"] != "aucun"],
                        key=lambda t: (-t["sessions"], -t["score"]))
    mobile = sorted([t for t in threats if t["mobile"]], key=lambda t: -t["position_spread_m"])

    sessions = await db.sessions.find({}, {"_id": 0, "id": 1, "name": 1, "created_at": 1}) \
        .sort("created_at", -1).to_list(500)

    corr = _correlate(threats, cfg)
    corr["persistent"] = persistent[:100]
    corr["mobile"] = mobile[:100]
    corr["note"] = ("Corrélation de campagne : persistance temporelle (cellule vue dans plusieurs "
                    f"sessions), IMSI-catcher mobile (même cellule à des positions distantes > {mobile_m} m), "
                    "LAC partagé et proximité géographique.")
    return {
        "threats": threats,
        "counts": {k: counts.get(k, 0) for k in ["critique", "eleve", "moyen", "faible", "aucun"]},
        "total": len(threats),
        "sessions_total": len(sessions),
        "sessions": sessions,
        "config": cfg,
        "correlations": corr,
    }


def _correlate(threats, cfg) -> dict:
    cluster_m = cfg["params"]["spatial_cluster_m"]
    flagged = [t for t in threats if t["level"] in ("critique", "eleve", "moyen")]
    by = defaultdict(list)
    for t in flagged:
        by[(t["operator"], t["lac"])].append(t["cell_key"])
    by_lac = [{"operator": op, "lac": lac, "cell_keys": ks}
              for (op, lac), ks in by.items() if len(ks) > 1]

    spatial, used = [], set()
    geo = [t for t in flagged if t.get("est_lat") is not None]
    for i, a in enumerate(geo):
        if a["cell_key"] in used:
            continue
        cluster = [a["cell_key"]]
        for b in geo[i + 1:]:
            if b["cell_key"] in used:
                continue
            if haversine(a["est_lat"], a["est_lon"], b["est_lat"], b["est_lon"]) < cluster_m:
                cluster.append(b["cell_key"])
                used.add(b["cell_key"])
        if len(cluster) > 1:
            used.add(a["cell_key"])
            spatial.append({"cell_keys": cluster})
    return {"by_lac": by_lac, "spatial": spatial,
            "note": f"Corrélations de base (LAC partagé, proximité < {cluster_m} m)."}


# ---------------- Temporal replay timeline ----------------
async def build_timeline(db, session_id=None) -> dict:
    """Ordered detection timeline for the replay slider: each cell with its
    first-seen epoch + estimated position + threat level, plus an observation
    activity histogram over the whole time span."""
    if session_id:
        data = await assess_session_threats(db, session_id)
        obs_q = {"session_id": session_id}
    else:
        data = await assess_campaign(db)
        obs_q = {}
    threats = data["threats"]

    cells, epochs = [], []
    for t in threats:
        fe = _to_epoch(t.get("first_seen"))
        lat, lon = t.get("est_lat"), t.get("est_lon")
        if lat is None:
            poss = t.get("positions") or []
            if poss:
                lat, lon = poss[0]["lat"], poss[0]["lon"]
        cells.append({
            "cell_key": t["cell_key"], "operator": t["operator"], "cell_id": t["cell_id"],
            "lac": t["lac"], "arfcn": t["arfcn"], "band": t.get("band"),
            "level": t["level"], "score": t["score"],
            "first_seen": t.get("first_seen"), "last_seen": t.get("last_seen"),
            "first_epoch": fe, "lat": lat, "lon": lon,
            "observation_count": t.get("observation_count"),
        })
        if fe:
            epochs.append(fe)

    obs = await db.observations.find(obs_q, {"_id": 0, "timestamp": 1}).to_list(50000)
    obs_epochs = sorted(e for e in (_to_epoch(o.get("timestamp")) for o in obs) if e)
    all_epochs = sorted(epochs + obs_epochs)
    if not all_epochs:
        return {"start": None, "end": None, "start_epoch": None, "end_epoch": None,
                "cells": cells, "activity": [], "buckets": 0, "total": len(cells),
                "sessions_total": data.get("sessions_total")}

    start, end = all_epochs[0], all_epochs[-1]
    n = 48
    span = max(1e-6, end - start)
    hist = [0] * n
    for e in obs_epochs:
        idx = min(n - 1, int((e - start) / span * n))
        hist[idx] += 1
    activity = [{"i": i, "count": hist[i]} for i in range(n)]

    return {
        "start": datetime.fromtimestamp(start, tz=timezone.utc).isoformat(),
        "end": datetime.fromtimestamp(end, tz=timezone.utc).isoformat(),
        "start_epoch": start, "end_epoch": end,
        "cells": cells, "activity": activity, "buckets": n,
        "total": len(cells), "sessions_total": data.get("sessions_total"),
    }


# ---------------- Community / crowdsourced merged map ----------------
async def community_map(db) -> dict:
    """Aggregate ALL cells across ALL sessions into one crowdsourced base with a
    reliability score derived from cross-session confirmation, observation
    volume, distinct positions, localization confidence and persistence."""
    cells = await db.cells.find({}, {"_id": 0}).sort("last_seen", -1).to_list(5000)
    sessions_total = await db.sessions.count_documents({})

    op_counts = Counter()
    out = []
    positioned = 0
    for c in cells:
        sids = c.get("session_ids", []) or []
        n_sessions = len(sids)
        n_obs = c.get("observation_count", 0) or 0
        ps = c.get("point_stats") or {}
        positions = [(v.get("lat"), v.get("lon")) for v in ps.values() if v.get("lat") is not None]
        n_pos = len(positions)
        conf = c.get("confidence") or 0

        lat, lon = c.get("est_lat"), c.get("est_lon")
        if lat is None and positions:
            lat = sum(p[0] for p in positions) / n_pos
            lon = sum(p[1] for p in positions) / n_pos

        fe, le = _to_epoch(c.get("first_seen")), _to_epoch(c.get("last_seen"))
        span_days = ((le - fe) / 86400) if (fe and le) else 0

        rel = 0.0
        rel += min(35, math.log2(1 + n_obs) * 9)          # observation volume
        rel += min(30, max(0, n_sessions - 1) * 20 + (10 if n_sessions >= 1 else 0))  # cross-session
        rel += min(20, n_pos * 7)                          # distinct positions
        rel += min(15, conf * 15)                          # localization confidence
        rel += min(10, span_days * 2)                      # persistence over time
        rel = round(min(100, rel))

        op_counts[c["operator"]] += 1
        if lat is not None:
            positioned += 1

        out.append({
            "cell_key": c["cell_key"], "operator": c["operator"], "cell_id": c["cell_id"],
            "lac": c["lac"], "arfcn": c["arfcn"], "band": c.get("band"),
            "mcc": c.get("mcc"), "mnc": c.get("mnc"),
            "sessions": n_sessions, "observation_count": n_obs, "positions": n_pos,
            "confidence": conf, "avg_power": c.get("avg_power"), "max_power": c.get("max_power"),
            "first_seen": c.get("first_seen"), "last_seen": c.get("last_seen"),
            "reliability": rel, "lat": lat, "lon": lon,
        })

    out.sort(key=lambda x: -x["reliability"])
    return {
        "total_cells": len(out),
        "sessions_total": sessions_total,
        "positioned": positioned,
        "by_operator": [{"operator": k, "count": v} for k, v in op_counts.most_common()],
        "cells": out,
    }
