import os
import time
import json
import socket
import shutil
import asyncio
import logging
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import FastAPI, APIRouter, HTTPException, UploadFile, File, Body, Form, Request
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse, Response
from starlette.middleware.cors import CORSMiddleware

from db import db, client, now_iso, ARTIFACT_DIR
from models import (Session, SessionCreate, MeasurementPoint, MeasurementPointCreate,
                    Artifact)
from scan_engine import (manager, ingest_observation, detect_rtlsdr, hardware_ready,
                         detect_raw, SCAN_DIAG, DEVICE_HOLDERS)
from diagnostics import radio_report
from importers import parse_content
from pcap import write_pcap, GSMTAP_PORT
from gsm_decoder import decode_gsmtap, transcribe_cell, transcript_line, cell_transcript_text
from livemon import livemon, livemon_binary
from sdcch import sdcch
from sweeper import sweeper
import grgsm_decode
from grgsm_decode import decoder
from iq_capture import iq_capture
from version import APP_VERSION, BUILD_DATE, FEATURES
from capture import capture as gsmtap_capture
from gsm_decoder import arfcn_band, arfcn_freq_dl
import integrity as crypto
import threat as threatmod
from threats_live import build_live_threats
import xtrix

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = FastAPI(title="SDR Passive Recon")
api = APIRouter(prefix="/api")


# ---------------- Health / Hardware ----------------
@api.get("/")
async def root():
    return {"message": "SDR Passive Recon API", "status": "ok"}


@api.get("/version")
async def version():
    return {"version": APP_VERSION, "build_date": BUILD_DATE, "features": FEATURES}


