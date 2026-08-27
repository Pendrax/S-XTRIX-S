"""BTS Guardian — passive anti-clone / anti-spoof integrity monitor.

You mark legitimate cells as TRUSTED; the guardian freezes a fingerprint of each
one (CGI, ARFCN, SI hash, neighbour list, expected A5 cipher, power baseline).
It then compares live observations (db.cells, fed by real capture) against those
baselines and flags clone / spoof indicators:
  * the cell's CGI now transmitted on a different ARFCN,
  * the SI broadcast fingerprint changed,
  * the neighbour list emptied / altered,
  * a cipher downgrade (e.g. A5/3 → A5/0) — classic IMSI-catcher signature,
  * abnormal over-powering (a clone must out-power the real cell).
100% passive: it only observes and alerts, it never transmits. Findings feed the
"Menaces temps réel" dashboard. /observe upserts a real-format cell so the whole
chain is testable without hardware.
"""
import hashlib
import json
import time
from datetime import datetime, timezone

from db import db, now_iso

CIPHER_RANK = {"A5/0": 0, "A5/2": 1, "A5/1": 2, "A5/3": 3, "A5/4": 4}
POWER_OVERDRIVE_DB = 12.0


def _bc(cell):
    return cell.get("broadcast") or {}


def _cipher(cell):
    return (_bc(cell).get("cell_options_bcch") or {}).get("ciphering")


def _cro(cell):
    return (_bc(cell).get("cell_selection_parameters") or {}).get("cell_reselect_offset_db")


def _neighbors(cell):
    out = []
    for n in (_bc(cell).get("ba_list_neighbours") or []):
        a = n.get("arfcn") if isinstance(n, dict) else n
        if a is not None:
            try:
                out.append(int(a))
            except (TypeError, ValueError):
                pass
    return sorted(set(out))


def _t3212(cell):
    return (_bc(cell).get("control_channel_description") or {}).get("t3212_s")


def _cell_barred(cell):
    return (_bc(cell).get("rach_control_parameters") or {}).get("cell_barred")


def _gprs(cell):
    return (_bc(cell).get("gprs_indicator") or {}).get("supported")


