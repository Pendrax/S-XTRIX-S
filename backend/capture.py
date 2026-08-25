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
            "payload_len": d.get("payload_len"),
            "payload_hex": (d.get("payload_hex") or "")[:48],
        })
        if self._ingest_session and lai and l3.get("cell_identity") is not None:
            asyncio.create_task(self._store(d, l3, lai))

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
            o = {
                "arfcn": d["arfcn"], "mcc": lai["mcc"], "mnc": lai["mnc"],
                "lac": lai["lac"], "cell_id": l3["cell_identity"],
                "power_dbm": float(d.get("signal_dbm") or 0),
                "frequency_mhz": d.get("freq_dl_mhz") or 0.0,
                "operator": operator_name(lai["mcc"], lai["mnc"]),
                "band": d.get("band") or "",
                "raw": f"GSMTAP {d.get('channel_type')} · {l3.get('message_type')} · ARFCN {d['arfcn']}",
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
            "ingest": self.ingest_state(),
        }

    def clear(self):
        self._frames.clear()
        self._times.clear()
        self._seq = 0
        self._total = 0
        self._ingested = 0
        self._cells.clear()
        self._last_ing.clear()
        self._last_error = None


capture = CaptureListener()
