"""Boucle de balayage automatique des ARFCN — mécanique testée sans RTL-SDR.

Le pod cloud n'a pas de clé RTL-SDR : on substitue `livemon` (lancement du
process gr-gsm) et `capture` (compteurs de trames) par des doubles de test pour
vérifier la mécanique du balayage — durée de séjour, saut des canaux muets,
enregistrement des résultats, mode « un passage », expansion de la file en mode
auto, arrêt propre. Aucune donnée radio n'est fabriquée dans l'application : les
compteurs viennent du double de test, jamais du code de production.
"""
import asyncio

import sweeper as sw


class FakeLivemon:
    def __init__(self, fail_on=()):
        self.started = []
        self.stopped = 0
        self.fail_on = set(fail_on)

    async def start(self, sid, arfcn=None, gain=None):
        if arfcn in self.fail_on:
            raise RuntimeError("grgsm_livemon s'est arrêté immédiatement — test")
        self.started.append(arfcn)
        return {}

    async def stop(self, sid):
        self.stopped += 1


class FakeCapture:
    """Compteurs de trames : `active` = trames ajoutées à chaque lecture."""

    def __init__(self, active=None, snapshot=None):
        self.active = dict(active or {})
        self.counts = {}
        self.snap = list(snapshot or [])
        self.ingest = None

    def arfcn_stats(self, arfcn):
        a = int(arfcn)
        if a in self.active:
            self.counts[a] = self.counts.get(a, 0) + self.active[a]
        return {"arfcn": a, "frames": self.counts.get(a, 0),
                "plmn": "208-01" if a in self.active else None,
                "cid": 4321 if a in self.active else None, "lac": 100,
                "neighbours": [], "ciphering": None, "max_dbm": -70, "si_seen": ["SI3"]}

    def set_ingest(self, sid):
        self.ingest = sid

    def si_snapshot(self):
        return self.snap


def _install(livemon, capture):
    sw.livemon = livemon
    sw.capture = capture
    sw.livemon_binary = lambda: "/usr/bin/grgsm_livemon_headless"
    sw.sweeper = sw.SweepManager()
    return sw.sweeper


def test_sweep_once_skips_silent_channel():
    lm, cap = FakeLivemon(), FakeCapture(active={10: 4})
    mgr = _install(lm, cap)

    async def run():
        await mgr.start("sess", source="manual", arfcns=[10, 20], dwell_s=5,
                        mode="once", skip_silent=True, silent_after_s=3)
        for _ in range(40):
            await asyncio.sleep(0.5)
            if not mgr.status()["running"]:
                break
        return mgr.status()

    st = asyncio.run(run())
    assert lm.started == [10, 20], lm.started
    assert st["phase"] == "done" and st["cycles"] == 1
    assert cap.ingest == "sess"  # ingestion activée automatiquement
    res = {r["arfcn"]: r for r in st["results"]}
    assert res[10]["frames"] > 0 and res[10]["plmn"] == "208-01"
    assert res[20]["frames"] == 0 and res[20]["error"] is None
    assert st["found"] == 1
    assert lm.stopped >= 2  # livemon arrêté après chaque canal


def test_sweep_survives_livemon_failure():
    lm, cap = FakeLivemon(fail_on=[30]), FakeCapture()
    mgr = _install(lm, cap)

    async def run():
        await mgr.start("sess", source="manual", arfcns=[30, 40], dwell_s=5,
                        mode="once", skip_silent=True, silent_after_s=3)
        for _ in range(40):
            await asyncio.sleep(0.5)
            if not mgr.status()["running"]:
                break
        return mgr.status()

    st = asyncio.run(run())
    res = {r["arfcn"]: r for r in st["results"]}
    assert lm.started == [40]                      # 30 a échoué, on continue
    assert "test" in (res[30]["error"] or "")
    assert res[40]["visits"] == 1
    assert st["phase"] == "done"


def test_sweep_auto_queue_grows_with_neighbours():
    snap = [{"arfcn": 10, "neighbours": [11]}]
    lm, cap = FakeLivemon(), FakeCapture(active={10: 3}, snapshot=snap)
    mgr = _install(lm, cap)

    async def run():
        await mgr.start("sess", source="auto", arfcns=[10], dwell_s=5,
                        mode="once", skip_silent=True, silent_after_s=3)
        for _ in range(60):
            await asyncio.sleep(0.5)
            if not mgr.status()["running"]:
                break
        return mgr.status()

    st = asyncio.run(run())
    assert st["queue"] == [10, 11], st["queue"]     # voisin découvert → ajouté
    assert lm.started == [10, 11]
    assert st["queue_len"] == 2 and st["phase"] == "done"


