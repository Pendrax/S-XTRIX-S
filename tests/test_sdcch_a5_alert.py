"""Validation : correctif de port gr-gsm, capture SDCCH et alerte A5/0 immédiate.

1) `grgsm_apps.prepare()` déplace bien le port du bloc UDP_SERVER des scripts
   gr-gsm (cause réelle du « grgsm_livemon refuse de démarrer »).
2) Endpoints SDCCH (garde-fous matériels) et statut.
3) Une trame Cipher Mode Command A5/0 réellement injectée déclenche l'alerte
   `/capture/alerts` + un événement critique dans la session, puis purge.
Fichier de test, hors application.
"""
import os
import socket
import struct
import sys
import time

import requests

sys.path.insert(0, "/app/backend")
from grgsm_apps import prepare, DUMMY_PORT  # noqa: E402

API = os.environ["API"] + "/api"
FAIL = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------- 1. correctif de port sur un script gr-gsm simulé ----------
print("1) Correctif du bloc UDP_SERVER des scripts gr-gsm")
sample = "/tmp/fake_grgsm_livemon_headless"
with open(sample, "w") as f:
    f.write("#!/usr/bin/env python3\n"
            "from gnuradio import blocks\n"
            "class top:\n"
            "    def build(self):\n"
            "        self.blocks_socket_pdu_0_0 = blocks.socket_pdu('UDP_SERVER', '127.0.0.1', '4729', 10000, False)\n"
            "        self.blocks_socket_pdu_0_1 = blocks.socket_pdu('UDP_CLIENT', '127.0.0.1', '4729', 10000, False)\n")
os.chmod(sample, 0o755)
argv, info = prepare(sample)
patched_src = open(info["path"]).read() if info.get("patched") else ""
check("script corrigé", info.get("patched") is True, str(info.get("replaced")))
check("UDP_SERVER déplacé", f"'UDP_SERVER', '127.0.0.1', '{DUMMY_PORT}'" in patched_src, "")
check("UDP_CLIENT intact (4729)", "'UDP_CLIENT', '127.0.0.1', '4729'" in patched_src, "")
check("interpréteur système", argv[0].endswith("python3") and "/venv" not in argv[0], argv[0])
argv2, info2 = prepare("/bin/ls")
check("binaire non-python ignoré", info2.get("patched") is False and argv2 == ["/bin/ls"], "")

# gr-gsm récent : le port vient de l'option --serverport (variable, pas de littéral)
sample2 = "/tmp/fake_grgsm_livemon_optvar"
with open(sample2, "w") as f:
    f.write("#!/usr/bin/env python3\n"
            "from gnuradio import blocks\n"
            "def argument_parser():\n"
            "    parser.add_argument('--serverport', dest='serverport', type=str, default='4729')\n"
            "class top:\n"
            "    def build(self, serverport):\n"
            "        self.blocks_socket_pdu_0_0 = blocks.socket_pdu('UDP_SERVER', '127.0.0.1', serverport, 10000, False)\n"
            "        self.blocks_socket_pdu_0_1 = blocks.socket_pdu('UDP_CLIENT', '127.0.0.1', '4729', 10000, False)\n")
os.chmod(sample2, 0o755)
argv3, info3 = prepare(sample2)
check("option --serverport utilisée", info3.get("method") == "serverport-arg",
      str(info3.get("method")))
check("argv contient --serverport 4739",
      argv3 == [sample2, "--serverport", str(DUMMY_PORT)], " ".join(argv3))
check("aucune copie de script inutile", "path" not in info3, str(info3.get("path")))

# ---------- 2. endpoints SDCCH ----------
print("\n2) Endpoints capture SDCCH")
s = requests.post(f"{API}/sessions", json={"name": "TEST SDCCH A5"}).json()
sid = s["id"]
st = requests.get(f"{API}/sessions/{sid}/sdcch/status").json()
check("statut SDCCH", st.get("phase") == "idle" and "rtl_sdr" in st, str(st.get("phase")))
r = requests.post(f"{API}/sessions/{sid}/sdcch/start", json={"arfcn": 44, "seconds": 10})
check("start refusé sans matériel (400)", r.status_code == 400, f"{r.status_code} {r.text[:80]}")
r = requests.post(f"{API}/sessions/{sid}/sdcch/start", json={})
check("start refusé sans ARFCN (400)", r.status_code == 400, str(r.status_code))

# ---------- 3. alerte A5/0 sur trame réelle ----------
print("\n3) Alerte immédiate A5/0 (trame Cipher Mode Command)")
requests.post(f"{API}/capture/frames/clear")
requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True})


def gsmtap(payload, arfcn, signal=-70, fn=1000, channel=0x01):
    return struct.pack(">BBBBHbbIBBBB", 2, 4, 0x01, 0, arfcn & 0xFFFF,
                       int(signal), 0, fn, channel, 0, 0, 0) + payload


def cipher_cmd(a5):
    l3 = bytes([0x06, 0x35, (0x00 if a5 == 0 else ((a5 - 1) << 1) | 1)])
    return bytes([0x03, 0x03, len(l3) << 2]) + l3


sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sk.sendto(gsmtap(cipher_cmd(1), 62, channel=0x08), ("127.0.0.1", 4729))   # A5/1 -> pas d'alerte
sk.sendto(gsmtap(cipher_cmd(0), 44, channel=0x08), ("127.0.0.1", 4729))   # A5/0 -> alerte
sk.sendto(gsmtap(cipher_cmd(0), 44, channel=0x08), ("127.0.0.1", 4729))   # doublon -> pas 2 alertes
time.sleep(2)

al = requests.get(f"{API}/capture/alerts").json()
check("2 trames de chiffrement comptées", al.get("cipher_frames") == 3, str(al.get("cipher_frames")))
check("1 seule alerte A5/0", len(al.get("alerts", [])) == 1, str(al.get("alerts")))
check("alerte sur le bon ARFCN", (al["alerts"][0]["arfcn"] if al.get("alerts") else None) == 44,
      str(al.get("alerts")))

si = {r["arfcn"]: r for r in requests.get(f"{API}/capture/si").json()["arfcns"]}
check("A5/1 conservé sur ARFCN 62", si.get(62, {}).get("ciphering") == "A5/1", str(si.get(62)))
check("A5/0 sur ARFCN 44", si.get(44, {}).get("ciphering") == "A5/0", str(si.get(44)))

evts = requests.get(f"{API}/events", params={"session_id": sid, "limit": 20}).json()
a5ev = [e for e in evts if e["type"] == "no_encryption"]
check("événement critique no_encryption", len(a5ev) == 1 and a5ev[0]["severity"] == "critical",
      str([(e["type"], e["severity"], e["message"][:50]) for e in evts]))

# purge
requests.post(f"{API}/capture/ingest", json={"enabled": False})
requests.delete(f"{API}/sessions/{sid}")
requests.post(f"{API}/capture/frames/clear")
os.remove(sample)
print("\npurge faite ; sessions restantes:", len(requests.get(f"{API}/sessions").json()))
print("RESULT:", "OK" if not FAIL else f"ECHEC ({len(FAIL)}): {FAIL}")
sys.exit(1 if FAIL else 0)
