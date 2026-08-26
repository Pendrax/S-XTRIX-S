"""Station 24/7 — autonomous monitoring loop + external webhook alerts.

Keeps a monitoring session alive (a watchdog restarts the automatic ARFCN sweep
if it stops) and POSTs an alert to a user-provided **webhook URL** on:

  - 🔴 cipher downgrade to A5/0 (IMSI-catcher signature)
  - 📟 paging flood
  - 🕵️ a newly captured IMSI (full identity, not a bare TMSI)

Webhook only — no third-party keys. Everything is real: hardware features stay
gated (the sweep won't start in the cloud) but the config, the loop and the
webhook delivery are fully functional and testable.
"""
import asyncio
import time
from datetime import datetime, timezone

import httpx

from db import db
from models import Session
from version import APP_VERSION

TICK_S = 10.0
DEFAULT = {
    "enabled": False,
    "webhook_url": "",
    "events": {"a50": True, "paging": True, "imsi": True},
    "sweep_watchdog": True,
    "sweep_source": "band",
    "sweep_band": "GSM900",
    "dwell_s": 20,
    "rtl433_watchdog": False,
    "rtl433_bands": [433.92, 868.3, 915.0],
    "rtl433_period_s": 180,
    "session_id": None,
}


def _blocked(url: str) -> bool:
    # Block only the cloud metadata endpoint; LAN webhook servers are allowed
    # on purpose (this is a local tool the operator points at their own sink).
    return "169.254.169.254" in url


