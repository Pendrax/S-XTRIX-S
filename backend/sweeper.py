"""Automatic ARFCN sweep — map the whole neighbourhood without touching anything.

`grgsm_livemon` demodulates ONE channel at a time. To cover the neighbourhood we
therefore visit the ARFCNs in turn: livemon is started on a channel, real GSMTAP
frames are let in for the dwell time (SI3 → cell, SI2 → neighbours, decoded by
capture.py), then we move to the next one.

In `auto` mode the queue is built from REAL observations only: ARFCNs already
seen + the neighbours decoded in SI2/SI2bis/SI2ter. Newly discovered neighbours
join the queue while the sweep runs, so it expands from cell to cell. A silent
channel simply stays silent — nothing is ever fabricated.
"""
import asyncio
import time
from collections import deque

from capture import capture
from gsm_decoder import arfcn_freq_dl, arfcn_from_freq_dl
from livemon import livemon, livemon_binary
from scan_engine import DEVICE_HOLDERS

BANDS = {
    "GSM900": list(range(1, 125)),
    "EGSM900": list(range(0, 125)) + list(range(955, 1024)),
    "DCS1800": list(range(512, 886)),
    "GSM850": list(range(128, 252)),
}
MAX_QUEUE = 500
_START_OVERHEAD_S = 3  # livemon start/stop cost, for the ETA


def arfcns_from_freqs(freqs) -> tuple:
    """Map hand-entered frequencies (MHz) to their GSM channel. Returns (arfcns, notes).

    GSM only exists on the 200 kHz grid: a frequency is snapped to its channel
    (the offset is reported) and anything off every grid is refused, never guessed.
    """
    arfcns, notes = [], []
    for f in freqs or []:
        hit = arfcn_from_freq_dl(f)
        if not hit:
            notes.append(f"{f} MHz : hors grille GSM → ignorée")
            continue
        arfcns.append(hit["arfcn"])
        notes.append(f"{f} MHz → ARFCN {hit['arfcn']} ({hit['band']}"
                     + (f", écart {hit['offset_khz']} kHz)" if hit["offset_khz"] else ")"))
    return arfcns, notes


def range_freqs(start_mhz, end_mhz, step_khz=200.0) -> list:
    """Frequencies of a manual sweep range (bounds included)."""
    start, end = float(start_mhz), float(end_mhz)
    step = max(50.0, min(2000.0, float(step_khz))) / 1000.0
    if end < start:
        start, end = end, start
    out, f = [], start
    while f <= end + 1e-9 and len(out) < MAX_QUEUE:
        out.append(round(f, 4))
        f += step
    return out


def build_queue(source: str, band, seed, snapshot: list) -> list:
    """ARFCNs to visit. `auto` = observed + decoded neighbours (+ optional seed)."""
    if source == "band":
        base = list(BANDS.get(band) or [])
    elif source == "auto":
        base = list(seed or [])
        base += [r["arfcn"] for r in snapshot if r.get("arfcn") is not None]
        base += [a for r in snapshot for a in (r.get("neighbours") or [])]
    else:  # manual / freqs / range → exactly what was asked for
        base = list(seed or [])
    out = sorted({int(a) for a in base if 0 <= int(a) <= 1023})
    return out[:MAX_QUEUE]


