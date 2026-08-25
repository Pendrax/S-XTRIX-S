"""Cipher history per cell — a timeline of the A5 encryption really observed.

Every time the ciphering announced by a cell changes (from the Cipher Mode
Command decoded on SDCCH, the only real source of A5), an event is stored. This
lets the UI draw a per-cell timeline (« frise ») and, above all, flag a
**downgrade** — a cell that was encrypted (A5/1-3) suddenly falling back to
A5/0 (clear traffic), the classic IMSI-catcher signature.

Only real observed values are stored; nothing is fabricated.
"""
import uuid
from datetime import datetime, timezone

from db import db

# Lower rank = weaker. A downgrade is any move to a strictly lower rank
# (A5/0 = no encryption at all = worst).
_RANK = {"A5/0": 0, "A5/1": 1, "A5/2": 2, "A5/3": 3,
         "A5/4": 4, "A5/5": 5, "A5/6": 6, "A5/7": 7}


def _rank(cipher) -> int:
    return _RANK.get(str(cipher or ""), 1)


def group_key(cell_key, arfcn) -> str:
    return cell_key if cell_key else f"arfcn:{arfcn}"


async def record(session_id, cell_key, arfcn, plmn, cid, ciphering,
                 prev=None, freq_mhz=None, operator=None):
    """Persist one cipher observation for a cell (called on every change)."""
    if not ciphering:
        return
    key = group_key(cell_key, arfcn)
    downgrade = bool(prev) and _rank(ciphering) < _rank(prev)
    doc = {
        "id": str(uuid.uuid4()),
        "key": key,
        "session_id": session_id,
        "cell_key": cell_key or None,
        "arfcn": arfcn,
        "plmn": plmn,
        "cid": cid,
        "operator": operator,
        "freq_mhz": freq_mhz,
        "ciphering": ciphering,
        "prev": prev,
        "downgrade": downgrade,
        "a5_zero": ciphering == "A5/0",
        "ts": datetime.now(timezone.utc).timestamp(),
        "iso": datetime.now(timezone.utc).isoformat(),
    }
    await db.cipher_events.insert_one(doc)
    return doc


async def timeline(session_id=None, limit=4000):
    """Aggregate cipher events into per-cell timelines, worst cases first."""
    q = {"session_id": session_id} if session_id else {}
    events = await db.cipher_events.find(q, {"_id": 0}).sort("ts", 1).to_list(limit)
    cells = {}
    for ev in events:
        k = ev["key"]
        c = cells.get(k)
        if c is None:
            c = cells[k] = {
                "key": k, "cell_key": ev.get("cell_key"), "arfcn": ev.get("arfcn"),
                "plmn": ev.get("plmn"), "cid": ev.get("cid"),
                "operator": ev.get("operator"), "freq_mhz": ev.get("freq_mhz"),
                "entries": [], "ciphers": [], "downgraded": False, "ever_a50": False,
                "first_ts": ev["ts"], "last_ts": ev["ts"], "current": None,
            }
        # keep meta fresh when a later event carries it
        for f in ("cell_key", "plmn", "cid", "operator", "freq_mhz", "arfcn"):
            if ev.get(f) is not None:
                c[f] = ev[f]
        c["entries"].append({"ts": ev["ts"], "iso": ev.get("iso"),
                             "ciphering": ev["ciphering"], "prev": ev.get("prev"),
                             "downgrade": ev.get("downgrade", False)})
        if ev["ciphering"] not in c["ciphers"]:
            c["ciphers"].append(ev["ciphering"])
        c["downgraded"] = c["downgraded"] or ev.get("downgrade", False)
        c["ever_a50"] = c["ever_a50"] or ev.get("a5_zero", False)
        c["last_ts"] = ev["ts"]
        c["current"] = ev["ciphering"]

    out = list(cells.values())
    for c in out:
        c["changes"] = len(c["entries"])
        c["entries"] = c["entries"][-60:]  # cap the drawn timeline
    out.sort(key=lambda c: (not c["downgraded"], not c["ever_a50"], -c["last_ts"]))
    stats = {
        "cells": len(out),
        "downgraded": sum(1 for c in out if c["downgraded"]),
        "a50": sum(1 for c in out if c["current"] == "A5/0"),
        "encrypted": sum(1 for c in out if c["current"] and c["current"] != "A5/0"),
        "events": len(events),
    }
    return {"cells": out, "stats": stats}


async def clear(session_id=None):
    q = {"session_id": session_id} if session_id else {}
    r = await db.cipher_events.delete_many(q)
    return {"deleted": r.deleted_count}
