import os
import time
import json
import socket
import shutil
import asyncio
import logging
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI, APIRouter, HTTPException, UploadFile, File, Body
from fastapi.responses import FileResponse, PlainTextResponse
from starlette.middleware.cors import CORSMiddleware

from db import db, client, now_iso, ARTIFACT_DIR
from models import (Session, SessionCreate, MeasurementPoint, MeasurementPointCreate,
                    Artifact)
from scan_engine import manager, ingest_observation, detect_rtlsdr, hardware_ready
from importers import parse_content
from pcap import write_pcap, build_gsmtap, _wrap_udp_ip_eth, GSMTAP_PORT
from gsm_decoder import decode_gsmtap, transcribe_cell, transcript_line, cell_transcript_text
from livemon import livemon, livemon_binary
from capture import capture as gsmtap_capture
from gsm_decoder import arfcn_band, arfcn_freq_dl
import integrity as crypto
import threat as threatmod
import xtrix
from net_guard import assert_local_host

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = FastAPI(title="SDR Passive Recon")
api = APIRouter(prefix="/api")


# ---------------- Health / Hardware ----------------
@api.get("/")
async def root():
    return {"message": "SDR Passive Recon API", "status": "ok"}


@api.get("/hardware")
async def hardware():
    rtl = detect_rtlsdr()
    grgsm = shutil.which("grgsm_scanner") is not None
    ws = shutil.which("wireshark") is not None or shutil.which("tshark") is not None
    can_hw = hardware_ready()
    return {
        "rtl_sdr": {
            "detected": rtl,
            "adapter": "RTL-SDR matériel (gr-gsm)" if rtl else "Aucun RTL-SDR",
            "note": "RTL-SDR prêt" if rtl else "Aucun matériel détecté — importer une capture ou connecter S XTRIX S",
        },
        "gps": {"detected": False, "note": "Saisie manuelle du point de mesure"},
        "grgsm": {"detected": grgsm},
        "wireshark": {"detected": ws},
        "can_use_hardware": can_hw,
        "hardware_note": None if can_hw else (
            "Matériel RTL-SDR absent" if not rtl else "grgsm_scanner (gr-gsm) introuvable"
        ),
        "gsmtap_port": GSMTAP_PORT,
        "opencellid": bool(os.environ.get("OPENCELLID_API_KEY")),
    }


# ---------------- Sessions ----------------
@api.post("/sessions", response_model=Session)
async def create_session(payload: SessionCreate):
    s = Session(name=payload.name, hardware=payload.hardware, sample_rate=payload.sample_rate,
                gain=payload.gain, bands=payload.bands, notes=payload.notes, mode=payload.mode)
    await db.sessions.insert_one(s.model_dump())
    if payload.measurement_point:
        mp = payload.measurement_point
        point = MeasurementPoint(session_id=s.id, name=mp.get("name", "Point de mesure"),
                                 lat=float(mp["lat"]), lon=float(mp["lon"]),
                                 source=mp.get("source", "manual"), notes=mp.get("notes", ""))
        await db.points.insert_one(point.model_dump())
    return s


@api.get("/sessions", response_model=List[Session])
async def list_sessions():
    docs = await db.sessions.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    for d in docs:
        d["status"] = "running" if manager.is_running(d["id"]) else d.get("status", "idle")
    return docs


@api.get("/sessions/{session_id}")
async def get_session(session_id: str):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    s["status"] = "running" if manager.is_running(session_id) else s.get("status", "idle")
    points = await db.points.find({"session_id": session_id}, {"_id": 0}).to_list(200)
    return {"session": s, "points": points}


@api.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    await manager.stop(session_id)
    await db.sessions.delete_one({"id": session_id})
    await db.observations.delete_many({"session_id": session_id})
    await db.events.delete_many({"session_id": session_id})
    await db.points.delete_many({"session_id": session_id})
    await db.cells.update_many({}, {"$pull": {"session_ids": session_id}})
    await db.cells.delete_many({"session_ids": {"$size": 0}})
    return {"deleted": session_id}


