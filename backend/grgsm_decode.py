"""Full `grgsm_decode` driver — decode a real capture file with every gr-gsm option.

`grgsm_livemon` only demaps BCCH/CCCH live. `grgsm_decode` goes much further but
reads a **file**: control channels (BCCH, BCCH+SDCCH4, SDCCH8), traffic channels
(TCH/F, TCH/H with speech output), any timeslot/subslot, and A5/1-3 decryption
when the session key Kc is known.

Pipeline here:
  1. an input file is picked in `captures/` (or uploaded by the browser, or left
     there by the SDCCH capture): cfile (complex64), burst file, or raw uint8 I/Q
     from `rtl_sdr` — the latter is converted to a cfile first;
  2. `grgsm_decode` runs once per requested timeslot, its stdout (`-v`) is
     streamed to the UI live;
  3. the decoded frames leave as **GSMTAP on UDP 4729** → ingested by capture.py
     → cells, SI, neighbours, ciphering;
  4. for TCH modes the speech file produced by gr-gsm is kept as a downloadable
     artifact (converted to WAV when the format is really recognisable).

Everything is real decoding of real samples — nothing is simulated.
"""
import asyncio
import os
import re
import shutil
import time
from collections import deque
from pathlib import Path

from db import ARTIFACT_DIR
from grgsm_apps import prepare
from gsm_decoder import arfcn_freq_dl
from sdcch import convert_iq_u8_to_cfile

MODES = ("BCCH", "BCCH_SDCCH4", "SDCCH8", "TCHF", "TCHH")
SUBSLOT_MODES = ("BCCH_SDCCH4", "SDCCH8")
TCH_MODES = ("TCHF", "TCHH")
CODECS = ("FR", "EFR", "AMR12.2", "AMR10.2", "AMR7.95", "AMR7.4", "AMR6.7",
          "AMR5.9", "AMR5.15", "AMR4.75")

CAPTURE_DIR = Path("/app/captures")
UPLOAD_DIR = CAPTURE_DIR / ".uploads"
SCAN_DIRS = (CAPTURE_DIR, Path("/tmp/sdr_sdcch"))
TMP_DIR = Path("/tmp/sdr_decode")

CFILE_EXT = {".cfile", ".cf32", ".c64", ".complex"}
BURST_EXT = {".bursts", ".burst"}
RAW_EXT = {".bin", ".iq", ".raw", ".u8", ".dat"}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


# ---------------------------------------------------------------- helpers
def safe_name(name: str) -> str:
    base = os.path.basename(str(name or "")).strip()
    base = _SAFE_NAME.sub("_", base)[:100]
    if not base or base.startswith("."):
        raise ValueError("Nom de fichier invalide")
    return base


def parse_kc(text) -> list:
    """Kc as '0x12,0x34,…' or '1234567890ABCDEF' → 8 bytes (same rules as gr-gsm)."""
    s = str(text or "").strip()
    if not s:
        return []
    if "," in s:
        parts = [p.strip() for p in s.split(",") if p.strip()]
    else:
        s = s[2:] if s.lower().startswith("0x") else s
        s = s.replace(" ", "").replace(":", "")
        if len(s) != 16:
            raise ValueError("Kc invalide : 16 caractères hexadécimaux attendus "
                             "(ou 8 octets séparés par des virgules)")
        parts = [s[2 * i:2 * i + 2] for i in range(8)]
    if len(parts) != 8:
        raise ValueError(f"Kc invalide : 8 octets attendus, {len(parts)} fourni(s)")
    out = []
    for p in parts:
        try:
            v = int(p, 16)
        except ValueError:
            raise ValueError(f"Kc invalide : « {p} » n'est pas hexadécimal")
        if not 0 <= v <= 255:
            raise ValueError(f"Kc invalide : octet hors bornes ({p})")
        out.append(v)
    return out


def kc_to_arg(kc: list) -> str:
    return ",".join(f"0x{b:02X}" for b in kc)


def classify(path) -> str:
    ext = Path(path).suffix.lower()
    if ext in CFILE_EXT:
        return "cfile"
    if ext in BURST_EXT:
        return "bursts"
    if ext in RAW_EXT:
        return "raw"
    return "unknown"


