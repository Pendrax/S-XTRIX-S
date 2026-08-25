"""Validation SI2/SI4 + voisins (BA list) + chiffrement A5 sur trames réelles.

1) Tests unitaires des décodeurs de listes de fréquences (bit map 0, range 512,
   variable bit map) et des rest octets SI3 (CRO).
2) Injection de VRAIES trames GSMTAP encodées (SI2 + SI3 + Cipher Mode Command)
   sur UDP 4729 → vérifie que les voisins et le chiffrement remontent jusqu'aux
   cellules et aux indices de menace, puis PURGE tout.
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
from si_decoder import decode_freq_list, si3_rest, decode_si_body, decode_dcch  # noqa: E402

API = os.environ["API"] + "/api"
FAIL = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------------- 1. décodeurs ----------------
def bitmap0(arfcns):
    b = bytearray(16)
    for a in arfcns:
        b[15 - ((a - 1) >> 3)] |= 1 << ((a - 1) & 7)
    return bytes(b)


def bits_to_bytes(bits, total=16):
    out = bytearray(total)
    for i, bit in enumerate(bits):
        if bit:
            out[i >> 3] |= 0x80 >> (i & 7)
    return bytes(out)


print("1) Décodeurs de listes de fréquences")
d = decode_freq_list(bitmap0([1, 10, 44, 62, 124]))
check("bit map 0", d["arfcns"] == [1, 10, 44, 62, 124], f"{d['format']} -> {d['arfcns']}")

# range 512 : form_id(7)=1000100, orig_arfcn(10)=700, W1(9)=100 -> {700, 800}
bits = [1, 0, 0, 0, 1, 0, 0] + [int(x) for x in f"{700:010b}"] + [int(x) for x in f"{100:09b}"]
d = decode_freq_list(bits_to_bytes(bits))
check("range 512", d["format"] == "range 512" and d["arfcns"] == [700, 800], f"{d['arfcns'][:6]}")

# variable bit map : form_id(7)=1000111, orig=600, puis bits RRFCN 1..n
vb = bytearray(bits_to_bytes([1, 0, 0, 0, 1, 1, 1] + [int(x) for x in f"{600:010b}"], 16))
vb[2] |= 0x80 >> 1   # RRFCN 1 -> 601
vb[3] |= 0x80 >> 2   # bit 10 -> 610
d = decode_freq_list(bytes(vb))
check("variable bit map", d["format"] == "variable bit map" and d["arfcns"] == [600, 601, 610],
      f"{d['arfcns']}")

rest = bytes([0x8C, 0x00, 0x00, 0x00])   # sel params présents, CRO=12 -> 24 dB
r = si3_rest(rest)
check("SI3 rest octets (CRO)", r.get("cell_reselect_offset_db") == 24, str(r))

# ---------------- 2. trames réelles ----------------
GSMTAP_UM = 0x01
CH_BCCH, CH_SDCCH8 = 0x01, 0x08


def gsmtap(payload, arfcn, signal=-70, fn=1000, channel=CH_BCCH):
    hdr = struct.pack(">BBBBHbbIBBBB", 2, 4, GSMTAP_UM, 0, arfcn & 0xFFFF,
                      int(signal), 0, fn & 0xFFFFFFFF, channel, 0, 0, 0)
    return hdr + payload


def si2(neighbours):
    body = bitmap0(neighbours) + bytes([0xFF]) + bytes([0x00, 0x00, 0x00])
    return bytes([len(body) + 2 << 2 & 0xFF, 0x06, 0x1A]) + body


def si3(mcc, mnc, lac, cid, cro_raw=12, barred=False):
    ccd = bytes([0x00, 0x02, 0x87])                 # CCCH conf/BS-AG/T3212=135*360
    cell_opts = bytes([0x01])
    cell_sel = bytes([0x59, 0xC0])
    rach = bytes([0x02 if barred else 0x00, 0x00, 0x00])
    bits = [1, 0] + [int(x) for x in f"{cro_raw:06b}"] + [0] * 3 + [0] * 5 + [0] * 11
    rest = bits_to_bytes(bits, 4)
    body = struct.pack(">H", cid) + _bcd_lai(mcc, mnc, lac) + ccd + cell_opts + cell_sel + rach + rest
    return bytes([0x49, 0x06, 0x1B]) + body


def si4(mcc, mnc, lac):
    body = _bcd_lai(mcc, mnc, lac) + bytes([0x59, 0xC0]) + bytes([0x00, 0x00, 0x00])
    return bytes([0x31, 0x06, 0x1C]) + body


def cipher_mode_cmd(a5=0):
    l3 = bytes([0x06, 0x35, (0x00 if a5 == 0 else ((a5 - 1) << 1) | 1)])
    return bytes([0x03, 0x03, len(l3) << 2]) + l3    # LAPDm + L3


print("\n2) Décodage des corps SI")
b = decode_si_body(0x1a, si2([10, 44, 62])[3:])
check("SI2 -> voisins", b["neighbour_cell_description"]["arfcns"] == [10, 44, 62],
      str(b["neighbour_cell_description"]))
b = decode_si_body(0x1b, si3(208, 10, 1234, 5678)[3:])
check("SI3 -> CID/LAI", b["cell_identity"] == 5678 and b["lai"]["lac"] == 1234, str(b["lai"]))
check("SI3 -> CRO 24 dB", b["cell_selection_parameters"]["cell_reselect_offset_db"] == 24,
      str(b["cell_selection_parameters"]))
check("SI3 -> T3212", b["control_channel_description"]["t3212_s"] == 135 * 360,
      str(b["control_channel_description"]))
b = decode_si_body(0x1c, si4(208, 10, 1234)[3:])
check("SI4 -> LAI", b["lai"]["mcc"] == 208 and b["lai"]["lac"] == 1234, str(b["lai"]))
c = decode_dcch(cipher_mode_cmd(0)[0:])
check("Cipher Mode Command -> A5/0", c.get("ciphering") == "A5/0", str(c))
c = decode_dcch(cipher_mode_cmd(3))
check("Cipher Mode Command -> A5/3", c.get("ciphering") == "A5/3", str(c))

# ---------------- 3. ingestion bout en bout ----------------
print("\n3) Ingestion temps réel (voisins + chiffrement -> cellule + menaces)")
s = requests.post(f"{API}/sessions", json={"name": "TEST SI2/SI4"}).json()
sid = s["id"]
requests.post(f"{API}/points", json={"session_id": sid, "name": "Point test",
                                     "lat": 48.8566, "lon": 2.3522, "source": "manual"})
requests.post(f"{API}/capture/frames/clear")
requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True})

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
ARFCN = 44
sock.sendto(gsmtap(si2([10, 62, 75]), ARFCN), ("127.0.0.1", 4729))
sock.sendto(gsmtap(cipher_mode_cmd(0), ARFCN, channel=CH_SDCCH8), ("127.0.0.1", 4729))
time.sleep(0.3)
sock.sendto(gsmtap(si3(208, 10, 1234, 5678), ARFCN), ("127.0.0.1", 4729))
sock.sendto(gsmtap(si4(208, 10, 1234), ARFCN), ("127.0.0.1", 4729))
time.sleep(2.5)

si = requests.get(f"{API}/capture/si").json()["arfcns"]
row = next((r for r in si if r["arfcn"] == ARFCN), None)
check("/capture/si voisins", bool(row) and row["neighbours"] == [10, 62, 75], str(row and row["neighbours"]))
check("/capture/si chiffrement", bool(row) and row["ciphering"] == "A5/0", str(row and row["ciphering"]))
check("/capture/si CRO", bool(row) and row["cell_reselect_offset_db"] == 24, str(row and row["cell_reselect_offset_db"]))

cells = requests.get(f"{API}/cells", params={"session_id": sid}).json()
cell = cells[0] if cells else None
bp = (cell or {}).get("broadcast") or {}
check("cellule créée", bool(cell), str(len(cells)))
check("broadcast voisins", len(bp.get("ba_list_neighbours") or []) == 3,
      str([n["arfcn"] for n in bp.get("ba_list_neighbours", [])]))
check("broadcast chiffrement", (bp.get("cell_options_bcch") or {}).get("ciphering") == "A5/0",
      str(bp.get("cell_options_bcch")))
check("broadcast CRO", (bp.get("cell_selection_parameters") or {}).get("cell_reselect_offset_db") == 24,
      str(bp.get("cell_selection_parameters")))

thr = requests.get(f"{API}/sessions/{sid}/threats").json()
t = (thr.get("threats") or [None])[0]
inds = {i["id"]: i["triggered"] for i in (t or {}).get("indicators", [])}
check("menace no_encryption", inds.get("no_encryption") is True, str(inds))
check("menace forced_reselection", inds.get("forced_reselection") is True, str(inds))
print("   niveau menace:", t and t["level"], "score", t and t["score"])

tr = requests.get(f"{API}/cells/{cell['cell_key']}/transcript").json() if cell else {}
check("transcription OK (pas de 500)", bool(tr.get("sections") or tr.get("cell") or tr), "")

# purge
requests.post(f"{API}/capture/ingest", json={"enabled": False})
requests.delete(f"{API}/sessions/{sid}")
requests.post(f"{API}/capture/frames/clear")
print("\npurge faite ; sessions restantes:", len(requests.get(f"{API}/sessions").json()))
print("RESULT:", "OK" if not FAIL else f"ECHEC ({len(FAIL)}): {FAIL}")
sys.exit(1 if FAIL else 0)