@api.post("/sessions/{session_id}/start")
async def start_session(session_id: str):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    if not hardware_ready():
        raise HTTPException(400, "Scan live impossible : aucun RTL-SDR détecté dans cet environnement. "
                                 "Importez une capture réelle ou connectez / synchronisez S XTRIX S.")
    await db.sessions.update_one({"id": session_id},
                                 {"$set": {"status": "running", "started_at": now_iso()}})
    await manager.start(session_id)
    return {"status": "running"}


@api.post("/sessions/{session_id}/stop")
async def stop_session(session_id: str):
    await manager.stop(session_id)
    await db.sessions.update_one({"id": session_id},
                                 {"$set": {"status": "stopped", "stopped_at": now_iso()}})
    await live.stop(session_id)
    return {"status": "stopped"}


@api.get("/sessions/{session_id}/summary")
async def session_summary(session_id: str):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    cells = await db.cells.find({"session_ids": session_id}, {"_id": 0}).to_list(2000)
    by_op = {}
    for c in cells:
        by_op[c["operator"]] = by_op.get(c["operator"], 0) + 1
    active = sum(1 for c in cells if c.get("status") == "active")
    return {
        "session_id": session_id,
        "cells_total": len(cells),
        "cells_active": active,
        "cells_lost": len(cells) - active,
        "by_operator": by_op,
        "stats": s.get("stats", {}),
        "running": manager.is_running(session_id),
    }


# ---------------- Measurement points ----------------
@api.post("/points", response_model=MeasurementPoint)
async def add_point(payload: MeasurementPointCreate):
    p = MeasurementPoint(**payload.model_dump())
    await db.points.insert_one(p.model_dump())
    return p


@api.get("/sessions/{session_id}/points", response_model=List[MeasurementPoint])
async def get_points(session_id: str):
    return await db.points.find({"session_id": session_id}, {"_id": 0}).sort("created_at", -1).to_list(500)


# ---------------- Observations ----------------
@api.get("/sessions/{session_id}/observations")
async def get_observations(session_id: str, limit: int = 200, since: Optional[str] = None):
    q = {"session_id": session_id}
    if since:
        q["timestamp"] = {"$gt": since}
    docs = await db.observations.find(q, {"_id": 0}).sort("timestamp", -1).to_list(limit)
    return list(reversed(docs))


@api.delete("/sessions/{session_id}/observations")
async def clear_observations(session_id: str):
    """Clear the Live Signal Console log (raw observations) for a session."""
    res = await db.observations.delete_many({"session_id": session_id})
    await db.sessions.update_one({"id": session_id}, {"$set": {"stats.observations": 0}})
    return {"cleared": res.deleted_count}


# ---------------- Cells ----------------
@api.get("/cells")
async def get_cells(session_id: Optional[str] = None, operator: Optional[str] = None,
                    status: Optional[str] = None, arfcn: Optional[int] = None,
                    min_confidence: float = 0.0, q: Optional[str] = None):
    query = {}
    if session_id:
        query["session_ids"] = session_id
    if operator:
        query["operator"] = operator
    if status:
        query["status"] = status
    if arfcn is not None:
        query["arfcn"] = arfcn
    if min_confidence > 0:
        query["confidence"] = {"$gte": min_confidence}
    docs = await db.cells.find(query, {"_id": 0, "point_stats": 0}).sort("last_seen", -1).to_list(3000)
    if q:
        ql = q.lower()
        docs = [d for d in docs if ql in str(d.get("cell_id")) or ql in str(d.get("lac"))
                or ql in d.get("operator", "").lower() or ql in d.get("cell_key", "")]
    return docs


@api.get("/cells/{cell_key}")
async def get_cell(cell_key: str):
    c = await db.cells.find_one({"cell_key": cell_key}, {"_id": 0, "point_stats": 0})
    if not c:
        raise HTTPException(404, "Cellule introuvable")
    return c


