"""Rogue BTS / IMSI-catcher threat detector.

Combines multiple PASSIVE indicators (broadcast metadata + signal + temporal
behaviour) into a weighted threat score and level per detected cell, with
detailed per-indicator evidence and correlation grouping (per session and
across the whole campaign / all sessions).

All indicators derive from openly broadcast / observed information — no
interception, NO fabricated data and NO external registry. Scoring relies
solely on the internal coherence of the cells detected by the user's own
scans (RTL-SDR / S XTRIX). When a broadcast field was not observed the matching
indicator stays "non observé" rather than inventing a value.
"""
import math
from collections import Counter, defaultdict


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


LEVELS = [(65, "critique"), (45, "eleve"), (25, "moyen"), (1, "faible")]


def level_from(score: int) -> str:
    for thr, name in LEVELS:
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


def _assess_cell(c: dict, op_lac, op_count, ev_by_cell) -> dict:
    """Score a single cell from REAL observed indicators only. No data
    fabrication, no external registry: relies solely on internal cell coherence."""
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
    add("no_encryption", "Chiffrement désactivé (A5/0)", "critical", 30, no_enc,
        (f"Chiffrement observé sur BCCH : {ciph}" if ciph else "Chiffrement non observé (SI3 indisponible)"))

    strong = (c.get("max_power") or -120) > -55
    add("strong_signal", "Signal anormalement fort", "warning", 22, strong,
        f"pic {c.get('max_power')} dBm (moy {c.get('avg_power')} dBm)")

    dom_lac, dom_n = (op_lac[op].most_common(1)[0] if op_lac[op] else (None, 0))
    lac_anom = (op_count[op] >= 4 and dom_lac is not None
                and dom_n / op_count[op] >= 0.4 and c["lac"] != dom_lac)
    add("lac_anomaly", "LAC incohérent avec le voisinage", "warning", 22, lac_anom,
        f"LAC {c['lac']} vs LAC dominant {dom_lac} pour {op}")

    forced = cro is not None and cro >= 20
    add("forced_reselection", "Réselection forcée (CRO élevé)", "warning", 20, forced,
        (f"Cell Reselect Offset = {cro} dB (attire les mobiles)" if cro is not None else "CRO non observé"))

    weak_nb = 0 < len(ba) < 2
    add("weak_neighbors", "Liste de voisinage anormalement courte", "warning", 15, weak_nb,
        (f"{len(ba)} ARFCN voisin(s) annoncé(s) (BA list)" if ba else "voisinage non observé"))

    types = ev_by_cell.get(c["cell_key"], set())
    flap = ("lost" in types and "reappear" in types)
    add("flapping", "Apparition/disparition suspecte", "info", 15, flap,
        ("événements : " + ", ".join(sorted(types))) if types else "aucun événement")

    add("cell_barred", "Cellule barrée (RACH)", "info", 10, barred, "RACH cell_barred = 1")

    lowc = (c.get("confidence") or 0) < 0.3
    add("low_confidence", "Localisation peu fiable", "info", 3, lowc,
        f"confiance estimation {int((c.get('confidence') or 0) * 100)}%")

    score = min(100, sum(i["weight"] for i in inds if i["triggered"]))
    level = level_from(score)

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

    threats = [_assess_cell(c, op_lac, op_count, ev_by_cell) for c in cells]
    threats.sort(key=lambda t: -t["score"])
    counts = Counter(t["level"] for t in threats)
    return {
        "threats": threats,
        "counts": {k: counts.get(k, 0) for k in ["critique", "eleve", "moyen", "faible", "aucun"]},
        "total": len(threats),
        "correlations": _correlate(threats),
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

    threats = []
    for c in cells:
        t = _assess_cell(c, op_lac, op_count, ev_by_cell)
        sids = c.get("session_ids", [])
        t["sessions"] = len(sids)
        t["session_ids"] = sids
        spread, positions = _position_spread(c.get("point_stats") or {})
        t["position_spread_m"] = round(spread)
        t["positions"] = positions
        t["mobile"] = spread > 500 and t["level"] != "aucun"
        threats.append(t)

    threats.sort(key=lambda t: (-t["score"], -t["sessions"]))
    counts = Counter(t["level"] for t in threats)

    persistent = sorted([t for t in threats if t["sessions"] >= 2 and t["level"] != "aucun"],
                        key=lambda t: (-t["sessions"], -t["score"]))
    mobile = sorted([t for t in threats if t["mobile"]], key=lambda t: -t["position_spread_m"])

    sessions = await db.sessions.find({}, {"_id": 0, "id": 1, "name": 1, "created_at": 1}) \
        .sort("created_at", -1).to_list(500)

    corr = _correlate(threats)
    corr["persistent"] = persistent[:100]
    corr["mobile"] = mobile[:100]
    corr["note"] = ("Corrélation de campagne : persistance temporelle (cellule vue dans plusieurs "
                    "sessions), IMSI-catcher mobile (même cellule à des positions distantes > 500 m), "
                    "LAC partagé et proximité géographique.")
    return {
        "threats": threats,
        "counts": {k: counts.get(k, 0) for k in ["critique", "eleve", "moyen", "faible", "aucun"]},
        "total": len(threats),
        "sessions_total": len(sessions),
        "sessions": sessions,
        "correlations": corr,
    }


def _correlate(threats) -> dict:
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
            if haversine(a["est_lat"], a["est_lon"], b["est_lat"], b["est_lon"]) < 400:
                cluster.append(b["cell_key"])
                used.add(b["cell_key"])
        if len(cluster) > 1:
            used.add(a["cell_key"])
            spatial.append({"cell_keys": cluster})
    return {"by_lac": by_lac, "spatial": spatial,
            "note": "Corrélations de base (LAC partagé, proximité < 400 m)."}
