"""Validation temporaire du chemin d'ingestion GSMTAP -> observations/cellules.

Injecte des trames GSMTAP SI3 réellement encodées sur UDP 4729 (comme le fait
grgsm_livemon), vérifie que l'API crée bien observations + cellules, puis PURGE
tout (session de test supprimée). Fichier de test, hors application.
"""
import os
import socket
import sys
import time

import requests

sys.path.insert(0, "/app/backend")
from pcap import build_gsmtap  # noqa: E402

API = os.environ["API"] + "/api"

s = requests.post(f"{API}/sessions", json={"name": "TEST ingestion GSMTAP"}).json()
sid = s["id"]
print("session", sid)

requests.post(f"{API}/points", json={"session_id": sid, "name": "Point test",
                                     "lat": 48.8566, "lon": 2.3522, "source": "manual"})
print("ingest:", requests.post(f"{API}/capture/ingest", json={"session_id": sid, "enabled": True}).json())

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
cells = [(208, 10, 1234, 5678, 44, -63), (208, 1, 4321, 9012, 62, -81)]
sent = 0
for i in range(3):
    for mcc, mnc, lac, cid, arfcn, pwr in cells:
        sock.sendto(build_gsmtap(arfcn, pwr, 1000 + i, mcc, mnc, lac, cid), ("127.0.0.1", 4729))
        sent += 1
    time.sleep(0.3)
print("trames envoyées:", sent)
time.sleep(2.5)

cap = requests.get(f"{API}/capture/frames").json()
print("rate_5s:", cap["rate_5s"], "total:", cap["total_received"], "ingest:", cap["ingest"])

obs = requests.get(f"{API}/sessions/{sid}/observations?limit=50").json()
cl = requests.get(f"{API}/cells", params={"session_id": sid}).json()
summ = requests.get(f"{API}/sessions/{sid}/summary").json()
print("observations:", len(obs), "cellules:", len(cl), "summary:", summ["stats"])
for c in cl:
    print("  cell", c["cell_key"], c["operator"], "ARFCN", c["arfcn"], c["frequency_mhz"], "MHz",
          "pwr", c["avg_power"], "pos", c.get("est_lat"), c.get("est_lon"), "conf", c.get("confidence"))

thr = requests.get(f"{API}/sessions/{sid}/threats").json()
print("menaces:", [(t["cell_key"], t["level"], t["score"]) for t in thr.get("threats", [])])

ok = len(obs) >= 2 and len(cl) == 2 and cap["ingest"]["ingested"] >= 2
print("RESULT:", "OK" if ok else "ECHEC")

# purge
requests.post(f"{API}/capture/ingest", json={"enabled": False})
requests.delete(f"{API}/sessions/{sid}")
requests.post(f"{API}/capture/frames/clear")
print("purge faite ; sessions restantes:", len(requests.get(f"{API}/sessions").json()))