@api.get("/cells/{cell_key}/power")
async def cell_power(cell_key: str, limit: int = 120):
    docs = await db.observations.find({"cell_key": cell_key}, {"_id": 0, "timestamp": 1, "power_dbm": 1}) \
        .sort("timestamp", -1).to_list(limit)
    return list(reversed(docs))


@api.get("/cells/{cell_key}/transcript")
async def cell_transcript(cell_key: str):
    c = await db.cells.find_one({"cell_key": cell_key}, {"_id": 0, "point_stats": 0})
    if not c:
        raise HTTPException(404, "Cellule introuvable")
    return transcribe_cell(c)


# ---------------- GSM decoder / transcription ----------------
@api.post("/decode/gsmtap")
async def decode_gsmtap_endpoint(body: dict = Body(...)):
    hexstr = (body.get("hex") or "").strip().replace(" ", "").replace("\n", "")
    if not hexstr:
        raise HTTPException(400, "Champ 'hex' requis")
    try:
        data = bytes.fromhex(hexstr)
    except ValueError:
        raise HTTPException(400, "Hexadécimal invalide")
    try:
        return decode_gsmtap(data)
    except Exception as e:
        raise HTTPException(400, f"Décodage impossible: {e}")


@api.get("/sessions/{session_id}/transcript")
async def session_transcript(session_id: str, limit: int = 150):
    obs = await db.observations.find({"session_id": session_id}, {"_id": 0}) \
        .sort("timestamp", -1).to_list(limit)
    return [transcript_line(o) for o in reversed(obs)]


@api.get("/sessions/{session_id}/export/transcript")
async def export_transcript(session_id: str):
    cells = await db.cells.find({"session_ids": session_id}, {"_id": 0, "point_stats": 0}) \
        .sort("last_seen", -1).to_list(3000)
    if not cells:
        raise HTTPException(400, "Aucune cellule à transcrire")
    header = (f"=== Transcription passive GSM (BCCH) — session {session_id} ===\n"
              f"Cellules: {len(cells)}\n"
              "Portée: métadonnées de diffusion uniquement. Aucun déchiffrement/interception.\n"
              + "=" * 60 + "\n\n")
    body = "\n".join(cell_transcript_text(c) for c in cells)
    return PlainTextResponse(header + body, headers={
        "Content-Disposition": f'attachment; filename="transcript_{session_id[:8]}.txt"'})


# ---------------- Events ----------------
@api.get("/events")
async def get_events(session_id: Optional[str] = None, type: Optional[str] = None,
                     severity: Optional[str] = None, since: Optional[str] = None,
                     limit: int = 200):
    q = {}
    if session_id:
        q["session_id"] = session_id
    if type:
        q["type"] = type
    if severity:
        q["severity"] = severity
    if since:
        q["timestamp"] = {"$gt": since}
    docs = await db.events.find(q, {"_id": 0}).sort("timestamp", -1).to_list(limit)
    return docs


# ---------------- Import ----------------
@api.post("/sessions/{session_id}/import")
async def import_file(session_id: str, file: UploadFile = File(...)):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    content = (await file.read()).decode("utf-8", errors="ignore")
    rows = parse_content(file.filename, content)
    if not rows:
        raise HTTPException(400, "Aucune observation exploitable dans le fichier")
    point = await db.points.find_one({"session_id": session_id}, {"_id": 0},
                                     sort=[("created_at", -1)])
    for o in rows:
        await ingest_observation(session_id, o, point)
    return {"imported": len(rows), "filename": file.filename}


