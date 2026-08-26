"""Paging-rate detector (inspired by SDR-Detector / StingWatch).

An IMSI-catcher frequently disturbs the paging channel of the cell it
impersonates: paging floods to force handsets to (re)identify, or abnormally
repetitive paging. We count the **real** Paging Request messages seen on the
GSM control channel (RR message types decoded from the live GSMTAP stream) per
ARFCN over a sliding window and flag any cell whose paging rate is abnormally
high. Only real observed frames are counted — nothing is synthesised.
"""
import time
from collections import defaultdict, deque

# GSM RR Paging Request Type 1/2/3 message type codes (TS 44.018 §10.4).
PAGING_TYPES = {0x21, 0x22, 0x24}
WINDOW_S = 60.0
DEFAULT_THRESHOLD = 120  # paging/min per cell above which the cell is flagged


class PagingMonitor:
    def __init__(self):
        self._events = defaultdict(deque)   # arfcn -> deque[timestamps]
        self._meta = {}                      # arfcn -> {plmn, cid, cell_key, first_seen}
        self._total = defaultdict(int)
        self.threshold = DEFAULT_THRESHOLD

    @staticmethod
    def is_paging(message_type_code, message_type_name=None) -> bool:
        if message_type_code in PAGING_TYPES:
            return True
        return bool(message_type_name) and "paging" in str(message_type_name).lower()

    def _trim(self, dq, now):
        cutoff = now - WINDOW_S
        while dq and dq[0] < cutoff:
            dq.popleft()

    def record(self, arfcn, cell_key=None, plmn=None, cid=None):
        if arfcn is None:
            return None
        now = time.time()
        dq = self._events[arfcn]
        dq.append(now)
        self._total[arfcn] += 1
        self._trim(dq, now)
        m = self._meta.setdefault(arfcn, {"first_seen": now})
        if cell_key:
            m["cell_key"] = cell_key
        if plmn:
            m["plmn"] = plmn
        if cid is not None:
            m["cid"] = cid
        rate = len(dq) * (60.0 / WINDOW_S)
        return {"arfcn": arfcn, "rate_per_min": round(rate, 1),
                "window": len(dq), "flagged": rate >= self.threshold}

    def summary(self):
        now = time.time()
        cells = []
        for arfcn, dq in self._events.items():
            self._trim(dq, now)
            rate = len(dq) * (60.0 / WINDOW_S)
            m = self._meta.get(arfcn, {})
            cells.append({
                "arfcn": arfcn, "plmn": m.get("plmn"), "cid": m.get("cid"),
                "cell_key": m.get("cell_key"), "rate_per_min": round(rate, 1),
                "window": len(dq), "total": self._total[arfcn],
                "flagged": rate >= self.threshold,
            })
        cells.sort(key=lambda c: (-c["flagged"], -c["rate_per_min"]))
        return {"threshold_per_min": self.threshold, "window_s": WINDOW_S,
                "cells": cells, "total_paging": sum(self._total.values()),
                "flagged": sum(1 for c in cells if c["flagged"])}

    def set_threshold(self, value):
        self.threshold = max(1, int(value))

    def clear(self):
        self._events.clear()
        self._meta.clear()
        self._total.clear()


paging = PagingMonitor()
