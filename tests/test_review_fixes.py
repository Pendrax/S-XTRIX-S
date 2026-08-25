"""Non-régression des correctifs issus de la revue de code.

1) Aucune position fabriquée : une session sans point de mesure ne reçoit ni
   point « par défaut » ni position estimée.
2) Niveau de signal non renseigné → `power_dbm` reste null, n'entre pas dans la
   moyenne et ne déforme pas l'estimation de position.
3) Transcription : plus aucune trame GSMTAP synthétique (ni FN hashé, ni signal
   par défaut).
4) Décodage des listes de fréquences range 1024/512/256/128 vérifié contre les
   formules de référence de libosmocore (valeurs attendues calculées à la main).
Fichier de test, hors application.
"""
import os
import socket
import struct
import sys
import time

import requests

sys.path.insert(0, "/app/backend")
from pcap import _bcd_lai  # noqa: E402
from si_decoder import decode_freq_list, smod  # noqa: E402

API = os.environ["API"] + "/api"
FAIL = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAIL.append(name)


def bits_to_bytes(bits, total=16):
    out = bytearray(total)
    for i, b in enumerate(bits):
        if b:
            out[i >> 3] |= 0x80 >> (i & 7)
    return bytes(out)


def bl(v, n):
    return [int(x) for x in format(v, f"0{n}b")]


def gsmtap(payload, arfcn, signal, fn=1000, channel=0x01):
    return struct.pack(">BBBBHbbIBBBB", 2, 4, 0x01, 0, arfcn & 0xFFFF,
                       int(signal), 0, fn, channel, 0, 0, 0) + payload


def si3(mcc, mnc, lac, cid):
    body = (struct.pack(">H", cid) + _bcd_lai(mcc, mnc, lac) + bytes([0x00, 0x02, 0x87])
            + bytes([0x01]) + bytes([0x59, 0xC0]) + bytes([0, 0, 0]) + bytes([0x2B] * 4))
    return bytes([0x49, 0x06, 0x1B]) + body


# ---------- 4. décodage range : attendus calculés depuis les formules libosmocore ----------
print("4) Listes de fréquences — conformité aux formules libosmocore")
# range 1024 : form_id(5)=10000, f0=0, W1=100, W2=200 → {100, smod(100-512+200,1023)}
bits = bl(0b10000, 5) + [0] + bl(100, 10) + bl(200, 9)
d = decode_freq_list(bits_to_bytes(bits))
exp = sorted({100, smod(100 - 512 + 200, 1023)})
check("range 1024 (W1,W2)", d["format"] == "range 1024" and d["arfcns"] == exp, f"{d['arfcns']} vs {exp}")

# range 1024 : W1=100, W2=0, W3=50 → {100, smod(100+50,1023)}
bits = bl(0b10000, 5) + [0] + bl(100, 10) + bl(0, 9) + bl(50, 9)
d = decode_freq_list(bits_to_bytes(bits))
exp = sorted({100, smod(100 + 50, 1023)})
check("range 1024 (W1,W3)", d["arfcns"] == exp, f"{d['arfcns']} vs {exp}")

# range 1024 avec f0 → ARFCN 0 inclus
bits = bl(0b10000, 5) + [1] + bl(7, 10)
d = decode_freq_list(bits_to_bytes(bits))
check("range 1024 (f0 → ARFCN 0)", d["arfcns"] == [0, 7], str(d["arfcns"]))

# range 512 : form_id(7)=1000100, orig=700, W1=100, W2=50
bits = bl(0b1000100, 7) + bl(700, 10) + bl(100, 9) + bl(50, 8)
d = decode_freq_list(bits_to_bytes(bits))
exp = sorted({700, (700 + 100) % 1024, (700 + smod(100 - 256 + 50, 511)) % 1024})
check("range 512 (orig,W1,W2)", d["format"] == "range 512" and d["arfcns"] == exp, f"{d['arfcns']} vs {exp}")

# range 256 : form_id(7)=1000101, orig=300, W1=40, W2=20
bits = bl(0b1000101, 7) + bl(300, 10) + bl(40, 8) + bl(20, 7)
d = decode_freq_list(bits_to_bytes(bits))
exp = sorted({300, (300 + 40) % 1024, (300 + smod(40 - 128 + 20, 255)) % 1024})
check("range 256 (orig,W1,W2)", d["format"] == "range 256" and d["arfcns"] == exp, f"{d['arfcns']} vs {exp}")

