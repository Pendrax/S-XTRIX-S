import json
import os
import time
import urllib.request

API = os.environ.get("API", "http://localhost:8001") + "/api"


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    call("DELETE", "/tracker/tracks")
    # clear existing zones
    for z in call("GET", "/tracker/zones").get("zones", []):
        call("DELETE", f"/tracker/zones/{z['id']}")

    now = time.time()
    # 1) moving aircraft -> velocity + prediction
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "adsb", "key": "TEST01", "kind": "aircraft", "label": "TEST01",
         "lat": 48.8566, "lon": 2.3522, "ts": now}]})
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "adsb", "key": "TEST01", "kind": "aircraft", "label": "TEST01",
         "lat": 48.8656, "lon": 2.3522, "ts": now + 2.0}]})   # ~1000 m north in 2s
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "adsb", "key": "TEST01", "kind": "aircraft", "label": "TEST01",
         "lat": 48.8746, "lon": 2.3522, "ts": now + 4.0}]})

    # 2) a ship from a DIFFERENT source near a cellular target -> fusion
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "ais", "key": "SHIP9", "kind": "ship", "label": "SHIP9",
         "lat": 48.9000, "lon": 2.4000, "ts": now}]})
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "sigint", "key": "RF9", "kind": "rf", "label": "RF9", "severity": "high",
         "lat": 48.90003, "lon": 2.40003, "ts": now}]})   # ~4 m away, other source

    # 3) geofence zone + a track entering it
    call("POST", "/tracker/zones", {"type": "circle", "name": "ZONE-TEST",
         "lat": 48.80, "lon": 2.30, "radius_m": 300, "alert_on": "both"})
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "manual", "key": "INTRUDER", "kind": "rf", "label": "INTRUDER",
         "lat": 48.90, "lon": 2.50, "ts": now}]})           # outside -> establishes state
    call("POST", "/tracker/ingest", {"observations": [
        {"source": "manual", "key": "INTRUDER", "kind": "rf", "label": "INTRUDER",
         "lat": 48.8005, "lon": 2.3005, "ts": now + 1}]})    # inside -> enter event

    st = call("GET", "/tracker/state")
    tracks = {t["id"]: t for t in st["tracks"]}
    ac = tracks.get("adsb:TEST01")
    print("=== Kalman / prédiction ===")
    print("  aircraft speed_kmh:", ac and ac["speed_kmh"], "heading:", ac and ac["heading"])
    print("  predicted:", ac and ac["predicted"])
    assert ac and ac["speed_kmh"] > 100, "vitesse KF non calculée"
    assert ac["predicted"] and ac["predicted"]["lat"] > ac["lat"], "prédiction vers le nord attendue"

    print("=== Fusion multi-sources ===")
    print("  fused groups:", st["fused"])
    print("  stats.fused_groups:", st["stats"]["fused_groups"])
    assert st["stats"]["fused_groups"] >= 1, "fusion ais/sigint attendue"

    print("=== Geofencing ===")
    zev = [e for e in st["events"] if e["type"] == "zone_enter"]
    print("  zone_enter events:", [e["message"] for e in zev])
    assert any("ZONE-TEST" in e["message"] for e in zev), "événement d'entrée de zone attendu"

    print("=== Lock ===")
    call("POST", "/tracker/lock", {"track_id": "adsb:TEST01", "locked": True})
    st2 = call("GET", "/tracker/state")
    locked = [t for t in st2["tracks"] if t["locked"]]
    print("  locked:", [t["id"] for t in locked])
    assert any(t["id"] == "adsb:TEST01" for t in locked), "verrou non appliqué"
    call("POST", "/tracker/lock", {"track_id": "adsb:TEST01", "locked": False})

    # cleanup
    call("DELETE", "/tracker/tracks")
    for z in call("GET", "/tracker/zones").get("zones", []):
        call("DELETE", f"/tracker/zones/{z['id']}")
    print("\nALL TRACKER SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
