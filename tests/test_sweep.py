#!/usr/bin/env python3
"""Balayage automatique des ARFCN — vérifications sans matériel.

1) `sweeper.build_queue` : file « auto » (observés + voisins décodés + amorce),
   bandes complètes, mode manuel, plafond et bornes ARFCN.
2) Fréquences E-GSM (955-1023) désormais correctes.
3) Endpoints /sweep/{start,stop,status} : garde-fous et forme de la réponse.
4) `capture.arfcn_stats` alimenté par de VRAIES trames GSMTAP injectées en UDP.

Usage : API=$REACT_APP_BACKEND_URL python3 tests/test_sweep.py
"""
import os
import socket
import sys
import time

import requests

sys.path.insert(0, "/app/backend")
from gsm_decoder import arfcn_freq_dl, arfcn_from_freq_dl  # noqa: E402
from pcap import build_gsmtap  # noqa: E402
from sweeper import BANDS, MAX_QUEUE, arfcns_from_freqs, build_queue, range_freqs  # noqa: E402

API = os.environ["API"] + "/api"
FAIL = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------- 1. construction de la file ----------
print("1) File de balayage")
snap = [
    {"arfcn": 44, "neighbours": [62, 75, 1000]},
    {"arfcn": 62, "neighbours": [44, 118]},
]
q = build_queue("auto", None, [], snap)
check("auto = observés + voisins", q == [44, 62, 75, 118, 1000], str(q))
q = build_queue("auto", None, [7, 44], snap)
check("amorce fusionnée sans doublon", q == [7, 44, 62, 75, 118, 1000], str(q))
check("auto sans rien observé = vide", build_queue("auto", None, [], []) == [], "")
check("bande GSM900 = 124 canaux", len(build_queue("band", "GSM900", [], [])) == 124, "")
check("bande DCS1800 = 374 canaux", len(build_queue("band", "DCS1800", [], [])) == 374, "")
check("E-GSM900 = 194 canaux", len(BANDS["EGSM900"]) == 194, str(len(BANDS["EGSM900"])))
check("manuel n'ajoute pas les observés", build_queue("manual", None, [9, 9, 3], snap) == [3, 9], "")
check("ARFCN hors bornes ignoré", build_queue("manual", None, [1024, 5000, 12], []) == [12], "")
check("file plafonnée", len(build_queue("band", "DCS1800", list(range(0, 900)), [])) <= MAX_QUEUE, "")

# ---------- 2. fréquences E-GSM ----------
print("\n2) Fréquences (bande d'extension E-GSM)")
check("ARFCN 44 → 943.8 MHz", arfcn_freq_dl(44) == 943.8, str(arfcn_freq_dl(44)))
check("ARFCN 975 → 925.2 MHz", arfcn_freq_dl(975) == 925.2, str(arfcn_freq_dl(975)))
check("ARFCN 1023 → 934.8 MHz", arfcn_freq_dl(1023) == 934.8, str(arfcn_freq_dl(1023)))
check("ARFCN 0 → 935.0 MHz", arfcn_freq_dl(0) == 935.0, str(arfcn_freq_dl(0)))
check("ARFCN 700 (DCS) → 1842.8 MHz", arfcn_freq_dl(700) == 1842.8, str(arfcn_freq_dl(700)))

# ---------- 2b. fréquence saisie à la main → canal GSM ----------
print("\n2b) Fréquence manuelle → canal GSM")


def hit(f):
    return arfcn_from_freq_dl(f) or {}


check("943.8 MHz → ARFCN 44 P-GSM900",
      hit(943.8).get("arfcn") == 44 and hit(943.8)["band"] == "P-GSM900" and hit(943.8)["offset_khz"] == 0,
      str(hit(943.8)))
check("925.2 MHz → ARFCN 975 (E-GSM)", hit(925.2).get("arfcn") == 975, str(hit(925.2)))
check("1842.6 MHz → ARFCN 699 DCS1800",
      hit(1842.6).get("arfcn") == 699 and hit(1842.6)["band"] == "DCS1800", str(hit(1842.6)))
check("869.2 MHz → ARFCN 128 GSM850", hit(869.2).get("arfcn") == 128, str(hit(869.2)))
check("935.0 MHz → ARFCN 0", hit(935.0).get("arfcn") == 0, str(hit(935.0)))
check("943.85 MHz → canal 44, écart 50 kHz",
      hit(943.85).get("arfcn") == 44 and hit(943.85)["offset_khz"] == 50.0, str(hit(943.85)))
check("900.0 MHz hors grille → None", arfcn_from_freq_dl(900.0) is None, str(hit(900.0)))
check("texte non numérique → None", arfcn_from_freq_dl("abc") is None, "")
a, notes = arfcns_from_freqs([943.8, 900.0, 925.2])
check("liste manuelle : hors grille ignorée", a == [44, 975] and len(notes) == 3, f"{a} / {notes}")
check("note explicite pour la fréquence ignorée",
      any("hors grille" in n for n in notes), str(notes))
