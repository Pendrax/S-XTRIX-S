"""MSISDN → TMSI mapper (set-intersection paging attack) + live capture bridge.

Python port of axilirator/tmsi-sniffer's algorithm: record the set of TMSIs
paged during a window right after triggering a Paging Request for the victim
(silent SMS / short call), across several rounds; the victim's TMSI is the one
present in EVERY round (set intersection).

Wired to the REAL live paging feed (imsi_catcher, fed by capture.py /
si_decoder.decode_paging on GSMTAP UDP 4729): active rounds auto-capture paged
TMSIs, a live feed exposes identities with their serving-cell/operator context,
and a locked target TMSI is watched — an alert (station webhook) fires the
moment it is paged again. Live paging needs grgsm_livemon locally (gated in
cloud); the round/intersection/target logic is real and testable via /observe.
Nothing simulated.
"""
import asyncio
import time
from datetime import datetime, timezone


def _norm(v):
    return str(v).strip().lower().replace("0x", "")


class TmsiMapper:
    def __init__(self):
        self._rounds = []      # [{id,start,end,note,tmsis:[...]}]
        self._active = None    # {id,start,note}
        self._live = []        # [(norm_value, ts)] manual / bridge feed
        self._seq = 0
        self._target = None
        self._target_last_ts = 0
        self._alerts = []
        self._watch_task = None
        self._auto_goniometry = False

    # ---------------- live paging feed (from capture via imsi_catcher) ----------------
    def _catcher_items(self):
        try:
            import imsi_catcher
            return imsi_catcher.imsi_catcher.summary().get("items", [])
        except Exception:
            return []

    def live_feed(self, limit=120):
        items, known = [], set()
        for it in self._catcher_items():
            n = _norm(it.get("value"))
            items.append({"value": it.get("value"), "norm": n, "type": it.get("type"),
                          "last_ts": it.get("last_ts") or 0, "count": it.get("count"),
                          "operator": it.get("operator"), "lac": it.get("lac"),
                          "cid": it.get("cid"), "arfcn": it.get("arfcn"), "source": "capture"})
            if it.get("type") == "tmsi":
                known.add(n)
        for v, ts in reversed(self._live):
            n = _norm(v)
            if n not in known:
                items.append({"value": v, "norm": n, "type": "tmsi", "last_ts": ts,
                              "count": None, "operator": None, "lac": None, "cid": None,
                              "arfcn": None, "source": "manual"})
                known.add(n)
        items.sort(key=lambda x: -(x["last_ts"] or 0))
        return {"items": items[:limit], "count": len(items),
                "listening": len(self._catcher_items()) > 0}

    def _context(self, tmsi):
        n = _norm(tmsi)
        for it in self._catcher_items():
            if it.get("type") == "tmsi" and _norm(it.get("value")) == n:
                return {"operator": it.get("operator"), "lac": it.get("lac"),
                        "cid": it.get("cid"), "arfcn": it.get("arfcn"),
                        "count": it.get("count"), "last_ts": it.get("last_ts")}
        return None

    def observe(self, value, ts=None):
        v = _norm(value)
        if not v:
            return None
        self._live.append((v, ts or time.time()))
        if len(self._live) > 20000:
            self._live = self._live[-20000:]
        return {"tmsi": v}

    def _paged_between(self, start_ts, end_ts):
        out = set()
        for v, ts in self._live:
            if start_ts <= ts <= end_ts:
                out.add(v)
        for it in self._catcher_items():
            if it.get("type") == "tmsi":
                ts = it.get("last_ts") or 0
                if start_ts <= ts <= end_ts:
                    out.add(_norm(it.get("value")))
        return out

    # ---------------- rounds + intersection ----------------
    def start_round(self, note=""):
        if self._active:
            raise ValueError("Un tour est déjà en cours — arrêtez-le d'abord")
        self._seq += 1
        self._active = {"id": self._seq, "start": time.time(), "note": note or ""}
        return self.status()

    def stop_round(self):
        if not self._active:
            raise ValueError("Aucun tour en cours — démarrez-en un puis paginez la cible")
        end = time.time()
        tmsis = sorted(self._paged_between(self._active["start"], end))
        self._rounds.append({"id": self._active["id"], "start": self._active["start"],
                             "end": end, "note": self._active.get("note", ""), "tmsis": tmsis})
        self._active = None
        return self.status()

    def _intersection(self):
        sets = [set(r["tmsis"]) for r in self._rounds if r["tmsis"]]
        if len(sets) < 2:
            return []
        return sorted(set.intersection(*sets))

    def reset(self):
        self._rounds = []
        self._active = None
        return self.status()

    # ---------------- target watch + alert ----------------
    def set_target(self, tmsi):
        t = _norm(tmsi)
        if not t:
            raise ValueError("TMSI cible requise")
        self._target = t
        self._target_last_ts = self._latest_ts(t)
        self._alerts = []
        self._ensure_watcher()
        return self.status()

    def clear_target(self):
        self._target = None
        return self.status()

    async def set_config(self, payload):
        from db import db
        if "auto_goniometry" in payload:
            self._auto_goniometry = bool(payload["auto_goniometry"])
        await db.settings.update_one(
            {"key": "tmsi_mapper_config"},
            {"$set": {"key": "tmsi_mapper_config",
                      "value": {"auto_goniometry": self._auto_goniometry}}}, upsert=True)
        return self.status()

    async def load_config(self):
        from db import db
        doc = await db.settings.find_one({"key": "tmsi_mapper_config"})
        if doc and isinstance(doc.get("value"), dict):
            self._auto_goniometry = bool(doc["value"].get("auto_goniometry", False))

    def _latest_ts(self, tmsi):
        n = _norm(tmsi)
        best = 0
        for v, ts in self._live:
            if v == n:
                best = max(best, ts)
        ctx = self._context(n)
        if ctx and ctx.get("last_ts"):
            best = max(best, ctx["last_ts"])
        return best

    def _ensure_watcher(self):
        if self._watch_task and not self._watch_task.done():
            return
        try:
            self._watch_task = asyncio.get_running_loop().create_task(self._watch())
        except RuntimeError:
            self._watch_task = None

    async def _watch(self):
        while self._target:
            await asyncio.sleep(3)
            if not self._target:
                break
            ts = self._latest_ts(self._target)
            if ts > self._target_last_ts + 1e-6:
                self._target_last_ts = ts
                await self._fire_alert(ts)

    async def _fire_alert(self, ts):
        ctx = self._context(self._target) or {}
        rec = {"tmsi": self._target, "ts": ts,
               "iso": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
               "operator": ctx.get("operator"), "lac": ctx.get("lac"),
               "cid": ctx.get("cid"), "arfcn": ctx.get("arfcn")}
        if self._auto_goniometry:
            try:
                import ai_assistant
                g = await ai_assistant._start_goniometry({"cell_key": f"TMSI {self._target}"})
                rec["goniometry"] = g.get("fix")
                rec["gonio_msg"] = g.get("result")
            except Exception:
                pass
        self._alerts.insert(0, rec)
        self._alerts = self._alerts[:50]
        try:
            import station
            loc = ((f" · {ctx['operator']}" if ctx.get("operator") else "")
                   + (f" LAC {ctx.get('lac')}/CI {ctx.get('cid')}" if ctx.get("lac") else ""))
            await station.station._dispatch(
                "tmsi_target", "high", f"Cible TMSI {self._target} re-paginée{loc}", rec)
        except Exception:
            pass

    def status(self):
        if self._target:
            self._ensure_watcher()
        cand = self._intersection()
        return {
            "recording": self._active is not None,
            "active": self._active,
            "round_count": len(self._rounds),
            "rounds": [{"id": r["id"], "start": r["start"], "end": r["end"],
                        "note": r["note"], "count": len(r["tmsis"]),
                        "tmsis": r["tmsis"][:300]} for r in self._rounds],
            "candidates": cand, "candidate_count": len(cand),
            "candidate_contexts": {c: self._context(c) for c in cand},
            "live_buffer": len(self._live),
            "target": self._target,
            "target_context": self._context(self._target) if self._target else None,
            "target_alerts": self._alerts, "target_alert_count": len(self._alerts),
            "auto_goniometry": self._auto_goniometry,
            "watching": self._target is not None,
        }


tmsi_mapper = TmsiMapper()