# ---------------- Export PCAP ----------------
@api.post("/sessions/{session_id}/export/pcap")
async def export_pcap(session_id: str):
    obs = await db.observations.find({"session_id": session_id}, {"_id": 0}).sort("timestamp", 1).to_list(50000)
    if not obs:
        raise HTTPException(400, "Aucune observation à exporter")
    packets = []
    for i, o in enumerate(obs):
        try:
            ts = datetime.fromisoformat(o["timestamp"]).timestamp()
        except Exception:
            ts = time.time() + i
        packets.append({"arfcn": o["arfcn"], "power_dbm": o["power_dbm"], "frame_number": i * 51,
                        "mcc": o["mcc"], "mnc": o["mnc"], "lac": o["lac"],
                        "cell_id": o["cell_id"], "ts": ts})
    fname = f"session_{session_id[:8]}_{int(time.time())}.pcap"
    path = ARTIFACT_DIR / fname
    n = write_pcap(str(path), packets)
    art = Artifact(session_id=session_id, type="pcap", filename=fname,
                   size=path.stat().st_size, packets=n)
    await db.artifacts.insert_one(art.model_dump())
    await db.sessions.update_one({"id": session_id}, {"$inc": {"stats.packets": n}})
    return art.model_dump()


@api.get("/sessions/{session_id}/artifacts")
async def list_artifacts(session_id: str):
    return await db.artifacts.find({"session_id": session_id}, {"_id": 0}).sort("created_at", -1).to_list(200)


@api.get("/artifacts/{artifact_id}/download")
async def download_artifact(artifact_id: str):
    art = await db.artifacts.find_one({"id": artifact_id}, {"_id": 0})
    if not art:
        raise HTTPException(404, "Artefact introuvable")
    path = ARTIFACT_DIR / art["filename"]
    if not path.exists():
        raise HTTPException(404, "Fichier absent")
    return FileResponse(str(path), media_type="application/vnd.tcpdump.pcap", filename=art["filename"])


