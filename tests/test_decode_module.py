#!/usr/bin/env python3
"""Module « Décodeur de fichiers » (grgsm_decode) — API de bout en bout.

Vérifie ce qui est testable sans gr-gsm : capacités annoncées, listage des
fichiers réels, téléversement par morceaux, suppression, garde-fous de
validation et refus explicite quand `grgsm_decode` est absent.

Usage : API=$REACT_APP_BACKEND_URL python3 tests/test_decode_module.py
"""
import os
import sys

import requests

API = os.environ["API"] + "/api"
FAIL = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------- 1. capacités ----------
print("1) Capacités du module")
t = requests.get(f"{API}/decode/tools").json()
check("modes exposés", t.get("modes") == ["BCCH", "BCCH_SDCCH4", "SDCCH8", "TCHF", "TCHH"],
      str(t.get("modes")))
check("codecs exposés", t.get("codecs", [])[:2] == ["FR", "EFR"] and len(t["codecs"]) == 10,
      str(t.get("codecs")))
check("grgsm_decode absent en cloud (annoncé honnêtement)", t.get("grgsm_decode") is False,
      str(t.get("grgsm_decode")))
check("dossier de captures annoncé", t.get("capture_dir", "").endswith("captures"),
      str(t.get("capture_dir")))
check("extensions annoncées", ".cfile" in t.get("extensions", {}).get("cfile", []),
      str(t.get("extensions")))

# ---------- 2. téléversement par morceaux ----------
print("\n2) Téléversement par morceaux")
name = "test_upload_probe.cfile"
payload = bytes(range(256)) * 40  # 10 Ko, envoyés en 3 morceaux
chunks = [payload[i:i + 4096] for i in range(0, len(payload), 4096)]
uid = "probe_upload"
last = None
for i, c in enumerate(chunks):
    last = requests.post(f"{API}/decode/upload/chunk",
                         files={"file": (name, c, "application/octet-stream")},
                         data={"upload_id": uid, "index": i, "total": len(chunks),
                               "filename": name}).json()
check("dernier morceau clôture le fichier", last.get("done") is True, str(last))
check("taille reconstituée exacte", last.get("size") == len(payload),
      f"{last.get('size')} != {len(payload)}")
check("type détecté", last.get("kind") == "cfile", str(last.get("kind")))

files = requests.get(f"{API}/decode/files").json()["files"]
row = next((f for f in files if f["name"] == name), None)
check("fichier listé", row is not None and row["size"] == len(payload), str(row))

r = requests.post(f"{API}/decode/upload/chunk",
                  files={"file": ("evil.txt", b"x", "text/plain")},
                  data={"upload_id": "bad", "index": 0, "total": 1, "filename": "evil.txt"})
check("extension non supportée refusée (400)", r.status_code == 400, str(r.status_code))

# ---------- 3. garde-fous du décodage ----------
print("\n3) Garde-fous du décodage")
s = requests.post(f"{API}/sessions", json={"name": "TEST DECODE"}).json()
sid = s["id"]
st = requests.get(f"{API}/sessions/{sid}/decode/status").json()
check("statut initial", st.get("running") is False and st.get("phase") in ("idle", "stopped", "done"),
      str(st.get("phase")))

r = requests.post(f"{API}/sessions/{sid}/decode/start", json={"file": name, "mode": "BCCH"})
check("grgsm_decode absent → 400 explicite",
      r.status_code == 400 and "grgsm_decode" in r.text, f"{r.status_code} {r.text[:90]}")
for body, label, msg in (
        ({"file": "../../etc/passwd"}, "chemin hors captures/ refusé", "introuvable dans captures"),
        ({"file": "inexistant.cfile"}, "fichier inexistant refusé", "introuvable dans captures"),
        ({}, "fichier manquant refusé", "Aucun fichier"),
        ({"file": name, "mode": "NOPE"}, "mode invalide refusé", "Mode invalide"),
        ({"file": name, "timeslots": [9]}, "timeslot invalide refusé", "Timeslot invalide"),
        ({"file": name, "a5": 7}, "version A5 invalide refusée", "Version A5"),
        ({"file": name, "kc": "12345"}, "Kc invalide refusée", "Kc invalide"),
        ({"file": name, "mode": "TCHF", "codec": "OPUS"}, "codec invalide refusé", "Codec invalide")):
    r = requests.post(f"{API}/sessions/{sid}/decode/start", json=body)
    check(label, r.status_code == 400 and msg in r.text, f"{r.status_code} {r.text[:80]}")

r = requests.post(f"{API}/sessions/unknown/decode/start", json={"file": name})
check("session inconnue → 404", r.status_code == 404, str(r.status_code))
st = requests.post(f"{API}/sessions/{sid}/decode/stop").json()
check("stop idempotent", st.get("running") is False, str(st.get("phase")))

# ---------- 4. suppression ----------
print("\n4) Suppression de fichier")
d = requests.delete(f"{API}/decode/files/{name}")
check("fichier supprimé", d.status_code == 200 and d.json().get("deleted") == name, d.text[:80])
files = requests.get(f"{API}/decode/files").json()["files"]
check("plus listé", all(f["name"] != name for f in files), "")
r = requests.delete(f"{API}/decode/files/..%2F..%2Fetc%2Fpasswd")
check("suppression hors captures/ refusée", r.status_code in (400, 404), str(r.status_code))

# ---------- purge ----------
requests.delete(f"{API}/sessions/{sid}")
left = len(requests.get(f"{API}/sessions").json())
print(f"\npurge faite ; sessions restantes: {left}")
print("RESULT:", "OK" if not FAIL else f"{len(FAIL)} ÉCHEC(S) → {FAIL}")
sys.exit(1 if FAIL else 0)
