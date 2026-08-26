"""Live GSMTAP frame capture + real-time cell ingestion.

Listens on UDP 127.0.0.1:4729 — where `grgsm_livemon` streams the demodulated
GSMTAP signalling — decodes each frame with the existing GSMTAP dissector and
keeps a rolling in-memory buffer so the UI can display the live frame stream
directly (no external Wireshark required, works inside Docker).

When ingestion is enabled for a session, every System Information Type 3 frame
(the only one carrying LAI + Cell Identity) is turned into a REAL observation
(MCC/MNC/LAC/CID/ARFCN/frequency/signal read from the frame itself) and pushed
through the same pipeline as grgsm_scanner: cells, events, map, threats.

Broadcast / signalling only — same scope as gr-gsm. No user-plane content.
"""
import asyncio
import socket
import time
from collections import deque

from enrichment import operator_name
from gsm_decoder import decode_gsmtap

GSMTAP_PORT = 4729
_MAX = 3000
_INGEST_MIN_INTERVAL = 3.0  # seconds between two observations of the same cell


class _GsmtapProtocol(asyncio.DatagramProtocol):
    def __init__(self, sink):
        self._sink = sink

    def datagram_received(self, data, addr):
        self._sink(data)


class CaptureListener:
    def __init__(self):
        self._frames = deque(maxlen=_MAX)
        self._times = deque(maxlen=4000)
        self._seq = 0
        self._total = 0
        self._transport = None
        self._started_at = None
        self._ingest_session = None
        self._ingested = 0
        self._cells = set()
        self._last_ing = {}
        self._last_error = None
        self._si = {}
        self._alerts = deque(maxlen=25)
        self._cipher_frames = 0
        self._paging_alerted = {}
        self._tasks = set()

    def _spawn(self, coro):
        """Keep a strong reference: bare create_task() results can be GC'd."""
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---------- ingestion control ----------
    def set_ingest(self, session_id):
        self._ingest_session = session_id or None
        if not session_id:
            self._last_ing.clear()
        return self.ingest_state()

    def ingest_state(self) -> dict:
        return {"enabled": self._ingest_session is not None,
                "session_id": self._ingest_session,
                "ingested": self._ingested,
                "cells": len(self._cells),
                "last_error": self._last_error}

    def _rate(self, window: float) -> float:
        cutoff = time.time() - window
        n = sum(1 for t in self._times if t >= cutoff)
        return round(n / window, 1)

    # ---------- observed SI parameters, per ARFCN ----------
    def _update_si(self, d: dict, l3: dict):
        arfcn = d.get("arfcn")
        if arfcn is None:
            return
        e = self._si.setdefault(arfcn, {"arfcn": arfcn, "frames": 0, "si_seen": []})
        e["frames"] += 1
        e["last_seen"] = time.time()
        e["freq_mhz"] = d.get("freq_dl_mhz")
        sig = d.get("signal_dbm")
        if isinstance(sig, int) and -150 <= sig <= -1:
            e["max_dbm"] = max(sig, e.get("max_dbm", -999))
        mt = l3.get("message_type_code")
        name = l3.get("message_type")
        if name and name not in e["si_seen"] and mt in (0x19, 0x1a, 0x1b, 0x1c, 0x02, 0x03):
            e["si_seen"].append(name)

        ncd = l3.get("neighbour_cell_description")
        if ncd and ncd.get("arfcns"):
            key = "neighbours_ter" if mt == 0x03 else "neighbours_main"
            e[key] = ncd["arfcns"]
            e["neighbour_format"] = ncd.get("format")
            e["neighbours"] = sorted(set(e.get("neighbours_main", []) + e.get("neighbours_ter", [])))
        for k in ("control_channel_description", "cell_options_bcch",
                  "cell_selection_parameters", "rach_control_parameters", "gprs_indicator"):
            v = l3.get(k)
            if not v:
                continue
            merged = dict(e.get(k) or {})
            merged.update({kk: vv for kk, vv in v.items()
                           if vv is not None or kk not in merged})
            e[k] = merged
        if l3.get("cell_identity") is not None:
            e["cid"] = l3["cell_identity"]
        lai = l3.get("lai") or {}
        if lai.get("plmn"):
            e["plmn"] = lai["plmn"]
            e["mcc"], e["mnc"], e["lac"] = lai["mcc"], lai["mnc"], lai["lac"]
        if l3.get("ciphering"):
            self._cipher_frames += 1
            if e.get("ciphering") != l3["ciphering"]:
                prev = e.get("ciphering")
                e["ciphering"] = l3["ciphering"]
                self._spawn(self._store_cipher(e, prev))
                if l3["ciphering"] == "A5/0":
                    self._raise_a5_alert(e, prev)

    def _detect_paging(self, d: dict, l3: dict, lai: dict):
        """Count real Paging Request messages per cell and flag paging floods."""
        import paging as paging_mod
        if not paging_mod.paging.is_paging(l3.get("message_type_code"), l3.get("message_type")):
            return
        arfcn = d.get("arfcn")
        cid = l3.get("cell_identity")
        ck = (f"{lai['mcc']}-{lai['mnc']}-{lai['lac']}-{cid}"
              if lai and cid is not None else None)
        res = paging_mod.paging.record(arfcn, cell_key=ck, plmn=lai.get("plmn"), cid=cid)
        if res and res.get("flagged"):
            now = time.time()
            if now - self._paging_alerted.get(arfcn, 0.0) >= 60.0:
                self._paging_alerted[arfcn] = now
                self._raise_paging_alert(arfcn, res, lai, cid, ck)

    def _raise_paging_alert(self, arfcn, res, lai, cid, ck):
        alert = {"id": f"pg-{arfcn}-{int(time.time())}", "kind": "paging", "arfcn": arfcn,
                 "plmn": lai.get("plmn"), "cid": cid, "rate_per_min": res["rate_per_min"],
                 "ts": time.time()}
        self._alerts.append(alert)
        sid = self._ingest_session
        if sid:
            self._spawn(self._emit_paging_event(sid, arfcn, res, lai, cid, ck))

    async def _emit_paging_event(self, sid, arfcn, res, lai, cid, ck):
        try:
            from scan_engine import _emit_event
            msg = (f"Paging anormalement élevé sur ARFCN {arfcn} : {res['rate_per_min']}/min"
                   + (f" — {lai.get('plmn')} CID {cid}" if lai.get("plmn") else "")
                   + " (possible IMSI-catcher / StingRay)")
            await _emit_event(sid, "paging_flood", ck or "", "warning", msg,
                             {"arfcn": arfcn, "rate_per_min": res["rate_per_min"],
                              "source": "Paging Request (CCCH/PCH)"})
        except Exception as ex:
            self._last_error = str(ex)

    async def _store_identity(self, mid, arfcn, si):
        """Record an IMSI/TMSI paged on the CCCH (native 95M730c port)."""
        try:
            import imsi_catcher
            await imsi_catcher.imsi_catcher.record(mid, arfcn, si, self._ingest_session)
        except Exception as ex:
            self._last_error = str(ex)

    async def _store_cipher(self, e: dict, prev):
        """Log a cipher change for the per-cell timeline (downgrade tracking)."""
        try:
            import cipher_history
            from enrichment import operator_name
            from scan_engine import cell_key
            ck = ""
            if all(e.get(k) is not None for k in ("mcc", "mnc", "lac", "cid")):
                ck = cell_key(e["mcc"], e["mnc"], e["lac"], e["cid"])
            operator = (operator_name(e["mcc"], e["mnc"])
                        if e.get("mcc") is not None and e.get("mnc") is not None else None)
            await cipher_history.record(self._ingest_session, ck, e["arfcn"],
                                        e.get("plmn"), e.get("cid"), e["ciphering"],
                                        prev=prev, freq_mhz=e.get("freq_mhz"),
                                        operator=operator)
        except Exception as ex:
            self._last_error = str(ex)

    def _raise_a5_alert(self, e: dict, prev=None):
        """Trafic en clair (A5/0) réellement observé sur cet ARFCN.

        Un passage depuis un chiffrement actif (A5/1-3) vers A5/0 est une
        BASCULE — la signature classique d'un IMSI-catcher — signalée plus fort
        que l'observation d'un A5/0 déjà en place.
        """
        downgrade = bool(prev) and prev != "A5/0"
        alert = {"id": f"a5-{e['arfcn']}-{int(time.time())}", "arfcn": e["arfcn"],
                 "plmn": e.get("plmn"), "cid": e.get("cid"), "ciphering": "A5/0",
                 "prev": prev, "downgrade": downgrade,
                 "freq_mhz": e.get("freq_mhz"), "ts": time.time()}
        self._alerts.append(alert)
        sid = self._ingest_session
        if sid:
            self._spawn(self._emit_a5_event(sid, e, alert))

    async def _emit_a5_event(self, sid: str, e: dict, alert: dict):
        try:
            from scan_engine import _emit_event, cell_key
            ck = ""
            if all(e.get(k) is not None for k in ("mcc", "mnc", "lac", "cid")):
                ck = cell_key(e["mcc"], e["mnc"], e["lac"], e["cid"])
            if alert.get("downgrade"):
                msg = (f"BASCULE EN CLAIR ({alert['prev']} → A5/0) sur ARFCN {e['arfcn']}"
                       + (f" — {e.get('plmn')} CID {e.get('cid')}" if e.get("plmn") else ""))
            else:
                msg = (f"Trafic NON CHIFFRÉ (A5/0) observé sur ARFCN {e['arfcn']}"
                       + (f" — {e.get('plmn')} CID {e.get('cid')}" if e.get("plmn") else ""))
            await _emit_event(sid, "no_encryption", ck, "critical", msg,
                             {"arfcn": e["arfcn"], "ciphering": "A5/0",
                              "prev": alert.get("prev"), "downgrade": alert.get("downgrade"),
                              "source": "Cipher Mode Command (SDCCH)"})
        except Exception as ex:
            self._last_error = str(ex)

    def alerts(self) -> dict:
        return {"alerts": list(self._alerts), "cipher_frames": self._cipher_frames}

    def cipher_frames(self) -> int:
        return self._cipher_frames

    def si_snapshot(self) -> list:
        out = []
        for e in sorted(self._si.values(), key=lambda x: x["arfcn"]):
            cs = e.get("cell_selection_parameters") or {}
            rc = e.get("rach_control_parameters") or {}
            ccd = e.get("control_channel_description") or {}
            out.append({
                "arfcn": e["arfcn"], "freq_mhz": e.get("freq_mhz"),
                "plmn": e.get("plmn"), "cid": e.get("cid"),
                "frames": e["frames"], "last_seen": e.get("last_seen"),
                "si_seen": e.get("si_seen", []),
                "neighbours": e.get("neighbours", []),
                "neighbour_format": e.get("neighbour_format"),
                "ciphering": e.get("ciphering"),
                "max_dbm": e.get("max_dbm"),
                "cell_reselect_offset_db": cs.get("cell_reselect_offset_db"),
                "rxlev_access_min_dbm": cs.get("rxlev_access_min_dbm"),
                "cell_barred": rc.get("cell_barred"),
                "t3212_s": ccd.get("t3212_s"),
                "ccch_conf": ccd.get("ccch_conf_label"),
                "gprs": (e.get("gprs_indicator") or {}).get("supported"),
            })
        return out

    def arfcn_stats(self, arfcn) -> dict:
        """Live per-ARFCN counters (used by the automatic sweep)."""
        e = self._si.get(int(arfcn)) or {}
        cs = e.get("cell_selection_parameters") or {}
        return {"arfcn": int(arfcn), "frames": e.get("frames", 0),
                "plmn": e.get("plmn"), "cid": e.get("cid"), "lac": e.get("lac"),
                "neighbours": e.get("neighbours", []), "ciphering": e.get("ciphering"),
                "max_dbm": e.get("max_dbm"), "si_seen": e.get("si_seen", []),
                "cro": cs.get("cell_reselect_offset_db"), "last_seen": e.get("last_seen")}

    def _observed_si(self, arfcn) -> dict:
        e = self._si.get(arfcn) or {}
        return {k: e[k] for k in ("control_channel_description", "cell_options_bcch",
                                  "cell_selection_parameters", "rach_control_parameters",
                                  "gprs_indicator", "neighbour_format", "si_seen")
                if e.get(k)}

    # ---------- UDP sink ----------
    def _ingest(self, data: bytes):
        self._total += 1
        self._times.append(time.time())
        try:
            d = decode_gsmtap(data)
        except Exception:
            return
        self._seq += 1
        l3 = d.get("l3") or {}
        lai = l3.get("lai") or {}
        fn = d.get("frame_number")
        self._update_si(d, l3)
        self._detect_paging(d, l3, lai)
        mids = l3.get("mobile_identities")
        if mids:
            arfcn = d.get("arfcn")
            si = self._si.get(arfcn) or {}
            for mid in mids:
                self._spawn(self._store_identity(mid, arfcn, si))
        ncd = l3.get("neighbour_cell_description") or {}
        self._frames.append({
            "seq": self._seq,
            "ts": time.time(),
            "channel_type": d.get("channel_type"),
            "type": d.get("type"),
            "arfcn": d.get("arfcn"),
            "timeslot": d.get("timeslot"),
            "signal_dbm": d.get("signal_dbm"),
            "frame_nr": (fn.get("frame_number") if isinstance(fn, dict) else fn),
            "msg_type": l3.get("message_type"),
            "plmn": lai.get("plmn"),
            "cid": l3.get("cell_identity"),
            "neighbours": len(ncd.get("arfcns") or []) or None,
            "ciphering": l3.get("ciphering"),
            "payload_len": d.get("payload_len"),
            "payload_hex": (d.get("payload_hex") or "")[:48],
        })
        if self._ingest_session and lai and l3.get("cell_identity") is not None:
            self._spawn(self._store(d, l3, lai))

    async def _store(self, d: dict, l3: dict, lai: dict):
        sid = self._ingest_session
        if not sid:
            return
        ck = f"{lai['mcc']}-{lai['mnc']}-{lai['lac']}-{l3['cell_identity']}"
        now = time.time()
        if now - self._last_ing.get(ck, 0.0) < _INGEST_MIN_INTERVAL:
            return
        self._last_ing[ck] = now
        try:
            from scan_engine import ingest_observation, latest_point
            point = await latest_point(sid)
            arfcn = d["arfcn"]
            si = self._si.get(arfcn) or {}
            sig = d.get("signal_dbm")
            # GSMTAP signal level: 0 / implausible = "not reported" → stays null,
            # never fabricated (it would also skew the power-weighted estimate).
            power = float(sig) if isinstance(sig, int) and -150 <= sig <= -1 else None
            o = {
                "arfcn": arfcn, "mcc": lai["mcc"], "mnc": lai["mnc"],
                "lac": lai["lac"], "cell_id": l3["cell_identity"],
                "power_dbm": power,
                "frequency_mhz": d.get("freq_dl_mhz") or 0.0,
                "operator": operator_name(lai["mcc"], lai["mnc"]),
                "band": d.get("band") or "",
                "neighbors": si.get("neighbours") or [],
                "ciphering": si.get("ciphering"),
                "cro": (si.get("cell_selection_parameters") or {}).get("cell_reselect_offset_db"),
                "si": self._observed_si(arfcn),
                "raw": f"GSMTAP {d.get('channel_type')} · {l3.get('message_type')} · ARFCN {arfcn}",
            }
            await ingest_observation(sid, o, point)
            self._ingested += 1
            self._cells.add(ck)
            self._last_error = None
        except Exception as e:
            self._last_error = str(e)

    async def start(self):
        if self._transport is not None:
            return
        loop = asyncio.get_event_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except (AttributeError, OSError):
            pass
        sock.bind(("127.0.0.1", GSMTAP_PORT))
        sock.setblocking(False)
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: _GsmtapProtocol(self._ingest), sock=sock)
        self._started_at = time.time()

    def frames(self, since: int = 0, limit: int = 500) -> dict:
        out = [f for f in self._frames if f["seq"] > since]
        return {
            "frames": out[-limit:],
            "seq": self._seq,
            "total_received": self._total,
            "listening": self._transport is not None,
            "port": GSMTAP_PORT,
            "rate_1s": self._rate(1.0),
            "rate_5s": self._rate(5.0),
            "rate_30s": self._rate(30.0),
            "cipher_frames": self._cipher_frames,
            "ingest": self.ingest_state(),
        }

    def clear(self):
        self._frames.clear()
        self._times.clear()
        self._si.clear()
        self._alerts.clear()
        self._cipher_frames = 0
        self._seq = 0
        self._total = 0
        self._ingested = 0
        self._cells.clear()
        self._last_ing.clear()
        self._paging_alerted.clear()
        import paging as paging_mod
        paging_mod.paging.clear()
        try:
            import imsi_catcher
            imsi_catcher.imsi_catcher.clear()
        except Exception:
            pass
        self._last_error = None


capture = CaptureListener()