rf = range_freqs(935, 936, 200)
check("plage 935→936 MHz pas 200 kHz = 6 fréquences",
      rf == [935.0, 935.2, 935.4, 935.6, 935.8, 936.0], str(rf))
check("plage inversée tolérée", range_freqs(936, 935, 200) == rf, "")
check("plage plafonnée", len(range_freqs(935, 1000, 200)) <= MAX_QUEUE, "")
ra, _ = arfcns_from_freqs(rf)
check("plage → canaux 0..5", ra == [0, 1, 2, 3, 4, 5], str(ra))

# ---------- 3. endpoints ----------
print("\n3) Endpoints de balayage")
s = requests.post(f"{API}/sessions", json={"name": "TEST SWEEP"}).json()
sid = s["id"]
st = requests.get(f"{API}/sessions/{sid}/sweep/status").json()
check("statut initial", st.get("running") is False
      and st.get("phase") in ("idle", "stopped", "done"), str(st.get("phase")))
check("bandes exposées", set(st.get("bands", {})) == set(BANDS), str(st.get("bands")))
r = requests.post(f"{API}/sessions/{sid}/sweep/start", json={"source": "band", "band": "GSM900"})
check("start refusé sans matériel (400)", r.status_code == 400, f"{r.status_code} {r.text[:90]}")
r = requests.post(f"{API}/sessions/{sid}/sweep/start", json={"source": "nawak"})
check("source invalide refusée (400)", r.status_code == 400, str(r.status_code))
r = requests.post(f"{API}/sessions/{sid}/sweep/start", json={"source": "freqs", "freqs": [943.8]})
check("balayage par fréquences refusé sans matériel (400)", r.status_code == 400,
      f"{r.status_code} {r.text[:80]}")
r = requests.post(f"{API}/sessions/{sid}/sweep/start",
                  json={"source": "range", "freq_start": 935, "freq_end": 936})
check("balayage par plage refusé sans matériel (400)", r.status_code == 400, str(r.status_code))
r = requests.post(f"{API}/sessions/unknown-session/sweep/start", json={})
check("session inconnue → 404", r.status_code == 404, str(r.status_code))
st = requests.post(f"{API}/sessions/{sid}/sweep/stop").json()
check("stop idempotent", st.get("running") is False, str(st.get("phase")))

# ---------- 3b. libération à l'arrêt / suppression de session ----------
print("\n3b) Ingestion libérée avec la session")


def ingest_state():
    return requests.get(f"{API}/capture/frames?limit=1").json().get("ingest", {})


requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True})
check("ingestion liée à la session", ingest_state().get("session_id") == sid,
      str(ingest_state().get("session_id")))
requests.post(f"{API}/sessions/{sid}/stop")
check("stop de session coupe l'ingestion", ingest_state().get("session_id") is None,
      str(ingest_state().get("session_id")))
requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True})
requests.delete(f"{API}/sessions/{sid}")
check("suppression de session coupe l'ingestion", ingest_state().get("session_id") is None,
      str(ingest_state().get("session_id")))
sid = requests.post(f"{API}/sessions", json={"name": "TEST SWEEP"}).json()["id"]

# ---------- 4. compteurs par ARFCN sur de vraies trames ----------
print("\n4) Compteurs par ARFCN (trames GSMTAP réelles)")


def gsmtap_si3(arfcn, cid, signal):
    return build_gsmtap(arfcn, signal, 1000, 208, 1, 4242, cid)


sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
before = requests.get(f"{API}/capture/si").json()
n_before = next((r["frames"] for r in before["arfcns"] if r["arfcn"] == 77), 0)
for _ in range(4):
    sock.sendto(gsmtap_si3(77, 777, -63), ("127.0.0.1", 4729))
    time.sleep(0.05)
time.sleep(1.0)
after = requests.get(f"{API}/capture/si").json()
row = next((r for r in after["arfcns"] if r["arfcn"] == 77), None)
check("ARFCN 77 compté", row is not None and row["frames"] - n_before == 4,
      str(row and row["frames"]))
check("niveau max exposé", row and row.get("max_dbm") == -63, str(row and row.get("max_dbm")))
check("CID décodé", row and row.get("cid") == 777, str(row and row.get("cid")))

# ---------- purge ----------
requests.post(f"{API}/capture/frames/clear")
requests.delete(f"{API}/sessions/{sid}")
left = len(requests.get(f"{API}/sessions").json())
print(f"\npurge faite ; sessions restantes: {left}")
print("RESULT:", "OK" if not FAIL else f"{len(FAIL)} ÉCHEC(S) → {FAIL}")
sys.exit(1 if FAIL else 0)
