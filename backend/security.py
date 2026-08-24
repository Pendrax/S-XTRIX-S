"""Real-time BTS security: cross-check passively detected cells against the
official ANFR transmitter registry to surface unknown / suspicious base stations
(possible IMSI-catcher indicators). Purely defensive."""
import math
import time

R_TRUST_M = 1500      # a legit site of the operator within this radius => trusted
R_MAX_M = 6000        # search radius for the nearest official site

_stats_cache = {"t": 0, "data": None}


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


async def anfr_nearby(db, lat, lon, operator=None, max_m=R_MAX_M, limit=10):
    q = {"location": {"$near": {"$geometry": {"type": "Point", "coordinates": [lon, lat]},
                                "$maxDistance": max_m}}}
    if operator:
        q["operator"] = operator
    docs = await db.anfr_bts.find(q, {"_id": 0}).to_list(limit)
    for d in docs:
        d["distance_m"] = haversine(lat, lon, d["lat"], d["lon"])
        d.pop("location", None)
    return docs


async def anfr_stats(db):
    if _stats_cache["data"] and time.time() - _stats_cache["t"] < 600:
        return _stats_cache["data"]
    total = await db.anfr_bts.estimated_document_count()
    by_op = await db.anfr_bts.aggregate(
        [{"$group": {"_id": "$operator", "c": {"$sum": 1}}}, {"$sort": {"c": -1}}]).to_list(50)
    by_gen = await db.anfr_bts.aggregate(
        [{"$group": {"_id": "$generation", "c": {"$sum": 1}}}, {"$sort": {"c": -1}}]).to_list(20)
    data = {
        "total": total,
        "by_operator": [{"operator": x["_id"], "count": x["c"]} for x in by_op],
        "by_generation": [{"generation": x["_id"] or "?", "count": x["c"]} for x in by_gen],
        "source": "ANFR — installations radioélectriques (open data)",
    }
    _stats_cache.update({"t": time.time(), "data": data})
    return data


async def assess_cell(db, cell):
    lat, lon = cell.get("est_lat"), cell.get("est_lon")
    op = cell.get("operator")
    base = {"cell_key": cell["cell_key"], "operator": op, "cell_id": cell["cell_id"],
            "lac": cell["lac"], "arfcn": cell["arfcn"], "band": cell.get("band"),
            "avg_power": cell.get("avg_power"), "max_power": cell.get("max_power"),
            "status_radio": cell.get("status"), "confidence": cell.get("confidence"),
            "est_lat": lat, "est_lon": lon}
    if lat is None or lon is None:
        return {**base, "security": "indetermine", "score": None,
                "reasons": ["Position non estimée (observations insuffisantes)"], "nearest": None}

    sites = await anfr_nearby(db, lat, lon, operator=op, max_m=R_MAX_M, limit=5)
    nearest = sites[0] if sites else None
    score = 100
    reasons = []

    if not nearest:
        score -= 55
        reasons.append(f"Aucun site ANFR déclaré pour {op} dans un rayon de {R_MAX_M} m")
    else:
        d = nearest["distance_m"]
        if d <= R_TRUST_M:
            reasons.append(f"Site officiel {op} à {d:.0f} m ({nearest['system']}, {nearest.get('city','')})")
        else:
            score -= 35
            reasons.append(f"Site officiel {op} le plus proche à {d:.0f} m (> {R_TRUST_M} m)")

    if (cell.get("confidence") or 0) < 0.3:
        score -= 10
        reasons.append("Confiance de localisation faible")
    strong = (cell.get("max_power") or -120) > -55
    if strong and not (nearest and nearest["distance_m"] <= R_TRUST_M):
        score -= 15
        reasons.append("Signal fort sans site déclaré à proximité (indice IMSI-catcher)")

    score = max(0, min(100, score))
    security = "trusted" if score >= 75 else ("suspect" if score >= 45 else "rogue")
    n = None
    if nearest:
        n = {"distance_m": round(nearest["distance_m"]), "system": nearest["system"],
             "city": nearest.get("city", ""), "anfr_id": nearest.get("anfr_id", ""),
             "generation": nearest.get("generation", ""), "lat": nearest["lat"], "lon": nearest["lon"]}
    return {**base, "security": security, "score": score, "reasons": reasons, "nearest": n}


async def assess_session(db, cells):
    out = []
    for c in cells:
        out.append(await assess_cell(db, c))
    order = {"rogue": 0, "suspect": 1, "indetermine": 2, "trusted": 3}
    out.sort(key=lambda x: (order.get(x["security"], 9), x["score"] if x["score"] is not None else 999))
    counts = {"trusted": 0, "suspect": 0, "rogue": 0, "indetermine": 0}
    for a in out:
        counts[a["security"]] = counts.get(a["security"], 0) + 1
    return {"assessments": out, "counts": counts, "total": len(out)}