def list_inputs() -> list:
    """Decodable files sitting in the scanned directories (real files only)."""
    out = []
    for d in SCAN_DIRS:
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if not p.is_file() or p.name.startswith("."):
                continue
            kind = classify(p)
            if kind == "unknown":
                continue
            st = p.stat()
            out.append({"name": p.name, "path": str(p), "dir": str(d), "kind": kind,
                        "size": st.st_size, "mtime": st.st_mtime})
    out.sort(key=lambda f: -f["mtime"])
    return out


def resolve_input(name_or_path: str) -> Path:
    """Only files inside the scanned directories — no path traversal."""
    raw = str(name_or_path or "").strip()
    if not raw:
        raise ValueError("Aucun fichier d'entrée indiqué")
    cand = Path(raw)
    paths = [cand] if cand.is_absolute() else [d / safe_name(raw) for d in SCAN_DIRS]
    for p in paths:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if not any(str(rp).startswith(str(d.resolve()) + os.sep) for d in SCAN_DIRS):
            continue
        if rp.is_file():
            return rp
    raise ValueError(f"Fichier introuvable dans captures/ : {raw}")


# ---------------------------------------------------------------- durable uploads
async def store_upload(name: str, data: bytes) -> dict:
    """Persist a browser-uploaded capture in Emergent object storage (durable,
    deployment-safe). Falls back to nothing local — decode downloads on demand.
    """
    import uuid as _uuid
    from datetime import datetime, timezone
    import object_storage
    from db import db
    name = safe_name(name)
    kind = classify(name)
    if kind == "unknown":
        raise ValueError("Extension non supportée (cfile / bursts / IQ brut)")
    if not object_storage.is_configured():
        raise ValueError("Stockage objet non configuré (EMERGENT_LLM_KEY manquante)")
    path = f"{object_storage.APP_PREFIX}/decode-uploads/{_uuid.uuid4().hex}-{name}"
    await asyncio.to_thread(object_storage.put_object, path, data, "application/octet-stream")
    await db.decode_uploads.update_one(
        {"name": name},
        {"$set": {"name": name, "storage_path": path, "size": len(data), "kind": kind,
                  "is_deleted": False,
                  "created_at": datetime.now(timezone.utc).isoformat()}},
        upsert=True)
    return {"name": name, "kind": kind, "size": len(data), "stored": "object_storage"}


async def list_uploads() -> list:
    """Durable uploads recorded in the DB (object-storage-backed)."""
    from db import db
    out = []
    try:
        docs = await db.decode_uploads.find({"is_deleted": False}, {"_id": 0}).to_list(500)
    except Exception:
        docs = []
    for d in docs:
        out.append({"name": d["name"], "path": f"objstore://{d['storage_path']}",
                    "dir": "object-storage", "kind": d.get("kind") or classify(d["name"]),
                    "size": d.get("size", 0), "mtime": 0, "stored": "object_storage"})
    return out


async def ensure_local(file: str) -> Path:
    """Return a real local path for `file`, materialising it from object storage
    on demand when it is a durable upload not present on the local filesystem."""
    try:
        return resolve_input(file)
    except ValueError:
        pass
    from db import db
    import object_storage
    name = safe_name(file)
    doc = await db.decode_uploads.find_one({"name": name, "is_deleted": False}, {"_id": 0})
    if not doc:
        raise ValueError(f"Fichier introuvable dans captures/ : {file}")
    data, _ = await asyncio.to_thread(object_storage.get_object, doc["storage_path"])
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    target = CAPTURE_DIR / name
    target.write_bytes(data)
    return target


async def delete_upload(name: str) -> bool:
    """Soft-delete a durable upload (object storage has no delete API)."""
    from db import db
    r = await db.decode_uploads.update_one(
        {"name": safe_name(name)}, {"$set": {"is_deleted": True}})
    return r.modified_count > 0