def test_sweep_holds_the_device_for_the_whole_run():
    """Le verrou doit couvrir tout le balayage, pas seulement chaque process livemon."""
    from scan_engine import DEVICE_HOLDERS
    lm, cap = FakeLivemon(), FakeCapture(active={80: 2})
    mgr = _install(lm, cap)
    DEVICE_HOLDERS.clear()

    async def run():
        await mgr.start("sess", source="manual", arfcns=[80, 90], dwell_s=60,
                        mode="loop", skip_silent=False)
        await asyncio.sleep(1.5)
        held = "sweep" in DEVICE_HOLDERS
        busy = None
        try:
            await mgr.start("sess", source="manual", arfcns=[100], dwell_s=5)
        except RuntimeError as e:
            busy = str(e)
        await mgr.stop()
        return held, busy

    held, busy = asyncio.run(run())
    assert held is True                              # clé tenue pendant tout le balayage
    assert busy and "déjà en cours" in busy          # pas de second balayage concurrent
    assert "sweep" not in DEVICE_HOLDERS             # clé libérée à l'arrêt


def test_sweep_refused_when_device_already_held():
    from scan_engine import DEVICE_HOLDERS
    mgr = _install(FakeLivemon(), FakeCapture())
    DEVICE_HOLDERS.clear()
    DEVICE_HOLDERS.add("sdcch")
    try:
        err = None
        try:
            asyncio.run(mgr.start("sess", source="manual", arfcns=[10], dwell_s=5))
        except RuntimeError as e:
            err = str(e)
        assert err and "occupée" in err and "sdcch" in err
    finally:
        DEVICE_HOLDERS.clear()


def test_device_busy_helper_ignores_own_holder():
    import server
    from scan_engine import DEVICE_HOLDERS
    DEVICE_HOLDERS.clear()
    try:
        assert server._device_busy("livemon") is None
        DEVICE_HOLDERS.add("livemon")
        assert server._device_busy("livemon") is None      # relance de livemon autorisée
        DEVICE_HOLDERS.add("sweep")
        assert "sweep" in (server._device_busy("livemon") or "")
        assert "sweep" in (server._device_busy("scan") or "")
    finally:
        DEVICE_HOLDERS.clear()


def test_sweep_from_hand_typed_frequencies():
    """Fréquences saisies à la main → canaux GSM (grille 200 kHz), hors grille refusé."""
    lm, cap = FakeLivemon(), FakeCapture()
    mgr = _install(lm, cap)
    from scan_engine import DEVICE_HOLDERS
    DEVICE_HOLDERS.clear()

    async def run(**kw):
        st = await mgr.start("sess", dwell_s=60, mode="loop", **kw)
        await mgr.stop()
        return st

    st = asyncio.run(run(source="freqs", freqs=[943.8, 900.0, 925.2]))
    assert st["queue"] == [44, 975], st["queue"]
    joined = " ".join(st["log"])
    assert "943.8 MHz → ARFCN 44" in joined and "hors grille" in joined, joined

    st = asyncio.run(run(source="range", freq_start=935, freq_end=935.6, freq_step_khz=200))
    assert st["queue"] == [0, 1, 2, 3], st["queue"]
    assert "plage 935 → 935.6 MHz" in " ".join(st["log"]), st["log"]

    for kw, msg in (({"source": "freqs", "freqs": []}, "Liste de fréquences requise"),
                    ({"source": "freqs", "freqs": [900.0]}, "grille GSM"),
                    ({"source": "range", "freq_start": 935}, "Plage de fréquences requise"),
                    ({"source": "range", "freq_start": 935, "freq_end": 936,
                      "freq_step_khz": 0}, "Pas de balayage invalide"),
                    ({"source": "range", "freq_start": 2500, "freq_end": 2501}, "Aucun canal GSM")):
        err = None
        try:
            asyncio.run(mgr.start("sess", dwell_s=5, **kw))
        except RuntimeError as e:
            err = str(e)
        assert err and msg in err, f"{kw} → {err}"
    DEVICE_HOLDERS.clear()


def test_sweep_stop_releases_device():
    lm, cap = FakeLivemon(), FakeCapture(active={50: 2})
    mgr = _install(lm, cap)

    async def run():
        await mgr.start("sess", source="manual", arfcns=[50, 60, 70], dwell_s=60,
                        mode="loop", skip_silent=False)
        await asyncio.sleep(2)
        assert mgr.status()["running"] is True
        st = await mgr.stop()
        return st

    st = asyncio.run(run())
    assert st["phase"] == "stopped" and st["running"] is False
    assert st["current"] is None
    assert lm.stopped >= 1