class StationManager:
    def __init__(self):
        self._cfg = dict(DEFAULT)
        self._task = None
        self._seen_alerts = set()
        self._seen_imsi = set()
        self._deliveries = []
        self._sent = 0
        self._last_tick = None
        self._last_error = None
        self._loaded = False
        self._seen_sensors = set()
        self._rtl_tick = 0

    # ---------- config persistence ----------
    async def _load(self):
        if self._loaded:
            return
        doc = await db.settings.find_one({"key": "station_config"})
        if doc and isinstance(doc.get("value"), dict):
            v = doc["value"]
            self._cfg = {**DEFAULT, **v,
                         "events": {**DEFAULT["events"], **(v.get("events") or {})}}
        self._loaded = True

    async def _save(self):
        await db.settings.update_one(
            {"key": "station_config"},
            {"$set": {"key": "station_config", "value": self._cfg}}, upsert=True)

    async def set_config(self, payload: dict):
        await self._load()
        if "webhook_url" in payload:
            url = (payload.get("webhook_url") or "").strip()
            if url:
                if not url.startswith(("http://", "https://")):
                    raise ValueError("URL de webhook invalide (http:// ou https:// requis)")
                if _blocked(url):
                    raise ValueError("Hôte interdit (endpoint de métadonnées cloud)")
            self._cfg["webhook_url"] = url
        if isinstance(payload.get("events"), dict):
            self._cfg["events"] = {**self._cfg["events"], **payload["events"]}
        for k in ("sweep_watchdog", "sweep_source", "sweep_band", "dwell_s",
                  "rtl433_watchdog", "rtl433_bands", "rtl433_period_s"):
            if k in payload:
                self._cfg[k] = payload[k]
        if "enabled" in payload:
            self._cfg["enabled"] = bool(payload["enabled"])
        await self._save()
        if self._cfg["enabled"]:
            self._baseline()
            self._ensure_loop()
        else:
            await self._stop_owned_sweep()
        return await self.status()

    def _baseline(self):
        """Snapshot current events so enabling doesn't replay history."""
        try:
            from capture import capture
            import imsi_catcher
            self._seen_alerts = {a["id"] for a in capture.alerts()["alerts"]}
            self._seen_imsi = {i["value"] for i in imsi_catcher.imsi_catcher.summary()["items"]
                               if i["type"] == "imsi"}
        except Exception:
            pass

    def _ensure_loop(self):
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def status(self):
        await self._load()
        sweep_running = False
        listening = False
        try:
            from sweeper import sweeper
            sweep_running = sweeper.status().get("running", False)
        except Exception:
            pass
        try:
            from capture import capture
            listening = capture.frames().get("listening", False)
        except Exception:
            pass
        return {**self._cfg,
                "running": self._task is not None and not self._task.done(),
                "last_tick": self._last_tick, "alerts_sent": self._sent,
                "last_error": self._last_error, "deliveries": self._deliveries[-30:],
                "sweep_running": sweep_running, "capture_listening": listening,
                "sweep_bands": ["GSM900", "EGSM900", "DCS1800", "GSM850"]}

    # ---------- sweep watchdog ----------
    async def _ensure_session(self):
        sid = self._cfg.get("session_id")
        if sid and await db.sessions.find_one({"id": sid}):
            return sid
        s = Session(name="Station 24/7")
        await db.sessions.insert_one(s.model_dump())
        self._cfg["session_id"] = s.id
        await self._save()
        return s.id

    async def _watchdog_sweep(self):
        if not self._cfg.get("sweep_watchdog"):
            return
        from sweeper import sweeper
        from scan_engine import DEVICE_HOLDERS
        if sweeper.status().get("running"):
            return
        if DEVICE_HOLDERS - {"sweep"}:      # another hardware user holds the key
            return
        sid = await self._ensure_session()
        try:
            await sweeper.start(sid, source=self._cfg.get("sweep_source", "band"),
                                band=self._cfg.get("sweep_band", "GSM900"),
                                dwell_s=int(self._cfg.get("dwell_s", 20)),
                                mode="loop", sdcch_auto=True)
            self._last_error = None
        except Exception as e:
            self._last_error = f"sweep: {e}"

    async def _stop_owned_sweep(self):
        try:
            from sweeper import sweeper
            st = sweeper.status()
            if st.get("running") and st.get("session_id") == self._cfg.get("session_id"):
                await sweeper.stop()
        except Exception:
            pass

    # ---------- event polling ----------
    async def _poll_events(self):
        from capture import capture
        import imsi_catcher
        ev = self._cfg["events"]
        for a in capture.alerts()["alerts"]:
            if a["id"] in self._seen_alerts:
                continue
            self._seen_alerts.add(a["id"])
            if a.get("kind") == "paging" and ev.get("paging"):
                await self._emit("paging_flood", "warning",
                    f"Paging flood ARFCN {a.get('arfcn')} : {a.get('rate_per_min')}/min", a)
            elif a.get("ciphering") == "A5/0" and ev.get("a50"):
                dg = a.get("downgrade")
                msg = (f"BASCULE EN CLAIR {a.get('prev')} → A5/0 sur ARFCN {a.get('arfcn')}" if dg
                       else f"Trafic non chiffré A5/0 sur ARFCN {a.get('arfcn')}")
                await self._emit("a5_0", "critical", msg, a)
        if ev.get("imsi"):
            for i in imsi_catcher.imsi_catcher.summary()["items"]:
                if i["type"] != "imsi" or i["value"] in self._seen_imsi:
                    continue
                self._seen_imsi.add(i["value"])
                await self._emit("new_imsi", "warning",
                    f"Nouvelle IMSI captée : {i['value']}"
                    + (f" ({i.get('operator')})" if i.get("operator") else ""), i)

    async def _emit(self, etype, severity, message, data, webhook=True):
        """Persist an event to the journal and optionally push it to the webhook."""
        try:
            await db.station_events.insert_one({
                "ts": time.time(), "iso": datetime.now(timezone.utc).isoformat(),
                "type": etype, "severity": severity, "message": message,
                "data": data, "session_id": self._cfg.get("session_id")})
        except Exception:
            pass
        if webhook and self._cfg.get("webhook_url"):
            return await self._dispatch(etype, severity, message, data)
        return None

    async def events(self, limit=200):
        try:
            docs = await db.station_events.find({}, {"_id": 0}).sort("ts", -1).to_list(limit)
        except Exception:
            docs = []
        return {"events": docs, "count": len(docs)}

    async def _watchdog_rtl433(self):
        if not self._cfg.get("rtl433_watchdog"):
            return
        self._rtl_tick += 1
        period = max(1, int(float(self._cfg.get("rtl433_period_s", 180)) / TICK_S))
        if self._rtl_tick % period != 0:
            return
        import rf_detector
        await self._stop_owned_sweep()      # free the key (sweep resumes next tick)
        for f in (self._cfg.get("rtl433_bands") or []):
            try:
                res = await rf_detector.rtl433_scan(f, duration_s=6)
            except Exception as e:
                self._last_error = f"rtl433: {e}"
                continue
            for evd in res.get("events", []):
                key = f"{evd.get('model')}/{evd.get('id')}/{round(float(f), 1)}"
                if key in self._seen_sensors:
                    continue
                self._seen_sensors.add(key)
                keep = {k: evd[k] for k in ("model", "id", "channel", "temperature_C",
                        "humidity", "battery_ok", "button") if k in evd}
                await self._emit("rf_sensor", "info",
                    f"Capteur {evd.get('model') or 'inconnu'} @ {f} MHz"
                    + (f" · id {evd.get('id')}" if evd.get("id") is not None else ""),
                    {"freq_mhz": f, **keep}, webhook=False)

    async def _dispatch(self, etype, severity, message, data):
        url = self._cfg.get("webhook_url")
        payload = {"type": etype, "severity": severity, "message": message, "data": data,
                   "station": "S XTRIX S PASSIF", "app_version": APP_VERSION,
                   "ts": time.time(), "iso": datetime.now(timezone.utc).isoformat()}
        rec = {"ts": time.time(), "type": etype, "message": message,
               "ok": False, "status": None, "error": None}
        if not url:
            rec["error"] = "aucune URL de webhook configurée"
        else:
            try:
                async with httpx.AsyncClient(timeout=10) as cli:
                    r = await cli.post(url, json=payload)
                    rec["status"] = r.status_code
                    rec["ok"] = r.is_success
            except Exception as e:
                rec["error"] = str(e)[:200]
        if rec["ok"]:
            self._sent += 1
        self._deliveries.append(rec)
        self._deliveries = self._deliveries[-60:]
        return rec

    async def test(self):
        await self._load()
        return await self._dispatch("test", "info",
            "Test de webhook depuis S XTRIX S PASSIF",
            {"note": "Si vous recevez ceci, le webhook fonctionne."})

    # ---------- loop ----------
    async def _run(self):
        while self._cfg.get("enabled"):
            self._last_tick = time.time()
            try:
                await self._watchdog_sweep()
                await self._poll_events()
                await self._watchdog_rtl433()
            except Exception as e:
                self._last_error = str(e)
            await asyncio.sleep(TICK_S)

    async def resume_on_startup(self):
        await self._load()
        if self._cfg.get("enabled"):
            self._baseline()
            self._ensure_loop()


station = StationManager()