@api.get("/hardware")
async def hardware():
    rtl = await asyncio.to_thread(detect_rtlsdr)
    grgsm = shutil.which("grgsm_scanner") is not None
    ws = shutil.which("wireshark") is not None or shutil.which("tshark") is not None
    can_hw = rtl and grgsm
    return {
        "rtl_sdr": {
            "detected": rtl,
            "adapter": "RTL-SDR matériel (gr-gsm)" if rtl else "Aucun RTL-SDR",
            "note": "RTL-SDR prêt" if rtl else "Aucun matériel détecté — importer une capture ou connecter S XTRIX S",
            "raw": detect_raw(),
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


async def _release_hardware(session_id: str):
    """Stop everything that holds the RTL-SDR (or feeds the DB) for this session."""
    await manager.stop(session_id)
    if sweeper.status().get("session_id") == session_id:
        await sweeper.stop()
    await livemon.stop(session_id)
    if sdcch.status().get("session_id") == session_id:
        await sdcch.stop()
    if decoder.status().get("session_id") == session_id:
        await decoder.stop()
    if gsmtap_capture.ingest_state().get("session_id") == session_id:
        gsmtap_capture.set_ingest(None)


def _device_busy(own: str):
    """Detail of the RTL-SDR holders other than `own`, or None if free."""
    others = sorted(DEVICE_HOLDERS - {own})
    if not others:
        return None
    return (f"Clé RTL-SDR occupée par : {', '.join(others)} — arrêtez le balayage / "
            "le scan / la capture SDCCH d'abord")


@api.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    await _release_hardware(session_id)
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
    if not await asyncio.to_thread(hardware_ready):
        raise HTTPException(400, "Scan live impossible : aucun RTL-SDR détecté dans cet environnement. "
                                 "Importez une capture réelle ou connectez / synchronisez S XTRIX S.")
    busy = _device_busy("scan")
    if busy:
        raise HTTPException(400, busy)
    await db.sessions.update_one({"id": session_id},
                                 {"$set": {"status": "running", "started_at": now_iso()}})
    await manager.start(session_id)
    return {"status": "running"}


@api.post("/sessions/{session_id}/stop")
async def stop_session(session_id: str):
    await _release_hardware(session_id)
    await db.sessions.update_one({"id": session_id},
                                 {"$set": {"status": "stopped", "stopped_at": now_iso()}})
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
    docs = await db.observations.find({"cell_key": cell_key, "power_dbm": {"$ne": None}},
                                      {"_id": 0, "timestamp": 1, "power_dbm": 1}) \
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
        packets.append({"arfcn": o["arfcn"], "power_dbm": o.get("power_dbm"), "frame_number": i * 51,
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
    media = {"pcap": "application/vnd.tcpdump.pcap", "speech-wav": "audio/wav"}.get(
        art.get("type"), "application/octet-stream")
    return FileResponse(str(path), media_type=media, filename=art["filename"])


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
    if not await asyncio.to_thread(hardware_ready):
        raise HTTPException(400, "Matériel RTL-SDR absent — grgsm_livemon nécessite un RTL-SDR local")
    if not livemon_binary():
        raise HTTPException(400, "grgsm_livemon introuvable (gr-gsm non installé)")
    busy = _device_busy("livemon")
    if busy:
        raise HTTPException(400, busy)
    try:
        st = await livemon.start(session_id, arfcn=body.get("arfcn"),
                                 freq_mhz=body.get("freq_mhz"), gain=body.get("gain"))
    except Exception as e:
        raise HTTPException(400, str(e))
    # Real frames are useless if they stay in the buffer: feed them to the session.
    gsmtap_capture.set_ingest(session_id)
    return st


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


@api.get("/capture/si")
async def capture_si():
    """Observed SI parameters per ARFCN (neighbours, ciphering, CRO, barred…)."""
    return {"arfcns": gsmtap_capture.si_snapshot()}


@api.get("/capture/alerts")
async def capture_alerts():
    """Immediate A5/0 (unencrypted traffic) alerts from real Cipher Mode frames."""
    return gsmtap_capture.alerts()


# ---------------- SDCCH capture (real A5 ciphering) ----------------
@api.post("/sessions/{session_id}/sdcch/start")
async def sdcch_start(session_id: str, body: dict = Body(default={})):
    if not await db.sessions.find_one({"id": session_id}, {"_id": 0}):
        raise HTTPException(404, "Session introuvable")
    if not await asyncio.to_thread(hardware_ready):
        raise HTTPException(400, "Matériel RTL-SDR absent — la capture SDCCH nécessite "
                                 "un RTL-SDR local et gr-gsm")
    if not body.get("arfcn"):
        raise HTTPException(400, "ARFCN requis")
    try:
        st = await sdcch.start(session_id, arfcn=body["arfcn"],
                               seconds=body.get("seconds", 20),
                               mode=body.get("mode", "auto"),
                               timeslots=body.get("timeslots"),
                               gain=body.get("gain"),
                               samp_rate=int(body.get("samp_rate", 1000000)))
    except Exception as e:
        raise HTTPException(400, str(e))
    gsmtap_capture.set_ingest(session_id)
    return st


@api.post("/sessions/{session_id}/sdcch/stop")
async def sdcch_stop(session_id: str):
    return await sdcch.stop()


@api.get("/sessions/{session_id}/sdcch/status")
async def sdcch_status(session_id: str):
    return sdcch.status()


# ---------------- Automatic ARFCN sweep (livemon hopping) ----------------
@api.post("/sessions/{session_id}/sweep/start")
async def sweep_start(session_id: str, body: dict = Body(default={})):
    if not await db.sessions.find_one({"id": session_id}, {"_id": 0}):
        raise HTTPException(404, "Session introuvable")
    if not await asyncio.to_thread(hardware_ready):
        raise HTTPException(400, "Matériel RTL-SDR absent — le balayage automatique nécessite "
                                 "un RTL-SDR local et gr-gsm")
    try:
        st = await sweeper.start(session_id,
                                 source=body.get("source", "auto"),
                                 band=body.get("band"),
                                 arfcns=body.get("arfcns"),
                                 dwell_s=body.get("dwell_s", 20),
                                 mode=body.get("mode", "loop"),
                                 skip_silent=body.get("skip_silent", True),
                                 silent_after_s=body.get("silent_after_s", 8),
                                 sdcch_auto=body.get("sdcch_auto", False),
                                 sdcch_seconds=body.get("sdcch_seconds", 20),
                                 gain=body.get("gain"),
                                 freqs=body.get("freqs"),
                                 freq_start=body.get("freq_start"),
                                 freq_end=body.get("freq_end"),
                                 freq_step_khz=body.get("freq_step_khz", 200))
    except Exception as e:
        raise HTTPException(400, str(e))
    return st


@api.post("/sessions/{session_id}/sweep/stop")
async def sweep_stop(session_id: str):
    return await sweeper.stop()


@api.get("/sessions/{session_id}/sweep/status")
async def sweep_status(session_id: str):
    return sweeper.status()


# ---------------- grgsm_decode (file decoding: BCCH / SDCCH / TCH) ----------------
@api.get("/decode/tools")
async def decode_tools():
    st = decoder.status()
    return {"grgsm_decode": st["grgsm_decode"], "ffmpeg": st["ffmpeg"],
            "modes": list(grgsm_decode.MODES), "codecs": list(grgsm_decode.CODECS),
            "subslot_modes": list(grgsm_decode.SUBSLOT_MODES),
            "tch_modes": list(grgsm_decode.TCH_MODES),
            "capture_dir": str(grgsm_decode.CAPTURE_DIR),
            "extensions": {"cfile": sorted(grgsm_decode.CFILE_EXT),
                           "bursts": sorted(grgsm_decode.BURST_EXT),
                           "raw": sorted(grgsm_decode.RAW_EXT)}}


@api.get("/decode/files")
async def decode_files():
    local = grgsm_decode.list_inputs()
    durable = await grgsm_decode.list_uploads()
    names = {f["name"] for f in local}
    merged = local + [d for d in durable if d["name"] not in names]
    return {"files": merged, "capture_dir": str(grgsm_decode.CAPTURE_DIR)}


@api.post("/decode/upload/chunk")
async def decode_upload_chunk(file: UploadFile = File(...), upload_id: str = Form(...),
                              index: int = Form(...), total: int = Form(...),
                              filename: str = Form(...)):
    """Chunked upload (large cfiles cannot pass the proxy in one request).

    Chunks are staged in MongoDB (shared by every replica, never on the ephemeral
    pod) and the completed file is stored durably in Emergent object storage;
    decoding pulls it back to a local path on demand.
    """
    try:
        name = grgsm_decode.safe_name(filename)
        uid = grgsm_decode.safe_name(upload_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if grgsm_decode.classify(name) == "unknown":
        raise HTTPException(400, "Extension non supportée (cfile / bursts / IQ brut)")
    idx, tot = int(index), int(total)
    chunk = await file.read()
    await db.decode_upload_chunks.update_one(
        {"upload_id": uid, "index": idx},
        {"$set": {"upload_id": uid, "index": idx, "data": chunk,
                  "created_at": datetime.now(timezone.utc)}}, upsert=True)
    if idx < tot - 1:
        return {"received": len(chunk), "index": idx, "total": tot, "done": False}
    parts = await db.decode_upload_chunks.find(
        {"upload_id": uid, "index": {"$lt": tot}}, {"_id": 0, "data": 1}).sort("index", 1).to_list(tot)
    if len(parts) != tot:
        raise HTTPException(400, "Téléversement incomplet — recommencez l'envoi du fichier")
    data = b"".join(p["data"] for p in parts)
    await db.decode_upload_chunks.update_many(
        {"upload_id": uid}, {"$set": {"data": b"", "assembled": True}})
    try:
        rec = await grgsm_decode.store_upload(name, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"received": len(data), "done": True, "filename": rec["name"],
            "size": rec["size"], "kind": rec["kind"], "stored": rec["stored"]}


@api.delete("/decode/files/{name}")
async def decode_delete_file(name: str):
    removed = await grgsm_decode.delete_upload(name)
    try:
        path = grgsm_decode.resolve_input(name)
        path.unlink()
        removed = True
    except ValueError:
        pass
    except OSError as e:
        raise HTTPException(400, f"Suppression impossible : {e}")
    if not removed:
        raise HTTPException(404, "Fichier introuvable")
    return {"deleted": grgsm_decode.safe_name(name)}


@api.post("/sessions/{session_id}/decode/start")
async def decode_start(session_id: str, body: dict = Body(default={})):
    if not await db.sessions.find_one({"id": session_id}, {"_id": 0}):
        raise HTTPException(404, "Session introuvable")
    try:
        return await decoder.start(session_id,
                                   file=body.get("file"),
                                   mode=body.get("mode", "BCCH"),
                                   timeslots=body.get("timeslots") or [0],
                                   subslot=body.get("subslot"),
                                   arfcn=body.get("arfcn"),
                                   freq_mhz=body.get("freq_mhz"),
                                   samp_rate=body.get("samp_rate", 1000000),
                                   ppm=body.get("ppm", 0),
                                   a5=body.get("a5", 1),
                                   kc=body.get("kc"),
                                   codec=body.get("codec", "FR"),
                                   sub_channel=body.get("sub_channel", 0),
                                   multi_rate=body.get("multi_rate"),
                                   voice_boundary=body.get("voice_boundary", False),
                                   verbose=body.get("verbose", True),
                                   print_bursts=body.get("print_bursts", False))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/sessions/{session_id}/decode/stop")
async def decode_stop(session_id: str):
    return await decoder.stop()


@api.get("/sessions/{session_id}/decode/status")
async def decode_status(session_id: str):
    return decoder.status()


# ---------------- IQ capture → .cfile (RTL-SDR recording for the decoder) --------
@api.post("/decode/capture/start")
async def decode_capture_start(body: dict = Body(default={})):
    try:
        return await iq_capture.start(
            arfcn=body.get("arfcn"),
            freq_mhz=body.get("freq_mhz"),
            seconds=body.get("seconds", 20),
            samp_rate=body.get("samp_rate", 1000000),
            gain=body.get("gain"),
            name=body.get("name"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/decode/capture/stop")
async def decode_capture_stop():
    return await iq_capture.stop()


@api.get("/decode/capture/status")
async def decode_capture_status():
    return iq_capture.status()


# ---------------- Cipher history (per-cell A5 timeline / downgrade tracking) ----
@api.get("/cipher/timeline")
async def cipher_timeline(session_id: str = None):
    import cipher_history
    return await cipher_history.timeline(session_id)


@api.delete("/cipher/timeline")
async def cipher_timeline_clear(session_id: str = None):
    import cipher_history
    return await cipher_history.clear(session_id)


# ---------------- Paging detector (SDR-Detector style) --------------------------
@api.get("/paging")
async def paging_summary():
    import paging as paging_mod
    return paging_mod.paging.summary()


@api.post("/paging/threshold")
async def paging_threshold(body: dict = Body(...)):
    import paging as paging_mod
    paging_mod.paging.set_threshold(body.get("value", 120))
    return paging_mod.paging.summary()


@api.delete("/paging")
async def paging_clear():
    import paging as paging_mod
    paging_mod.paging.clear()
    return {"cleared": True}


# ---------------- Multi-receiver (multi-dongle + wideband channeliser) -----------
@api.get("/multirx/status")
async def multirx_status():
    import multirx
    return multirx.multirx.status()


@api.post("/multirx/start")
async def multirx_start(body: dict = Body(default={})):
    import multirx
    try:
        return await multirx.multirx.start(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/multirx/stop")
async def multirx_stop():
    import multirx
    return await multirx.multirx.stop()


# ---------------- TETRA downlink monitor (tetra-kit wrapper) ---------------------
@api.get("/tetra/status")
async def tetra_status():
    from tetra import tetra
    return tetra.status()


@api.post("/tetra/start")
async def tetra_start(body: dict = Body(default={})):
    from tetra import tetra
    try:
        return await tetra.start(
            freq_mhz=body.get("freq_mhz"),
            device=str(body.get("device", "0")),
            gain=body.get("gain"),
            samp_rate=body.get("samp_rate"),
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/tetra/stop")
async def tetra_stop():
    from tetra import tetra
    return await tetra.stop()


@api.get("/tetra/voices")
async def tetra_voices():
    from tetra import tetra
    return tetra.voices()


@api.get("/tetra/voice/{name}")
async def tetra_voice(name: str):
    from tetra import tetra
    p = tetra.voice_path(name)
    if not p:
        raise HTTPException(404, "fichier introuvable")
    return FileResponse(str(p), media_type="audio/wav", filename=p.name)


# ---------------- IMSI / TMSI catcher (native port of 95M730c) -------------------
@api.get("/imsi")
async def imsi_list():
    import imsi_catcher
    return imsi_catcher.imsi_catcher.summary()


@api.delete("/imsi")
async def imsi_clear():
    import imsi_catcher
    imsi_catcher.imsi_catcher.clear()
    await db.imsi_observations.delete_many({})
    return imsi_catcher.imsi_catcher.summary()


# ---------------- Broadband RF detector (RF Protocol Database) -------------------
@api.get("/rf/stats")
async def rf_stats():
    import rf_detector
    return rf_detector.stats()


@api.get("/rf/protocols")
async def rf_protocols(q: str = "", category: str = "", manufacturer: str = "",
                       modulation: str = "", band: str = "", limit: int = 200):
    import rf_detector
    return rf_detector.search(q, category, manufacturer, modulation, band, limit)


@api.get("/rf/sweep/status")
async def rf_sweep_status():
    import rf_detector
    return rf_detector.sweeper.status()


@api.post("/rf/sweep/start")
async def rf_sweep_start(body: dict = Body(default={})):
    import rf_detector
    try:
        return await rf_detector.sweeper.start(
            band=body.get("band", "ism433"),
            lo_mhz=body.get("lo_mhz"), hi_mhz=body.get("hi_mhz"),
            bin_khz=float(body.get("bin_khz", 10.0)),
            gain=body.get("gain"),
            peak_db=float(body.get("peak_db", 8.0)),
            device=body.get("device", "rtl-sdr"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/rf/sweep/stop")
async def rf_sweep_stop():
    import rf_detector
    return await rf_detector.sweeper.stop()


@api.post("/rf/rtl433")
async def rf_rtl433(body: dict = Body(default={})):
    import rf_detector
    try:
        return await rf_detector.rtl433_scan(body.get("freq_mhz"), body.get("duration_s", 8))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------- Local AI assistant (Ollama) -----------------------------------
@api.get("/ai/status")
async def ai_status():
    import ai_assistant
    return await ai_assistant.status()


@api.post("/ai/config")
async def ai_config(body: dict = Body(default={})):
    import ai_assistant
    try:
        return await ai_assistant.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/ai/chat")
async def ai_chat(body: dict = Body(default={})):
    import ai_assistant
    msg = (body.get("message") or "").strip()
    if not msg:
        raise HTTPException(400, "message vide")
    try:
        return await ai_assistant.chat(body.get("session_id"), msg, body.get("history"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/ai/analyze")
async def ai_analyze(body: dict = Body(default={})):
    import ai_assistant
    try:
        return await ai_assistant.analyze(body.get("session_id"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/ai/action")
async def ai_action(body: dict = Body(default={})):
    import ai_assistant
    action = body.get("action") or {}
    if not action.get("action_type"):
        raise HTTPException(400, "action invalide")
    return await ai_assistant.execute_action(action, body.get("session_id"))


# ---------------- Station 24/7 (watchdog + webhook alerts) -----------------------
@api.get("/station/status")
async def station_status():
    import station
    return await station.station.status()


@api.post("/station/config")
async def station_config(body: dict = Body(default={})):
    import station
    try:
        return await station.station.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/station/test")
async def station_test():
    import station
    return await station.station.test()


@api.get("/station/events")
async def station_events(limit: int = 200):
    import station
    return await station.station.events(limit)


# ---------------- KrakenSDR direction finding -----------------------------------
@api.get("/kraken/status")
async def kraken_status():
    import kraken
    return await kraken.kraken.status()


@api.post("/kraken/config")
async def kraken_config(body: dict = Body(default={})):
    import kraken
    try:
        return await kraken.kraken.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.get("/kraken/bearings")
async def kraken_bearings(limit: int = 300):
    import kraken
    return kraken.kraken.bearings(limit)


@api.get("/kraken/fix")
async def kraken_fix():
    import kraken
    return kraken.kraken.compute_fix()


@api.post("/kraken/doa")
async def kraken_doa(body: dict = Body(default={})):
    """Ingest a DoA bearing (Full-POST from krakensdr_doa or a simple JSON)."""
    import kraken
    rec = await kraken.kraken.ingest(body, source="post")
    return {"accepted": rec is not None, "bearing": rec}


@api.delete("/kraken/bearings")
async def kraken_clear():
    import kraken
    return await kraken.kraken.clear()


# ---------------- SIGINT / RF Map (multi-protocol detections + RSSI triangulation) ----------------
@api.get("/sigint/detections")
async def sigint_detections(limit: int = 500, protocol: str = None, session_id: str = None):
    from sigint_scan import sigint
    return await sigint.detections(limit=limit, protocol=protocol, session_id=session_id)


@api.get("/sigint/plugins")
async def sigint_plugins():
    from sigint_scan import sigint
    return sigint.plugin_list()


@api.post("/sigint/ingest")
async def sigint_ingest(body: dict = Body(default={})):
    from sigint_scan import sigint
    det = body.get("detection") or body
    rec = await sigint.ingest(det, body.get("session_id"))
    return {"accepted": rec is not None, "detection": rec}


@api.post("/sigint/scan")
async def sigint_scan_run(body: dict = Body(default={})):
    from sigint_scan import sigint
    plugin = body.get("plugin")
    if not plugin:
        raise HTTPException(400, "plugin requis")
    try:
        return await sigint.scan(plugin, body.get("params") or {}, body.get("session_id"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/sigint/triangulate")
async def sigint_triangulate(body: dict = Body(default={})):
    from sigint_scan import sigint
    proto = body.get("protocol")
    key = body.get("key")
    if not proto or not key:
        raise HTTPException(400, "protocol et key requis")
    return await sigint.triangulate(proto, key, body.get("session_id"),
                                    p0=float(body.get("p0", -40.0)),
                                    n_exp=float(body.get("n_exp", 2.5)))


@api.delete("/sigint/detections")
async def sigint_clear():
    from sigint_scan import sigint
    return await sigint.clear()


# ---------------- GopherTrunk (digital trunked-radio scanner bridge) ----------------
@api.get("/gophertrunk/status")
async def gophertrunk_status():
    from gophertrunk import gophertrunk
    return await gophertrunk.status()


@api.post("/gophertrunk/config")
async def gophertrunk_config(body: dict = Body(default={})):
    from gophertrunk import gophertrunk
    try:
        return await gophertrunk.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/gophertrunk/start")
async def gophertrunk_start():
    from gophertrunk import gophertrunk
    try:
        return await gophertrunk.start()
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/gophertrunk/stop")
async def gophertrunk_stop():
    from gophertrunk import gophertrunk
    return await gophertrunk.stop()


@api.get("/gophertrunk/calls")
async def gophertrunk_calls(limit: int = 100):
    from gophertrunk import gophertrunk
    try:
        return await gophertrunk.calls(limit)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.get("/gophertrunk/systems")
async def gophertrunk_systems():
    from gophertrunk import gophertrunk
    return await gophertrunk.systems()


@api.get("/gophertrunk/talkgroups")
async def gophertrunk_talkgroups():
    from gophertrunk import gophertrunk
    return await gophertrunk.talkgroups()


@api.get("/gophertrunk/calls/{call_id}/audio")
async def gophertrunk_audio(call_id: str):
    from gophertrunk import gophertrunk
    try:
        content, ctype = await gophertrunk.recording(call_id)
    except Exception as e:
        raise HTTPException(404, f"Enregistrement indisponible : {str(e)[:120]}")
    return Response(content=content, media_type=ctype)


# ---------------- GopherTrunk talkgroup geolocation (live map) ----------------
@api.get("/gophertrunk/tg-locations")
async def gophertrunk_tg_locations():
    from gophertrunk import gophertrunk
    return {"locations": await gophertrunk.get_tg_locations()}


@api.post("/gophertrunk/tg-locations")
async def gophertrunk_set_tg_location(body: dict = Body(default={})):
    from gophertrunk import gophertrunk
    tg = body.get("tg") if body.get("tg") is not None else body.get("talkgroup")
    if tg is None or body.get("lat") is None or body.get("lon") is None:
        raise HTTPException(400, "tg, lat et lon requis")
    try:
        return {"locations": await gophertrunk.set_tg_location(tg, body["lat"], body["lon"], body.get("label", ""))}
    except (TypeError, ValueError):
        raise HTTPException(400, "lat/lon invalides")


@api.delete("/gophertrunk/tg-locations/{tg}")
async def gophertrunk_del_tg_location(tg: str):
    from gophertrunk import gophertrunk
    return {"locations": await gophertrunk.delete_tg_location(tg)}


# ---------------- SDR backends (wideband: HackRF / USRP / bladeRF …) ----------------
@api.get("/sdr/backends")
async def sdr_backends_list():
    import sdr_backends
    return sdr_backends.detect_backends()


# ---------------- ADS-B aviation (1090 MHz, dump1090) ----------------
@api.get("/adsb/status")
async def adsb_status():
    import adsb
    return adsb.adsb.status()


@api.get("/adsb/aircraft")
async def adsb_aircraft():
    import adsb
    return adsb.adsb.data()


@api.post("/adsb/start")
async def adsb_start(body: dict = Body(default={})):
    import adsb
    try:
        return await adsb.adsb.start(gain=body.get("gain"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/adsb/stop")
async def adsb_stop():
    import adsb
    return await adsb.adsb.stop()


@api.post("/adsb/ingest")
async def adsb_ingest(body: dict = Body(default={})):
    import adsb
    return adsb.adsb.ingest(body)


@api.delete("/adsb/aircraft")
async def adsb_clear():
    import adsb
    return adsb.adsb.clear()


# ---------------- AIS maritime (162 MHz, rtl_ais + pyais) ----------------
@api.get("/ais/status")
async def ais_status():
    import ais
    return ais.ais.status()


@api.get("/ais/ships")
async def ais_ships():
    import ais
    return ais.ais.data()


@api.post("/ais/start")
async def ais_start(body: dict = Body(default={})):
    import ais
    try:
        return await ais.ais.start(gain=body.get("gain"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/ais/stop")
async def ais_stop():
    import ais
    return await ais.ais.stop()


@api.post("/ais/ingest")
async def ais_ingest(body: dict = Body(default={})):
    import ais
    return ais.ais.ingest(body)


@api.delete("/ais/ships")
async def ais_clear():
    import ais
    return ais.ais.clear()


# ---------------- Wideband spectrum occupancy survey ----------------
@api.get("/survey/status")
async def survey_status():
    import spectrum_survey
    return spectrum_survey.survey.status()


@api.get("/survey/data")
async def survey_data():
    import spectrum_survey
    return spectrum_survey.survey.data()


@api.post("/survey/start")
async def survey_start(body: dict = Body(default={})):
    import spectrum_survey
    try:
        return await spectrum_survey.survey.start(
            device=body.get("device", "rtl-sdr"), band=body.get("band"),
            lo_mhz=body.get("lo_mhz"), hi_mhz=body.get("hi_mhz"),
            bin_khz=float(body.get("bin_khz", 50.0)), gain=body.get("gain"),
            peak_db=float(body.get("peak_db", 8.0)))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/survey/stop")
async def survey_stop():
    import spectrum_survey
    return await spectrum_survey.survey.stop()


@api.post("/survey/ingest")
async def survey_ingest(body: dict = Body(default={})):
    import spectrum_survey
    return spectrum_survey.survey.ingest(body)


# ---------------- GNSS L1 jamming / interference monitor ----------------
@api.get("/gnss/status")
async def gnss_status():
    import gnss
    return gnss.gnss.status()


@api.get("/gnss/data")
async def gnss_data(limit: int = 300):
    import gnss
    return gnss.gnss.data(limit=limit)


@api.post("/gnss/start")
async def gnss_start(body: dict = Body(default={})):
    import gnss
    try:
        return await gnss.gnss.start(gain=body.get("gain"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/gnss/stop")
async def gnss_stop():
    import gnss
    return await gnss.gnss.stop()


@api.post("/gnss/ingest")
async def gnss_ingest(body: dict = Body(default={})):
    import gnss
    return gnss.gnss.ingest(body)


# ---------------- BTS Guardian (anti-clone / anti-spoof, passif) ----------------
@api.get("/guardian/status")
async def guardian_status():
    import bts_guardian
    return await bts_guardian.status()


@api.get("/guardian/trusted")
async def guardian_trusted():
    import bts_guardian
    return await bts_guardian.list_trusted()


@api.post("/guardian/trust")
async def guardian_trust(body: dict = Body(default={})):
    import bts_guardian
    ck = body.get("cell_key")
    if not ck:
        raise HTTPException(400, "cell_key requis")
    try:
        return await bts_guardian.trust(ck)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.delete("/guardian/trusted/{cell_key}")
async def guardian_untrust(cell_key: str):
    import bts_guardian
    return await bts_guardian.untrust(cell_key)


@api.get("/guardian/evaluate")
async def guardian_evaluate():
    import bts_guardian
    return await bts_guardian.evaluate()


@api.post("/guardian/observe")
async def guardian_observe(body: dict = Body(default={})):
    import bts_guardian
    try:
        return await bts_guardian.observe(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.delete("/guardian/observed")
async def guardian_clear_observed():
    import bts_guardian
    return await bts_guardian.clear_observed()


# ---------------- Unified Tactical Tracker (fusion + Kalman + geofencing) ----------------
@api.get("/tracker/state")
async def tracker_state():
    import tracker
    return await tracker.tracker.state()


@api.get("/tracker/alerts")
async def tracker_alerts(limit: int = 50):
    import tracker
    return tracker.tracker.alerts(limit=limit)


@api.post("/tracker/ingest")
async def tracker_ingest(body: dict = Body(default={})):
    import tracker
    return await tracker.tracker.ingest(body)


@api.post("/tracker/config")
async def tracker_config(body: dict = Body(default={})):
    import tracker
    return await tracker.tracker.set_config(body)


@api.post("/tracker/lock")
async def tracker_lock(body: dict = Body(default={})):
    import tracker
    try:
        return await tracker.tracker.lock(body.get("track_id"), bool(body.get("locked", True)))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.get("/tracker/zones")
async def tracker_zones():
    import tracker
    return await tracker.tracker.zones()


@api.post("/tracker/zones")
async def tracker_add_zone(body: dict = Body(default={})):
    import tracker
    try:
        return await tracker.tracker.add_zone(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.delete("/tracker/zones/{zid}")
async def tracker_delete_zone(zid: str):
    import tracker
    return await tracker.tracker.delete_zone(zid)


@api.post("/tracker/analyze")
async def tracker_analyze(body: dict = Body(default={})):
    import tracker
    try:
        return await tracker.tracker.ai_analyze(body.get("track_id"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.delete("/tracker/tracks")
async def tracker_clear():
    import tracker
    return await tracker.tracker.clear()


@api.get("/tracker/history")
async def tracker_history(hours: float = 24.0):
    import tracker
    return await tracker.tracker.history(hours)


@api.delete("/tracker/history")
async def tracker_hide_history():
    import tracker
    return await tracker.tracker.hide_history()



# ---------------- TMSI tools: EAP-SIM/AKA decoder + MSISDN→TMSI mapper ----------------
@api.post("/tmsi/decode")
async def tmsi_decode(body: dict = Body(default={})):
    import eap_tmsi
    try:
        return eap_tmsi.decode(body.get("pseudonym", ""), body.get("key", ""),
                               body.get("key_format", "ascii"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/tmsi/encode")
async def tmsi_encode(body: dict = Body(default={})):
    import eap_tmsi
    try:
        ps = eap_tmsi.encode(body.get("imsi", ""), body.get("key", ""),
                             body.get("key_format", "ascii"),
                             int(body.get("tag", 0)), int(body.get("key_indicator", 0)))
        return {"pseudonym": ps}
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.get("/tmsi/map/status")
async def tmsi_map_status():
    from tmsi_mapper import tmsi_mapper
    return tmsi_mapper.status()


@api.get("/tmsi/map/live")
async def tmsi_map_live(limit: int = 120):
    from tmsi_mapper import tmsi_mapper
    return tmsi_mapper.live_feed(limit=limit)


@api.post("/tmsi/map/target")
async def tmsi_map_set_target(body: dict = Body(default={})):
    from tmsi_mapper import tmsi_mapper
    t = body.get("tmsi") if body.get("tmsi") is not None else body.get("value")
    if not t:
        raise HTTPException(400, "tmsi requis")
    try:
        return tmsi_mapper.set_target(t)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.delete("/tmsi/map/target")
async def tmsi_map_clear_target():
    from tmsi_mapper import tmsi_mapper
    return tmsi_mapper.clear_target()


@api.post("/tmsi/map/config")
async def tmsi_map_config(body: dict = Body(default={})):
    from tmsi_mapper import tmsi_mapper
    return await tmsi_mapper.set_config(body)


@api.post("/tmsi/map/round/start")
async def tmsi_map_start(body: dict = Body(default={})):
    from tmsi_mapper import tmsi_mapper
    try:
        return tmsi_mapper.start_round(body.get("note", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/tmsi/map/round/stop")
async def tmsi_map_stop():
    from tmsi_mapper import tmsi_mapper
    try:
        return tmsi_mapper.stop_round()
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/tmsi/map/observe")
async def tmsi_map_observe(body: dict = Body(default={})):
    from tmsi_mapper import tmsi_mapper
    v = body.get("tmsi") if body.get("tmsi") is not None else body.get("value")
    if not v:
        raise HTTPException(400, "tmsi requis")
    for x in (v if isinstance(v, list) else [v]):
        tmsi_mapper.observe(x)
    return tmsi_mapper.status()


@api.post("/tmsi/map/reset")
async def tmsi_map_reset():
    from tmsi_mapper import tmsi_mapper
    return tmsi_mapper.reset()


# ---------------- Counter-surveillance (TSCM: detect hostile scanners) ----------------
@api.get("/surveillance/status")
async def surveillance_status():
    from rf_surveillance import surveillance
    return await surveillance.status()


@api.post("/surveillance/config")
async def surveillance_config(body: dict = Body(default={})):
    from rf_surveillance import surveillance
    try:
        return await surveillance.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.get("/surveillance/detections")
async def surveillance_detections(limit: int = 300, type: str = None):
    from rf_surveillance import surveillance
    return await surveillance.detections(limit=limit, dtype=type)


@api.post("/surveillance/start")
async def surveillance_start():
    from rf_surveillance import surveillance
    try:
        return await surveillance.start()
    except ValueError as e:
        raise HTTPException(400, str(e))


@api.post("/surveillance/stop")
async def surveillance_stop():
    from rf_surveillance import surveillance
    return await surveillance.stop()


@api.post("/surveillance/ingest")
async def surveillance_ingest(body: dict = Body(default={})):
    from rf_surveillance import surveillance
    return await surveillance.analyze_batch(body.get("signals") or [], ts=body.get("ts"))


@api.delete("/surveillance/detections")
async def surveillance_clear():
    from rf_surveillance import surveillance
    return await surveillance.clear()


# ---------------- Signed field report (PDF / CSV) --------------------------------
@api.get("/sessions/{session_id}/report")
async def session_report(session_id: str, format: str = "pdf"):
    import report
    try:
        data = await report.gather(session_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    actor = {"email": "poste local", "role": "opérateur"}
    if format == "csv":
        content, filename, sha, sig = report.build_csv(data, actor)
        media = "text/csv; charset=utf-8"
    else:
        content, filename, sha, sig = report.build_pdf(data, actor)
        media = "application/pdf"
    return Response(content=content, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Report-SHA256": sha, "X-Report-Signature": sig,
    })


@api.post("/capture/ingest")
async def capture_ingest(body: dict = Body(default={})):
    """Turn the real GSMTAP frames (SI3) into observations/cells for a session."""
    enabled = bool(body.get("enabled", True))
    sid = body.get("session_id")
    if enabled:
        if not sid:
            raise HTTPException(400, "session_id requis pour activer l'ingestion")
        if not await db.sessions.find_one({"id": sid}, {"_id": 0}):
            raise HTTPException(404, "Session introuvable")
    return gsmtap_capture.set_ingest(sid if enabled else None)


# ---------------- Radio diagnostics (raw local command output) ----------------
@api.get("/diagnostics/radio")
async def diagnostics_radio():
    return await radio_report()


@api.get("/sessions/{session_id}/scan/diag")
async def scan_diagnostics(session_id: str):
    d = SCAN_DIAG.get(session_id) or {}
    return {"running": manager.is_running(session_id), "ts": d.get("ts"),
            "bands": d.get("bands", {})}


# ---------------- Spectrum / frequency rendering (real-time) ----------------
@api.get("/sessions/{session_id}/spectrum")
async def spectrum(session_id: str, window: int = 500):
    obs = await db.observations.find({"session_id": session_id}, {"_id": 0}) \
        .sort("timestamp", -1).to_list(window)
    bins = {}
    for o in obs:
        a = o["arfcn"]
        pw = o.get("power_dbm")
        if pw is None:
            continue  # niveau non observé : jamais remplacé par une valeur inventée
        if a not in bins:
            bins[a] = {"arfcn": a, "frequency_mhz": o.get("frequency_mhz") or arfcn_freq_dl(a),
                       "band": o.get("band") or arfcn_band(a), "operator": o.get("operator", ""),
                       "cell_id": o.get("cell_id"), "lac": o.get("lac"),
                       "power_dbm": pw, "last_seen": o["timestamp"],
                       "count": 0, "peak_dbm": pw}
        b = bins[a]
        b["count"] += 1
        b["peak_dbm"] = max(b["peak_dbm"], pw)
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


@api.get("/threats/live")
async def threats_live():
    """Unified real-time threat feed: Rogue BTS + hostile TSCM scanners + re-paged
    TMSI targets + SIGINT detections, aggregated onto one map + one 24/7 alert feed."""
    return await build_live_threats(db)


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
    expose_headers=["Content-Disposition", "X-Report-SHA256", "X-Report-Signature"],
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
    try:
        import station
        await station.station.resume_on_startup()
    except Exception as e:
        logger.warning("Reprise Station 24/7 impossible: %s", e)
    try:
        import kraken
        await kraken.kraken._load()
        if kraken.kraken._cfg.get("enabled"):
            kraken.kraken._ensure_poll()
    except Exception as e:
        logger.warning("Reprise KrakenSDR impossible: %s", e)
    try:
        import gophertrunk
        await gophertrunk.gophertrunk.resume_on_startup()
    except Exception as e:
        logger.warning("Reprise GopherTrunk impossible: %s", e)
    try:
        import rf_surveillance
        await rf_surveillance.surveillance.resume_on_startup()
    except Exception as e:
        logger.warning("Reprise contre-surveillance impossible: %s", e)
    try:
        from tmsi_mapper import tmsi_mapper
        await tmsi_mapper.load_config()
    except Exception as e:
        logger.warning("Chargement config mappeur TMSI impossible: %s", e)
    try:
        import object_storage
        if object_storage.is_configured():
            await asyncio.to_thread(object_storage.init_storage)
            logger.info("Stockage objet initialisé")
    except Exception as e:
        logger.warning("Init stockage objet impossible: %s", e)
    try:
        await db.decode_upload_chunks.create_index("created_at", expireAfterSeconds=86400)
    except Exception as e:
        logger.warning("Index chunks d'upload impossible: %s", e)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