def build_argv(prefix: list, *, kind: str, path: str, mode: str, timeslot: int,
               subslot=None, arfcn=None, freq_mhz=None, samp_rate=1000000, ppm=0,
               a5=1, kc=None, codec="FR", speech_out=None, sub_channel=0,
               multi_rate=None, voice_boundary=False, verbose=True,
               print_bursts=False) -> list:
    """The exact grgsm_decode command line for one timeslot."""
    cmd = list(prefix)
    if kind == "bursts":
        cmd += ["-b", str(path)]
    else:
        cmd += ["-c", str(path), "-s", str(int(samp_rate))]
        if arfcn is not None:
            cmd += ["-a", str(int(arfcn))]
        elif freq_mhz is not None:
            cmd += ["-f", f"{float(freq_mhz)}M"]
        if ppm:
            cmd += ["--ppm", str(ppm)]
    cmd += ["-m", mode, "-t", str(int(timeslot))]
    if mode in SUBSLOT_MODES and subslot is not None:
        cmd += ["-u", str(int(subslot))]
    if kc:
        cmd += ["-e", str(int(a5)), "-k", kc_to_arg(kc)]
    if mode in TCH_MODES:
        cmd += ["-d", codec]
        if speech_out:
            cmd += ["-o", str(speech_out)]
        if mode == "TCHH":
            cmd += ["--sub-channel", str(int(sub_channel))]
        if multi_rate:
            cmd += ["--multi-rate", str(multi_rate)]
        if voice_boundary:
            cmd.append("--voice-boundary")
    if verbose:
        cmd.append("-v")
    if print_bursts:
        cmd.append("-p")
    return cmd


def validate(*, mode, timeslots, subslot, a5, codec, multi_rate, sub_channel):
    if mode not in MODES:
        raise ValueError(f"Mode invalide : {mode} (attendu : {', '.join(MODES)})")
    ts = [int(t) for t in (timeslots or [])]
    if not ts:
        raise ValueError("Aucun timeslot demandé")
    if any(t < 0 or t > 7 for t in ts):
        raise ValueError("Timeslot invalide : doit être entre 0 et 7")
    if subslot is not None and not 0 <= int(subslot) <= 7:
        raise ValueError("Sous-slot invalide : doit être entre 0 et 7")
    if not 1 <= int(a5) <= 3:
        raise ValueError("Version A5 invalide : 1, 2 ou 3")
    if mode in TCH_MODES:
        if codec not in CODECS:
            raise ValueError(f"Codec invalide : {codec} (attendu : {', '.join(CODECS)})")
        if not 0 <= int(sub_channel) <= 1:
            raise ValueError("Sous-canal TCH/H invalide : 0 ou 1")
        if multi_rate and not re.fullmatch(r"[0-9a-fA-F]+", str(multi_rate)):
            raise ValueError("MultiRate invalide : chaîne hexadécimale attendue (ex. 28111a40)")
    return sorted(dict.fromkeys(ts))


