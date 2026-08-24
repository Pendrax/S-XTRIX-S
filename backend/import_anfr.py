"""One-shot import of the public ANFR transmitter registry (bts_anfr.csv) into MongoDB.

Source: ANFR "Données sur les installations radioélectriques" (open data).
Fields kept: operator, radio system/band, generation, geo coordinates, status, location.
Builds a 2dsphere geo index used by the real-time BTS-security (rogue/IMSI-catcher) module
to compare passively-detected cells against officially declared legitimate sites.
"""
import os
import csv
import sys
from pathlib import Path
from pymongo import MongoClient, GEOSPHERE

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/bts_anfr.csv"
LOG = open("/tmp/anfr_import.log", "w", buffering=1)


def log(m):
    LOG.write(m + "\n")
    print(m, flush=True)


OP_MAP = {
    "ORANGE": "Orange", "SFR": "SFR", "BOUYGUES TELECOM": "Bouygues Telecom",
    "FREE MOBILE": "Free Mobile", "FREE": "Free Mobile",
}


def norm_operator(raw):
    r = (raw or "").strip().upper()
    for k, v in OP_MAP.items():
        if k in r:
            return v
    return (raw or "").strip().title()


def parse_coords(s):
    try:
        a, b = s.split(",")
        return float(a.strip()), float(b.strip())
    except Exception:
        return None, None


def main():
    client = MongoClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]
    col = db.anfr_bts
    log("Dropping existing anfr_bts collection…")
    col.drop()

    total = 0
    kept = 0
    batch = []
    with open(CSV_PATH, "r", encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total += 1
            lat, lon = parse_coords(row.get("coordonnees", ""))
            if lat is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                continue
            doc = {
                "anfr_id": row.get("sta_nm_anfr", "").strip(),
                "support_id": row.get("sup_id", "").strip(),
                "operator": norm_operator(row.get("adm_lb_nom", "")),
                "operator_raw": (row.get("adm_lb_nom", "") or "").strip(),
                "system": (row.get("emr_lb_systeme", "") or "").strip(),
                "generation": (row.get("generation", "") or "").strip(),
                "lat": lat, "lon": lon,
                "location": {"type": "Point", "coordinates": [lon, lat]},
                "city": (row.get("adr_lb_lieu", "") or "").strip(),
                "cp": (row.get("adr_nm_cp", "") or "").strip(),
                "dept": (row.get("sta_nm_dpt", "") or "").strip(),
                "status": (row.get("statut", "") or "").strip(),
                "date_maj": (row.get("date_maj", "") or "").strip(),
            }
            batch.append(doc)
            kept += 1
            if len(batch) >= 5000:
                col.insert_many(batch, ordered=False)
                batch = []
                if kept % 100000 == 0:
                    log(f"  inserted {kept} / read {total}…")
    if batch:
        col.insert_many(batch, ordered=False)

    log(f"Inserted {kept} rows (read {total}). Building indexes…")
    col.create_index([("location", GEOSPHERE)])
    col.create_index("operator")
    col.create_index("generation")
    log(f"DONE. anfr_bts count = {col.count_documents({})}")
    LOG.close()


if __name__ == "__main__":
    main()