# range 128 : form_id(7)=1000110, orig=90, W1=30, W2=10
bits = bl(0b1000110, 7) + bl(90, 10) + bl(30, 7) + bl(10, 6)
d = decode_freq_list(bits_to_bytes(bits))
exp = sorted({90, (90 + 30) % 1024, (90 + smod(30 - 64 + 10, 127)) % 1024})
check("range 128 (orig,W1,W2)", d["format"] == "range 128" and d["arfcns"] == exp, f"{d['arfcns']} vs {exp}")

# format non supporté → aucune valeur inventée
d = decode_freq_list(bytes([0xC0] + [0] * 15))
check("format inconnu → liste vide", d["arfcns"] == [], str(d))

# ---------- 1 & 2 & 3 : bout en bout ----------
print("\n1) Aucune position fabriquée / 2) niveau non observé / 3) transcription réelle")
s = requests.post(f"{API}/sessions", json={"name": "TEST REVIEW"}).json()
sid = s["id"]
requests.post(f"{API}/capture/frames/clear")
requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True})
sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# (a) sans aucun point de mesure : la cellule existe, sans position
sk.sendto(gsmtap(si3(208, 10, 1000, 111), 44, -70), ("127.0.0.1", 4729))
time.sleep(2)
pts = requests.get(f"{API}/sessions/{sid}/points").json()
cells = requests.get(f"{API}/cells", params={"session_id": sid}).json()
c = next((x for x in cells if x["cell_id"] == 111), None)
check("aucun point 'par défaut' créé", pts == [], str(pts))
check("cellule sans position estimée", bool(c) and c.get("est_lat") is None and c.get("est_lon") is None,
      str(c and (c.get("est_lat"), c.get("est_lon"))))
check("puissance réelle enregistrée", bool(c) and c["avg_power"] == -70.0, str(c and c["avg_power"]))

# (b) niveau non renseigné (signal 0) → power null, moyenne inchangée, position inchangée
requests.post(f"{API}/points", json={"session_id": sid, "name": "P1", "lat": 45.75,
                                     "lon": 4.85, "source": "manual"})
time.sleep(0.2)
sk.sendto(gsmtap(si3(208, 10, 1000, 222), 62, -60), ("127.0.0.1", 4729))
time.sleep(3.2)
sk.sendto(gsmtap(si3(208, 10, 1000, 222), 62, 0), ("127.0.0.1", 4729))
time.sleep(2.5)
cells = requests.get(f"{API}/cells", params={"session_id": sid}).json()
c2 = next((x for x in cells if x["cell_id"] == 222), None)
obs = requests.get(f"{API}/sessions/{sid}/observations?limit=50").json()
null_pw = [o for o in obs if o["cell_id"] == 222 and o.get("power_dbm") is None]
check("observation sans niveau → power_dbm null", len(null_pw) == 1, str([o.get("power_dbm") for o in obs]))
check("moyenne non polluée par le 0 dBm", bool(c2) and c2["avg_power"] == -60.0, str(c2 and c2["avg_power"]))
check("échantillons de puissance comptés", bool(c2) and c2.get("power_samples") == 1, str(c2 and c2.get("power_samples")))
check("position = point de mesure réel", bool(c2) and c2.get("est_lat") == 45.75, str(c2 and c2.get("est_lat")))

# (c) transcription : aucune trame synthétique
tr = requests.get(f"{API}/cells/{c2['cell_key']}/transcript").json()
titles = [s["title"] for s in tr["sections"]]
flat = [f[0] for s in tr["sections"] for f in s["fields"]]
check("gsmtap_hex supprimé", tr.get("gsmtap_hex") is None, str(tr.get("gsmtap_hex"))[:40])
check("plus de Frame Number fabriqué", "Frame Number" not in flat and "T1:T2:T3" not in flat, str(titles))
check("mesures réelles présentes", "Mesures radio observées" in titles, str(titles))
txt = requests.get(f"{API}/sessions/{sid}/export/transcript").text
check("export texte sans hex synthétique", "GSMTAP (hex)" not in txt, txt[:80].replace("\n", " | "))

# (d) flux de transcription : plus de libellé SI3/BCCH forcé
stream = requests.get(f"{API}/sessions/{sid}/transcript", params={"limit": 20}).json()
check("transcript stream : canal réel", bool(stream) and stream[0]["channel"] in ("BCCH", "—", "S XTRIX S"),
      str(stream[0] if stream else None))

# purge
requests.post(f"{API}/capture/ingest", json={"enabled": False})
requests.delete(f"{API}/sessions/{sid}")
requests.post(f"{API}/capture/frames/clear")
print("\npurge faite ; sessions restantes:", len(requests.get(f"{API}/sessions").json()))
print("RESULT:", "OK" if not FAIL else f"ECHEC ({len(FAIL)}): {FAIL}")
sys.exit(1 if FAIL else 0)