# ---------------- Live GSMTAP UDP stream ----------------
class LiveStreamer:
    def __init__(self):
        self._tasks = {}
        self._state = {}

    def status(self, session_id):
        st = self._state.get(session_id)
        running = session_id in self._tasks and not self._tasks[session_id].done()
        return {"running": running, **(st or {"packets_sent": 0, "host": None, "port": None})}

    async def start(self, session_id, host, port):
        await self.stop(session_id)
        self._state[session_id] = {"packets_sent": 0, "host": host, "port": port,
                                   "last": None, "error": None}
        self._tasks[session_id] = asyncio.create_task(self._loop(session_id, host, port))

    async def stop(self, session_id):
        t = self._tasks.pop(session_id, None)
        if t:
            t.cancel()

    async def _loop(self, session_id, host, port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        last_ts = now_iso()
        try:
            while True:
                obs = await db.observations.find(
                    {"session_id": session_id, "timestamp": {"$gt": last_ts}}, {"_id": 0}
                ).sort("timestamp", 1).to_list(200)
                for i, o in enumerate(obs):
                    last_ts = o["timestamp"]
                    g = build_gsmtap(o["arfcn"], int(round(o["power_dbm"])), i * 51,
                                     o["mcc"], o["mnc"], o["lac"], o["cell_id"])
                    try:
                        sock.sendto(g, (host, port))  # raw GSMTAP payload to UDP/4729
                        self._state[session_id]["packets_sent"] += 1
                        self._state[session_id]["last"] = last_ts
                    except Exception as e:
                        self._state[session_id]["error"] = str(e)
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass
        finally:
            sock.close()


live = LiveStreamer()


@api.post("/sessions/{session_id}/live/start")
async def live_start(session_id: str, body: dict = Body(default={})):
    host = body.get("host", "127.0.0.1")
    port = int(body.get("port", GSMTAP_PORT))
    try:
        assert_local_host(host)  # restrict UDP egress to loopback / private LAN (anti-SSRF)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not (1 <= port <= 65535):
        raise HTTPException(400, "port invalide")
    await live.start(session_id, host, port)
    return live.status(session_id)


@api.post("/sessions/{session_id}/live/stop")
async def live_stop(session_id: str):
    await live.stop(session_id)
    return live.status(session_id)


@api.get("/sessions/{session_id}/live/status")
async def live_status(session_id: str):
    return live.status(session_id)


# ---------------- Real-time GPS (browser posts points; gpsd fallback) ----------------
def _read_gpsd(host="127.0.0.1", port=2947, timeout=1.5):
    try:
        s = socket.create_connection((host, port), timeout=timeout)
        s.sendall(b'?WATCH={"enable":true,"json":true};\n')
        s.settimeout(timeout)
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            try:
                chunk = s.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            buf += chunk
            for line in buf.split(b"\n"):
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("class") == "TPV" and obj.get("lat") is not None:
                    s.close()
                    return {"available": True, "source": "gpsd", "lat": obj["lat"],
                            "lon": obj["lon"], "alt": obj.get("alt"),
                            "speed": obj.get("speed"), "accuracy_m": obj.get("eph")}
        s.close()
    except Exception:
        pass
    return {"available": False, "source": "gpsd"}


@api.get("/gps/live")
def gps_live():
    """Best-effort local gpsd fix. Returns available=false where gpsd is absent."""
    return _read_gpsd()


# ---------------- grgsm_livemon (real RTL-SDR -> Wireshark) ----------------
@api.get("/capture/tools")
def capture_tools():
    return {
        "livemon_binary": livemon_binary(),
        "livemon_available": livemon_binary() is not None,
        "hardware_ready": hardware_ready(),
        "wireshark": shutil.which("wireshark") is not None or shutil.which("tshark") is not None,
        "gsmtap_port": GSMTAP_PORT,
        "wireshark_hint": f'wireshark -k -Y gsmtap -i lo   # (filtre "gsmtap", UDP {GSMTAP_PORT})',
    }


@api.post("/sessions/{session_id}/livemon/start")
async def livemon_start(session_id: str, body: dict = Body(default={})):
    if not hardware_ready():
        raise HTTPException(400, "Matériel RTL-SDR absent — grgsm_livemon nécessite un RTL-SDR local")
    if not livemon_binary():
        raise HTTPException(400, "grgsm_livemon introuvable (gr-gsm non installé)")
    try:
        return await livemon.start(session_id, arfcn=body.get("arfcn"),
                                   freq_mhz=body.get("freq_mhz"), gain=body.get("gain"))
    except Exception as e:
        raise HTTPException(400, str(e))


@api.post("/sessions/{session_id}/livemon/stop")
async def livemon_stop(session_id: str):
    await livemon.stop(session_id)
    return livemon.status(session_id)


@api.get("/sessions/{session_id}/livemon/status")
async def livemon_status(session_id: str):
    return livemon.status(session_id)


# ---------------- Live GSMTAP frames (captured from UDP 4729, shown in the UI) ----------------
@api.get("/capture/frames")
async def capture_frames(since: int = 0, limit: int = 500):
    return gsmtap_capture.frames(since=since, limit=limit)


@api.post("/capture/frames/clear")
async def capture_frames_clear():
    gsmtap_capture.clear()
    return {"ok": True}


# ---------------- Spectrum / frequency rendering (real-time) ----------------
@api.get("/sessions/{session_id}/spectrum")
async def spectrum(session_id: str, window: int = 500):
    obs = await db.observations.find({"session_id": session_id}, {"_id": 0}) \
        .sort("timestamp", -1).to_list(window)
    bins = {}
    for o in obs:
        a = o["arfcn"]
        if a not in bins:
            bins[a] = {"arfcn": a, "frequency_mhz": o.get("frequency_mhz") or arfcn_freq_dl(a),
                       "band": o.get("band") or arfcn_band(a), "operator": o.get("operator", ""),
                       "cell_id": o.get("cell_id"), "lac": o.get("lac"),
                       "power_dbm": o["power_dbm"], "last_seen": o["timestamp"],
                       "count": 0, "peak_dbm": o["power_dbm"]}
        b = bins[a]
        b["count"] += 1
        b["peak_dbm"] = max(b["peak_dbm"], o["power_dbm"])
    out = sorted(bins.values(), key=lambda x: x["frequency_mhz"])
    return {"timestamp": now_iso(), "sample_size": len(obs), "bins": out}


# ---------------- Rogue BTS threat detection (user-scanned cells only) ----------------
@api.get("/sessions/{session_id}/threats")
async def session_threats(session_id: str):
    return await threatmod.assess_session_threats(db, session_id)


@api.get("/correlations/campaign")
async def campaign_correlation():
    """Cross-session correlation over ALL sessions (persistence, mobile IMSI-catcher,
    campaign-wide threat aggregation)."""
    return await threatmod.assess_campaign(db)


# ---------------- Threat detection config (user-tunable weights & thresholds) ----------------
@api.get("/threat/config")
async def threat_config_get():
    return await threatmod.get_threat_config(db)


@api.post("/threat/config")
async def threat_config_set(body: dict = Body(...)):
    return await threatmod.save_threat_config(db, body)


@api.post("/threat/config/reset")
async def threat_config_reset():
    return await threatmod.reset_threat_config(db)


# ---------------- Temporal replay timeline ----------------
@api.get("/timeline")
async def timeline_all():
    return await threatmod.build_timeline(db, session_id=None)


@api.get("/sessions/{session_id}/timeline")
async def timeline_session(session_id: str):
    return await threatmod.build_timeline(db, session_id=session_id)


# ---------------- Community / crowdsourced merged base ----------------
@api.get("/community/map")
async def community_map():
    return await threatmod.community_map(db)


# ---------------- S XTRIX S connector (real cell data source) ----------------
@api.get("/xtrix/status")
async def xtrix_status():
    from xtrix import _public_config
    return await _public_config(await xtrix.get_config())


@api.post("/xtrix/config")
async def xtrix_config(body: dict = Body(...)):
    base_url = (body.get("base_url") or "").strip()
    email = (body.get("email") or "").strip()
    password = body.get("password") or ""
    if not base_url or not email or not password:
        raise HTTPException(400, "base_url, email et password requis")
    try:
        return await xtrix.connect(base_url, email, password)
    except Exception as e:
        raise HTTPException(400, str(e))


@api.delete("/xtrix/config")
async def xtrix_config_delete():
    for sid in list(xtrix.sync_manager._tasks.keys()):
        await xtrix.sync_manager.stop(sid)
    return await xtrix.disconnect()


@api.post("/sessions/{session_id}/xtrix/sync")
async def xtrix_sync(session_id: str):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    try:
        return await xtrix.sync_session(session_id)
    except Exception as e:
        raise HTTPException(400, str(e))


@api.post("/xtrix/autosync")
async def xtrix_autosync(body: dict = Body(...)):
    session_id = body.get("session_id")
    if not session_id:
        raise HTTPException(400, "session_id requis")
    if body.get("enabled"):
        if not await xtrix.get_config():
            raise HTTPException(400, "S XTRIX S non configuré")
        await xtrix.sync_manager.start(session_id, int(body.get("interval", 15)))
    else:
        await xtrix.sync_manager.stop(session_id)
    return xtrix.sync_manager.status(session_id)


@api.get("/xtrix/autosync")
async def xtrix_autosync_status(session_id: str):
    return xtrix.sync_manager.status(session_id)


@api.get("/xtrix/realtime")
async def xtrix_realtime_status():
    return await xtrix.realtime_status()


@api.post("/xtrix/realtime")
async def xtrix_realtime(body: dict = Body(...)):
    try:
        return await xtrix.set_realtime(bool(body.get("enabled")),
                                        interval=int(body.get("interval", 10)),
                                        session_id=body.get("session_id"))
    except Exception as e:
        raise HTTPException(400, str(e))


# ---------------- Crypto & integrity (LEGAL: hashing / chain-of-custody) ----------------
@api.post("/crypto/hash")
async def crypto_hash(body: dict = Body(...)):
    data = (body.get("data") or "")
    return crypto.hash_all(data.encode("utf-8"))


@api.post("/crypto/identify")
async def crypto_identify(body: dict = Body(...)):
    return crypto.identify_hash(body.get("value") or "")


@api.post("/crypto/verify")
async def crypto_verify(body: dict = Body(...)):
    art = await db.artifacts.find_one({"id": body.get("artifact_id")}, {"_id": 0})
    if not art:
        raise HTTPException(404, "Artefact introuvable")
    path = ARTIFACT_DIR / art["filename"]
    if not path.exists():
        raise HTTPException(404, "Fichier absent")
    h = crypto.file_hashes(str(path))
    expected = (body.get("expected") or "").strip().lower()
    algo = "sha512" if len(expected) == 128 else "sha256"
    computed = h[algo]
    return {"algo": algo, "computed": computed, "expected": expected,
            "match": bool(expected) and expected == computed, "size": h["size"]}


@api.get("/sessions/{session_id}/integrity")
async def session_integrity(session_id: str):
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session introuvable")
    artifacts = await db.artifacts.find({"session_id": session_id}, {"_id": 0}) \
        .sort("created_at", -1).to_list(200)
    items = []
    for a in artifacts:
        path = ARTIFACT_DIR / a["filename"]
        entry = {"filename": a["filename"], "type": a["type"], "packets": a.get("packets", 0),
                 "created_at": a.get("created_at"), "artifact_id": a["id"]}
        if path.exists():
            fh = crypto.file_hashes(str(path))
            entry.update({"size": fh["size"], "sha256": fh["sha256"], "sha512": fh["sha512"]})
        else:
            entry.update({"size": 0, "sha256": None, "sha512": None, "missing": True})
        items.append(entry)
    obs_n = await db.observations.count_documents({"session_id": session_id})
    cells_n = await db.cells.count_documents({"session_ids": session_id})
    events_n = await db.events.count_documents({"session_id": session_id})
    manifest = {
        "session_id": session_id, "session_name": s.get("name"),
        "created_at": s.get("created_at"), "generated_at": now_iso(),
        "observations": obs_n, "cells": cells_n, "events": events_n,
        "artifacts": items,
    }
    manifest_json = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
    manifest_sha256 = crypto.hash_all(manifest_json.encode("utf-8"))["sha256"]
    return {"manifest": manifest, "manifest_sha256": manifest_sha256}


# ---------------- Compare sessions ----------------
@api.get("/compare")
async def compare(session_a: str, session_b: str):
    a = await db.cells.find({"session_ids": session_a}, {"_id": 0, "point_stats": 0}).to_list(3000)
    b = await db.cells.find({"session_ids": session_b}, {"_id": 0, "point_stats": 0}).to_list(3000)
    ka = {c["cell_key"] for c in a}
    kb = {c["cell_key"] for c in b}
    return {
        "session_a": session_a, "session_b": session_b,
        "count_a": len(a), "count_b": len(b),
        "common": sorted(ka & kb),
        "only_a": sorted(ka - kb),
        "only_b": sorted(kb - ka),
        "cells_a": {c["cell_key"]: c for c in a},
        "cells_b": {c["cell_key"]: c for c in b},
    }


app.include_router(api)
app.add_middleware(
    CORSMiddleware, allow_credentials=False,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"], allow_headers=["*"],
)


@app.on_event("startup")
async def resume_realtime_sync():
    try:
        await xtrix.resume_on_startup()
    except Exception as e:
        logger.warning("Reprise auto-sync S XTRIX impossible: %s", e)
    try:
        await gsmtap_capture.start()
    except Exception as e:
        logger.warning("Capture GSMTAP (UDP 4729) indisponible: %s", e)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
