"""IMSI / TMSI catcher — real subscriber identities paged on the CCCH.

A native, Wireshark-free port of TheEyeOfCyber/95M730c: it reads the Mobile
Identity carried by the real GSM **Paging Request** messages (already decoded
from the GSMTAP stream on UDP 4729 by `capture.py` / `si_decoder.decode_paging`)
and keeps a live table of the IMSI / TMSI / LAC / CI / MCC / MNC seen around
the receiver, pairing each identity with the serving cell from the SI cache.

Downlink signalling only — same scope as gr-gsm. No user-plane content, no
active interception. Nothing is fabricated: an identity appears only if the
network actually paged it.
"""
import time
from datetime import datetime, timezone

from db import db
from enrichment import operator_name


class ImsiCatcher:
    def __init__(self):
        self._by_value = {}     # identity value -> live record
        self._seq = 0
        self._total_paged = 0

    async def record(self, identity: dict, arfcn, si: dict, session_id=None):
        val = identity.get("value")
        typ = identity.get("type")
        if not val:
            return
        self._total_paged += 1
        si = si or {}
        mcc, mnc = si.get("mcc"), si.get("mnc")
        lac, cid = si.get("lac"), si.get("cid")
        plmn = si.get("plmn")
        operator = (operator_name(mcc, mnc)
                    if mcc is not None and mnc is not None else None)
        now = time.time()
        rec = self._by_value.get(val)
        if rec is None:
            self._seq += 1
            rec = self._by_value[val] = {"id": self._seq, "value": val,
                                         "type": typ, "first_ts": now, "count": 0}
        rec.update({"last_ts": now, "arfcn": arfcn, "count": rec["count"] + 1,
                    "mcc": mcc, "mnc": mnc, "lac": lac, "cid": cid,
                    "plmn": plmn, "operator": operator})
        if len(self._by_value) > 5000:                  # cap long local captures
            for k, _ in sorted(self._by_value.items(),
                               key=lambda kv: kv[1]["last_ts"])[:len(self._by_value) - 5000]:
                self._by_value.pop(k, None)
        try:
            iso = datetime.now(timezone.utc).isoformat()
            await db.imsi_observations.update_one(
                {"value": val, "session_id": session_id},
                {"$set": {"value": val, "type": typ, "session_id": session_id,
                          "arfcn": arfcn, "mcc": mcc, "mnc": mnc, "lac": lac,
                          "cid": cid, "plmn": plmn, "operator": operator,
                          "last_ts": now, "last_iso": iso},
                 "$inc": {"count": 1},
                 "$setOnInsert": {"first_ts": now, "first_iso": iso}},
                upsert=True)
        except Exception:
            pass

    def summary(self):
        items = sorted(self._by_value.values(), key=lambda r: -r["last_ts"])
        return {"items": items[:1000],
                "listening": True,
                "stats": {"total": len(items),
                          "imsi": sum(1 for r in items if r["type"] == "imsi"),
                          "tmsi": sum(1 for r in items if r["type"] == "tmsi"),
                          "paged": self._total_paged}}

    def clear(self):
        self._by_value.clear()
        self._seq = 0
        self._total_paged = 0


imsi_catcher = ImsiCatcher()