def _si_hash(cell):
    canon = {"neighbors": _neighbors(cell), "cipher": _cipher(cell), "cro": _cro(cell),
             "t3212": _t3212(cell), "cell_barred": _cell_barred(cell), "gprs": _gprs(cell)}
    raw = json.dumps(canon, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _fingerprint(cell):
    return {
        "cell_key": cell.get("cell_key"), "operator": cell.get("operator"),
        "mcc": cell.get("mcc"), "mnc": cell.get("mnc"),
        "lac": cell.get("lac"), "cell_id": cell.get("cell_id"),
        "arfcn": cell.get("arfcn"), "frequency_mhz": cell.get("frequency_mhz"),
        "cipher": _cipher(cell), "cro": _cro(cell), "neighbors": _neighbors(cell),
        "t3212_s": _t3212(cell), "cell_barred": _cell_barred(cell), "gprs": _gprs(cell),
        "avg_power": cell.get("avg_power"), "si_hash": _si_hash(cell),
        "est_lat": cell.get("est_lat"), "est_lon": cell.get("est_lon"),
    }


async def trust(cell_key):
    cell = await db.cells.find_one({"cell_key": cell_key}, {"_id": 0})
    if not cell:
        raise ValueError(f"Cellule inconnue : {cell_key} (aucune observation réelle)")
    fp = _fingerprint(cell)
    await db.bts_trusted.update_one(
        {"cell_key": cell_key},
        {"$set": {"cell_key": cell_key, "fingerprint": fp, "trusted_at": now_iso()}},
        upsert=True)
    return {"trusted": True, "cell_key": cell_key, "fingerprint": fp}


async def untrust(cell_key):
    await db.bts_trusted.delete_one({"cell_key": cell_key})
    return {"untrusted": True, "cell_key": cell_key}


async def list_trusted():
    docs = await db.bts_trusted.find({}, {"_id": 0}).to_list(500)
    return {"trusted": docs, "count": len(docs)}


def _evaluate_one(fp, cell):
    indicators = []
    score = 0
    cur_arfcn = cell.get("arfcn")
    if fp.get("arfcn") is not None and cur_arfcn is not None and cur_arfcn != fp["arfcn"]:
        indicators.append({"code": "arfcn_mismatch", "severity": "critical",
                           "label": f"CGI déplacé sur un autre ARFCN ({fp['arfcn']} → {cur_arfcn})"})
        score += 40
    cur_cipher = _cipher(cell)
    tr_cipher = fp.get("cipher")
    if tr_cipher in CIPHER_RANK and cur_cipher in CIPHER_RANK \
            and CIPHER_RANK[cur_cipher] < CIPHER_RANK[tr_cipher]:
        crit = cur_cipher == "A5/0"
        indicators.append({"code": "cipher_downgrade", "severity": "critical" if crit else "high",
                           "label": f"Downgrade chiffrement {tr_cipher} → {cur_cipher}"})
        score += 50 if crit else 30
    if fp.get("si_hash") and _si_hash(cell) != fp["si_hash"]:
        indicators.append({"code": "si_hash_changed", "severity": "high",
                           "label": "Empreinte SI (voisins / paramètres) modifiée"})
        score += 25
    tr_nb = set(fp.get("neighbors") or [])
    cur_nb = set(_neighbors(cell))
    if tr_nb and not cur_nb:
        indicators.append({"code": "neighbors_emptied", "severity": "high",
                           "label": "Liste de voisins vidée (signature IMSI-catcher)"})
        score += 20
    elif tr_nb and cur_nb != tr_nb:
        indicators.append({"code": "neighbors_changed", "severity": "warning",
                           "label": "Liste de voisins modifiée"})
        score += 10
    tr_pw, cur_pw = fp.get("avg_power"), cell.get("avg_power")
    if tr_pw is not None and cur_pw is not None and (cur_pw - tr_pw) >= POWER_OVERDRIVE_DB:
        indicators.append({"code": "over_powering", "severity": "warning",
                           "label": f"Sur-puissance anormale ({tr_pw:.0f} → {cur_pw:.0f} dBm)"})
        score += 15
    verdict = "clone" if score >= 50 else "suspect" if score >= 25 else "ok"
    return verdict, score, indicators


async def evaluate():
    trusted = await db.bts_trusted.find({}, {"_id": 0}).to_list(500)
    findings = []
    counts = {"ok": 0, "suspect": 0, "clone": 0, "offline": 0}
    for t in trusted:
        ck = t["cell_key"]
        fp = t["fingerprint"]
        cur = await db.cells.find_one({"cell_key": ck}, {"_id": 0})
        if not cur:
            counts["offline"] += 1
            findings.append({"cell_key": ck, "operator": fp.get("operator"),
                             "cell_id": fp.get("cell_id"), "lac": fp.get("lac"),
                             "verdict": "offline", "score": 0, "indicators": [],
                             "trusted_arfcn": fp.get("arfcn"), "current_arfcn": None,
                             "trusted_cipher": fp.get("cipher"), "current_cipher": None,
                             "lat": fp.get("est_lat"), "lon": fp.get("est_lon"),
                             "trusted_at": t.get("trusted_at"), "last_seen": None})
            continue
        verdict, score, inds = _evaluate_one(fp, cur)
        counts[verdict] = counts.get(verdict, 0) + 1
        findings.append({
            "cell_key": ck, "operator": fp.get("operator") or cur.get("operator"),
            "cell_id": fp.get("cell_id"), "lac": fp.get("lac"),
            "verdict": verdict, "score": score, "indicators": inds,
            "trusted_arfcn": fp.get("arfcn"), "current_arfcn": cur.get("arfcn"),
            "trusted_cipher": fp.get("cipher"), "current_cipher": _cipher(cur),
            "lat": cur.get("est_lat") or fp.get("est_lat"),
            "lon": cur.get("est_lon") or fp.get("est_lon"),
            "trusted_at": t.get("trusted_at"), "last_seen": cur.get("last_seen")})
    findings.sort(key=lambda f: -f["score"])
    return {"findings": findings, "counts": counts, "trusted": len(trusted),
            "generated_at": datetime.now(timezone.utc).isoformat()}


async def guardian_threats():
    """Clone/suspect findings as normalized threat items for the live dashboard."""
    ev = await evaluate()
    out = []
    for f in ev["findings"]:
        if f["verdict"] not in ("clone", "suspect"):
            continue
        sev = "critical" if f["verdict"] == "clone" else "high"
        detail = ", ".join(i["label"] for i in f.get("indicators", [])[:3]) or "intégrité cellule"
        out.append({"id": f"guardian:{f['cell_key']}", "source": "bts_guardian",
                    "kind": "Clone / usurpation BTS", "severity": sev, "score": f["score"],
                    "label": f"{f.get('operator') or '?'} · CID {f.get('cell_id')}",
                    "detail": detail, "lat": f.get("lat"), "lon": f.get("lon"),
                    "cell_key": f["cell_key"], "ts": time.time(), "iso": f.get("last_seen"),
                    "meta": {"verdict": f["verdict"]}})
    return out


async def status():
    ev = await evaluate()
    return {"trusted": ev["trusted"], "counts": ev["counts"],
            "clones": ev["counts"].get("clone", 0), "suspects": ev["counts"].get("suspect", 0)}


async def observe(cell):
    """Upsert a real-format cell observation into db.cells (external feed / tests)."""
    from scan_engine import cell_key as mk
    from gsm_decoder import real_broadcast
    for k in ("mcc", "mnc", "lac", "cell_id", "arfcn"):
        if cell.get(k) is None:
            raise ValueError(f"champ requis manquant : {k}")
    ck = cell.get("cell_key") or mk(cell["mcc"], cell["mnc"], cell["lac"], cell["cell_id"])
    bc = cell.get("broadcast")
    if bc is None:
        bc = real_broadcast(cell.get("neighbors"), cell.get("ciphering"),
                            cell.get("cro"), si=cell.get("si"))
    doc = {"cell_key": ck, "mcc": cell["mcc"], "mnc": cell["mnc"], "lac": cell["lac"],
           "cell_id": cell["cell_id"], "arfcn": cell["arfcn"],
           "frequency_mhz": cell.get("frequency_mhz"), "operator": cell.get("operator", ""),
           "band": cell.get("band", ""), "broadcast": bc, "avg_power": cell.get("avg_power"),
           "est_lat": cell.get("est_lat"), "est_lon": cell.get("est_lon"),
           "status": "active", "last_seen": now_iso(),
           "session_ids": cell.get("session_ids") or ["guardian"]}
    await db.cells.update_one({"cell_key": ck}, {"$set": doc, "$inc": {"observation_count": 1}},
                              upsert=True)
    return {"observed": True, "cell_key": ck, "arfcn": cell["arfcn"]}


async def clear_observed():
    """Remove guardian-fed test cells only (session_ids == ['guardian'])."""
    r = await db.cells.delete_many({"session_ids": ["guardian"]})
    return {"deleted": r.deleted_count}