class SweepManager:
    def __init__(self):
        self._task = None
        self._log = deque(maxlen=200)
        self._stop = True
        self._seed = []
        self._state = self._idle()

    def _idle(self) -> dict:
        return {"phase": "idle", "session_id": None, "source": "auto", "band": None,
                "dwell_s": 20, "mode": "loop", "skip_silent": True, "silent_after_s": 8,
                "sdcch_auto": False, "sdcch_seconds": 20, "gain": None,
                "queue": [], "index": 0, "cycles": 0, "visits": 0,
                "current": None, "results": {}, "last_sdcch": None,
                "error": None, "started_at": None}

    # ---------- status ----------
    def status(self) -> dict:
        running = self._task is not None and not self._task.done()
        s = dict(self._state)
        results = sorted(s.pop("results", {}).values(), key=lambda r: r["arfcn"])
        queue = s.get("queue") or []
        remaining = max(0, len(queue) - s.get("index", 0))
        return {**s, "running": running, "results": results,
                "queue_len": len(queue), "found": len([r for r in results if r["frames"]]),
                "eta_s": remaining * (s.get("dwell_s", 20) + _START_OVERHEAD_S),
                "livemon_available": livemon_binary() is not None,
                "bands": {k: len(v) for k, v in BANDS.items()},
                "log": list(self._log)[-20:]}

    def _say(self, msg: str):
        self._log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    # ---------- control ----------
    async def start(self, session_id, source="auto", band=None, arfcns=None, dwell_s=20,
                    mode="loop", skip_silent=True, silent_after_s=8, sdcch_auto=False,
                    sdcch_seconds=20, gain=None, freqs=None, freq_start=None,
                    freq_end=None, freq_step_khz=200):
        if self._task is not None and not self._task.done():
            raise RuntimeError("Un balayage est déjà en cours")
        if not livemon_binary():
            raise RuntimeError("grgsm_livemon introuvable (gr-gsm non installé)")
        if DEVICE_HOLDERS:
            raise RuntimeError(f"Clé RTL-SDR occupée par : {', '.join(sorted(DEVICE_HOLDERS))} "
                               "— arrêtez le scan / la capture SDCCH d'abord")
        if source not in ("auto", "band", "manual", "freqs", "range"):
            raise RuntimeError(f"Source de balayage invalide : {source}")
        if source == "band" and band not in BANDS:
            raise RuntimeError(f"Bande inconnue : {band} (attendu : {', '.join(BANDS)})")
        seed = [int(a) for a in (arfcns or []) if 0 <= int(a) <= 1023]
        notes = []
        if source == "freqs":
            if not freqs:
                raise RuntimeError("Liste de fréquences requise (en MHz)")
            seed, notes = arfcns_from_freqs(freqs)
            if not seed:
                raise RuntimeError("Aucune fréquence sur la grille GSM (canaux de 200 kHz) : "
                                   + " ; ".join(notes[:3]))
        elif source == "range":
            if freq_start is None or freq_end is None:
                raise RuntimeError("Plage de fréquences requise (début et fin en MHz)")
            if not 50 <= float(freq_step_khz) <= 2000:
                raise RuntimeError(f"Pas de balayage invalide : {freq_step_khz} kHz "
                                   "(attendu entre 50 et 2000 kHz, 200 kHz = grille GSM)")
            band_freqs = range_freqs(freq_start, freq_end, freq_step_khz)
            seed, notes = arfcns_from_freqs(band_freqs)
            if not seed:
                raise RuntimeError(f"Aucun canal GSM entre {freq_start} et {freq_end} MHz")
            notes = [f"plage {freq_start} → {freq_end} MHz · pas {freq_step_khz} kHz · "
                     f"{len(band_freqs)} fréquence(s) → {len(set(seed))} canal/canaux"]
        elif source == "manual" and not seed:
            raise RuntimeError("Liste d'ARFCN requise en mode manuel")
        dwell_s = max(5, min(300, int(dwell_s)))
        queue = build_queue(source, band, seed, capture.si_snapshot())
        if not queue:
            raise RuntimeError("Aucun ARFCN à balayer : aucun canal encore observé. "
                               "Indiquez un ARFCN d'amorce, ou choisissez une bande complète.")

        self._seed = seed
        self._stop = False
        self._log.clear()
        self._state = {**self._idle(),
                       "phase": "running", "session_id": session_id, "source": source,
                       "band": band if source == "band" else None,
                       "dwell_s": dwell_s, "mode": ("once" if mode == "once" else "loop"),
                       "skip_silent": bool(skip_silent),
                       "silent_after_s": max(3, min(dwell_s, int(silent_after_s))),
                       "sdcch_auto": bool(sdcch_auto),
                       "sdcch_seconds": max(10, min(120, int(sdcch_seconds))),
                       "gain": gain, "queue": queue, "started_at": time.time()}
        capture.set_ingest(session_id)
        DEVICE_HOLDERS.add("sweep")
        for n in notes[:12]:
            self._say(n)
        self._say(f"balayage démarré · {len(queue)} ARFCN · {dwell_s} s par canal · "
                  f"{'boucle' if self._state['mode'] == 'loop' else 'un passage'}")
        self._task = asyncio.create_task(self._run(session_id))
        return self.status()

    async def stop(self):
        self._stop = True
        sid = self._state.get("session_id")
        task = self._task
        was_running = task is not None and not task.done()
        if was_running:
            self._say("arrêt demandé…")
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=8)
            except Exception:
                pass
        if sid:
            try:
                await livemon.stop(sid)
            except Exception:
                pass
        DEVICE_HOLDERS.discard("sweep")
        if was_running:
            self._state["phase"] = "stopped"
        self._state["current"] = None
        return self.status()

    # ---------- worker ----------
    async def _run(self, sid):
        try:
            while not self._stop:
                queue = list(self._state["queue"])
                seen = set(queue)
                i = 0
                while i < len(queue) and not self._stop:
                    self._state["index"] = i
                    await self._visit(sid, queue[i])
                    if self._state["source"] == "auto":
                        for a in build_queue("auto", None, self._seed, capture.si_snapshot()):
                            if a not in seen and len(queue) < MAX_QUEUE:
                                queue.append(a)
                                seen.add(a)
                                self._say(f"nouveau voisin découvert : ARFCN {a} → ajouté à la file")
                        self._state["queue"] = list(queue)
                    i += 1
                self._state["cycles"] += 1
                if self._stop:
                    break
                if self._state["sdcch_auto"]:
                    await self._auto_sdcch(sid)
                if self._state["mode"] == "once":
                    break
                self._say(f"tour {self._state['cycles']} terminé — nouveau passage")
            self._state["phase"] = "stopped" if self._stop else "done"
            self._state["current"] = None
        except asyncio.CancelledError:
            self._state["phase"] = "cancelled"
            raise
        except Exception as e:
            self._state["phase"] = "error"
            self._state["error"] = str(e)
            self._say(f"erreur : {e}")
        finally:
            DEVICE_HOLDERS.discard("sweep")
            try:
                await livemon.stop(sid)
            except Exception:
                pass

    async def _visit(self, sid, arfcn: int):
        dwell = self._state["dwell_s"]
        before = capture.arfcn_stats(arfcn)["frames"]
        self._state["current"] = {"arfcn": arfcn, "freq_mhz": arfcn_freq_dl(arfcn),
                                  "frames": 0, "elapsed_s": 0.0, "dwell_s": dwell}
        try:
            await livemon.start(sid, arfcn=arfcn, gain=self._state.get("gain"))
        except Exception as e:
            self._say(f"ARFCN {arfcn} : livemon a refusé de démarrer — {str(e)[:200]}")
            self._record(arfcn, 0, error=str(e)[:300])
            return
        t0 = time.time()
        frames = 0
        while True:
            await asyncio.sleep(1.0)
            frames = capture.arfcn_stats(arfcn)["frames"] - before
            elapsed = time.time() - t0
            self._state["current"].update(frames=frames, elapsed_s=round(elapsed, 1))
            if self._stop or elapsed >= dwell:
                break
            if self._state["skip_silent"] and frames == 0 \
                    and elapsed >= self._state["silent_after_s"]:
                self._say(f"ARFCN {arfcn} muet après {int(elapsed)} s → canal suivant")
                break
        await livemon.stop(sid)
        self._record(arfcn, frames)

    def _record(self, arfcn: int, frames: int, error=None):
        st = capture.arfcn_stats(arfcn)
        r = self._state["results"].setdefault(
            arfcn, {"arfcn": arfcn, "freq_mhz": arfcn_freq_dl(arfcn), "visits": 0, "frames": 0})
        r["visits"] += 1
        r["frames"] += frames
        r["last_frames"] = frames
        r["last_visit"] = time.time()
        r["error"] = error
        r.update({k: st.get(k) for k in ("plmn", "cid", "lac", "neighbours",
                                         "ciphering", "max_dbm", "si_seen")})
        self._state["visits"] += 1
        self._state["current"] = None
        if frames:
            ident = f" · {r['plmn']} CID {r['cid']}" if r.get("plmn") else ""
            self._say(f"ARFCN {arfcn} ({r['freq_mhz']} MHz) : {frames} trame(s){ident}"
                      + (f" · voisins {len(r['neighbours'])}" if r.get("neighbours") else "")
                      + (f" · A5 {r['ciphering']}" if r.get("ciphering") else ""))

    async def _auto_sdcch(self, sid):
        """Chain a real SDCCH capture on the strongest channel of the cycle."""
        from sdcch import sdcch
        cands = [r for r in self._state["results"].values() if r.get("last_frames")]
        if not cands:
            self._say("SDCCH auto : aucun canal actif ce tour")
            return
        best = max(cands, key=lambda r: (r["max_dbm"] if r.get("max_dbm") is not None else -200,
                                         r["frames"]))
        self._state["phase"] = "sdcch"
        DEVICE_HOLDERS.discard("sweep")  # the SDCCH capture takes the key over
        try:
            await sdcch.start(sid, arfcn=best["arfcn"], seconds=self._state["sdcch_seconds"],
                              mode="auto", gain=self._state.get("gain"))
        except Exception as e:
            self._say(f"SDCCH auto impossible : {str(e)[:200]}")
            DEVICE_HOLDERS.add("sweep")
            self._state["phase"] = "running"
            return
        self._say(f"capture SDCCH auto sur ARFCN {best['arfcn']} (canal le plus fort)")
        for _ in range(300):
            await asyncio.sleep(1.0)
            if self._stop:
                await sdcch.stop()
                break
            if not sdcch.status().get("running"):
                break
        st = sdcch.status()
        self._state["last_sdcch"] = {"arfcn": best["arfcn"], "phase": st.get("phase"),
                                     "ciphering": st.get("ciphering"),
                                     "cipher_frames": st.get("cipher_frames"),
                                     "error": st.get("error"), "at": time.time()}
        self._say(f"SDCCH ARFCN {best['arfcn']} : chiffrement "
                  f"{st.get('ciphering') or 'non observé'}")
        DEVICE_HOLDERS.add("sweep")
        self._state["phase"] = "running"


sweeper = SweepManager()
