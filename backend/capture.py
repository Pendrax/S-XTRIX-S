"""Live GSMTAP frame capture.

Listens on UDP 127.0.0.1:4729 — where `grgsm_livemon` streams the demodulated
GSMTAP signalling — decodes each frame with the existing GSMTAP dissector and
keeps a rolling in-memory buffer so the UI can display the live frame stream
directly (no external Wireshark required, works inside Docker).

Broadcast / signalling only — same scope as gr-gsm. No user-plane content.
"""
import asyncio
import socket
import time
from collections import deque

from gsm_decoder import decode_gsmtap

GSMTAP_PORT = 4729
_MAX = 3000


class _GsmtapProtocol(asyncio.DatagramProtocol):
    def __init__(self, sink):
        self._sink = sink

    def datagram_received(self, data, addr):
        self._sink(data)


class CaptureListener:
    def __init__(self):
        self._frames = deque(maxlen=_MAX)
        self._seq = 0
        self._total = 0
        self._transport = None
        self._started_at = None

    def _ingest(self, data: bytes):
        self._total += 1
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
        }

    def clear(self):
        self._frames.clear()
        self._seq = 0
        self._total = 0


capture = CaptureListener()