# ---------------------------------------------------------------- manager
class DecodeManager:
    def __init__(self):
        self._task = None
        self._proc = None
        self._stop = False
        self._log = deque(maxlen=600)
        self._state = self._idle()

    def _idle(self) -> dict:
        return {"phase": "idle", "session_id": None, "input": None, "kind": None,
                "mode": None, "timeslots": [], "current_timeslot": None,
                "subslot": None, "arfcn": None, "freq_mhz": None, "samp_rate": None,
                "a5": None, "encrypted": False, "codec": None, "lines": 0,
                "frames": 0, "cipher_frames": 0, "ciphering": None,
                "artifacts": [], "progress": None, "error": None, "started_at": None}

    def status(self) -> dict:
        running = self._task is not None and not self._task.done()
        return {**self._state, "running": running,
                "grgsm_decode": shutil.which("grgsm_decode") is not None,
                "ffmpeg": shutil.which("ffmpeg") is not None,
                "log": list(self._log)[-120:]}

    def _say(self, msg: str):
        self._log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    # ---------- control ----------
    async def start(self, session_id, file=None, mode="BCCH", timeslots=None, subslot=None,
                    arfcn=None, freq_mhz=None, samp_rate=1000000, ppm=0, a5=1, kc=None,
                    codec="FR", sub_channel=0, multi_rate=None, voice_boundary=False,
                    verbose=True, print_bursts=False):
        if self._task is not None and not self._task.done():
            raise ValueError("Un décodage est déjà en cours")
        path = await ensure_local(file)
        kind = classify(path)
        if kind == "unknown":
            raise ValueError(f"Type de fichier non reconnu : {path.name}")
        ts_list = validate(mode=mode, timeslots=timeslots or [0], subslot=subslot, a5=a5,
                           codec=codec, multi_rate=multi_rate, sub_channel=sub_channel)
        kc_bytes = parse_kc(kc) if kc else []
        binary = shutil.which("grgsm_decode")
        if not binary:
            raise ValueError("grgsm_decode introuvable — gr-gsm n'est pas installé dans cet "
                             "environnement (disponible en local Ubuntu / Docker)")
        if arfcn is not None:
            arfcn = int(arfcn)
            freq_mhz = arfcn_freq_dl(arfcn)

        self._stop = False
        self._log.clear()
        self._state = {**self._idle(),
                       "phase": "starting", "session_id": session_id, "input": path.name,
                       "kind": kind, "mode": mode, "timeslots": ts_list,
                       "subslot": subslot, "arfcn": arfcn, "freq_mhz": freq_mhz,
                       "samp_rate": int(samp_rate), "a5": int(a5),
                       "encrypted": bool(kc_bytes), "codec": codec if mode in TCH_MODES else None,
                       "started_at": time.time()}
        self._say(f"{path.name} ({kind}, {path.stat().st_size / 1e6:.1f} Mo) · {mode} · "
                  f"TS {', '.join(str(t) for t in ts_list)}"
                  + (f" · déchiffrement A5/{a5}" if kc_bytes else ""))
        self._task = asyncio.create_task(self._run(
            session_id, binary, path, kind, mode, ts_list, subslot, arfcn, freq_mhz,
            samp_rate, ppm, a5, kc_bytes, codec, sub_channel, multi_rate,
            voice_boundary, verbose, print_bursts))
        return self.status()

    async def stop(self):
        self._stop = True
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.kill()
            except ProcessLookupError:
                pass
        task = self._task
        if task and not task.done():
            self._say("arrêt demandé…")
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=10)
            except Exception:
                pass
            self._state["phase"] = "stopped"
        self._state["current_timeslot"] = None
        return self.status()

    # ---------- worker ----------
    async def _run(self, sid, binary, path, kind, mode, ts_list, subslot, arfcn, freq_mhz,
                   samp_rate, ppm, a5, kc, codec, sub_channel, multi_rate,
                   voice_boundary, verbose, print_bursts):
        from capture import capture
        tmp_cfile = None
        speech_out = None
        try:
            src = path
            if kind == "raw":
                TMP_DIR.mkdir(parents=True, exist_ok=True)
                tmp_cfile = TMP_DIR / (path.stem + ".cfile")
                self._state["phase"] = "converting"
                self._say("conversion I/Q uint8 → cfile complex64…")
                n = await asyncio.to_thread(convert_iq_u8_to_cfile, str(path), str(tmp_cfile))
                self._say(f"conversion terminée : {n / 1e6:.1f} M échantillons")
                src = tmp_cfile
                kind = "cfile"

            if mode in TCH_MODES:
                ARTIFACT_DIR.mkdir(exist_ok=True)
                ext = ".amr" if codec.startswith("AMR") else ".au.gsm"
                speech_out = ARTIFACT_DIR / f"speech_{int(time.time())}_{mode}{ext}"

            capture.set_ingest(sid)
            frames_before = self._total_frames(capture)
            cipher_before = capture.cipher_frames()

            argv, info = prepare(binary)
            if info.get("patched"):
                self._say(f"grgsm_decode : UDP_SERVER déplacé sur {info['udp_server_port']} "
                          f"({info.get('method')}) pour libérer le port GSMTAP 4729")
            elif info.get("error"):
                self._say(f"attention : {info['error']}")

            for ts in ts_list:
                if self._stop:
                    break
                self._state["phase"] = f"decoding TS{ts}"
                self._state["current_timeslot"] = ts
                cmd = build_argv(argv, kind=kind, path=str(src), mode=mode, timeslot=ts,
                                 subslot=subslot, arfcn=arfcn, freq_mhz=freq_mhz,
                                 samp_rate=samp_rate, ppm=ppm, a5=a5, kc=kc, codec=codec,
                                 speech_out=speech_out, sub_channel=sub_channel,
                                 multi_rate=multi_rate, voice_boundary=voice_boundary,
                                 verbose=verbose, print_bursts=print_bursts)
                self._say("$ " + " ".join(cmd))
                await self._run_one(cmd, ts)
                self._state["frames"] = self._total_frames(capture) - frames_before
                self._state["cipher_frames"] = capture.cipher_frames() - cipher_before

            if arfcn is not None:
                si = next((r for r in capture.si_snapshot() if r["arfcn"] == arfcn), None)
                self._state["ciphering"] = (si or {}).get("ciphering")

            if speech_out:
                await self._collect_speech(sid, speech_out, codec)

            self._state["phase"] = "stopped" if self._stop else "done"
            self._state["current_timeslot"] = None
            self._say(f"terminé — {self._state['lines']} ligne(s) décodeur, "
                      f"{self._state['frames']} trame(s) GSMTAP ingérée(s), "
                      f"{self._state['cipher_frames']} Cipher Mode"
                      + (f", chiffrement {self._state['ciphering']}"
                         if self._state.get("ciphering") else ""))
        except asyncio.CancelledError:
            self._state["phase"] = "cancelled"
            raise
        except Exception as e:
            self._state["phase"] = "error"
            self._state["error"] = str(e)
            self._say(f"erreur : {e}")
        finally:
            self._proc = None
            if tmp_cfile:
                try:
                    os.remove(tmp_cfile)
                except OSError:
                    pass

    async def _run_one(self, cmd, ts):
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        self._proc = proc
        try:
            while True:
                try:
                    raw = await asyncio.wait_for(proc.stdout.readline(), timeout=1.0)
                except asyncio.TimeoutError:
                    if self._stop:
                        proc.kill()
                        break
                    continue
                if not raw:
                    break
                line = raw.decode(errors="ignore").rstrip()
                if line:
                    self._state["lines"] += 1
                    self._log.append(f"TS{ts} │ {line[:400]}")
            await proc.wait()
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode not in (0, -9):
            self._say(f"TS{ts} : grgsm_decode a quitté avec le code {proc.returncode}")

    @staticmethod
    def _total_frames(capture) -> int:
        return sum(r.get("frames", 0) for r in capture.si_snapshot())

    async def _collect_speech(self, sid, speech_out: Path, codec: str):
        """Keep the speech file gr-gsm produced, and convert it when we can read it."""
        if not speech_out.exists() or speech_out.stat().st_size == 0:
            self._say("aucune voix décodée (fichier vide) — canal muet, chiffré, "
                      "ou mauvais timeslot")
            try:
                speech_out.unlink()
            except OSError:
                pass
            return
        await self._add_artifact(sid, speech_out, "speech")
        self._say(f"voix décodée : {speech_out.name} ({speech_out.stat().st_size / 1024:.1f} Ko)")
        if not shutil.which("ffmpeg"):
            self._say("ffmpeg absent : pas de conversion WAV (fichier brut téléchargeable)")
            return
        with open(speech_out, "rb") as f:
            magic = f.read(6)
        if magic.startswith(b"#!AMR"):
            args = ["-i", str(speech_out)]
        elif codec == "FR":
            args = ["-f", "gsm", "-ar", "8000", "-i", str(speech_out)]
        else:
            self._say(f"conversion WAV non disponible pour le codec {codec} "
                      "(format non identifiable) — fichier brut téléchargeable")
            return
        wav = speech_out.with_suffix("")
        wav = wav.with_name(wav.name.replace(".au", "") + ".wav")
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", *args, str(wav),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        if proc.returncode == 0 and wav.exists() and wav.stat().st_size > 44:
            await self._add_artifact(sid, wav, "speech-wav")
            self._say(f"WAV écoutable généré : {wav.name}")
        else:
            tail = (err or b"").decode(errors="ignore").strip().splitlines()[-1:] or [""]
            self._say(f"conversion WAV échouée : {tail[0][:160]}")

    async def _add_artifact(self, sid, path: Path, kind: str):
        from db import db
        from models import Artifact
        art = Artifact(session_id=sid, type=kind, filename=path.name,
                       size=path.stat().st_size)
        await db.artifacts.insert_one(art.model_dump())
        self._state["artifacts"] = self._state["artifacts"] + [
            {"id": art.id, "type": kind, "filename": path.name, "size": art.size}]


decoder = DecodeManager()
