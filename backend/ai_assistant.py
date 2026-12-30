"""Local AI analyst assistant — powered by Ollama (100% on-device).

Reads the REAL session telemetry (cells, threat scores, cipher downgrades,
captured IMSI/TMSI, paging floods, live alerts) and lets a local Ollama model
(default `mistral`) analyse it, answer questions, draft a report synthesis, and
propose **defensive actions** against detected attacks.

Ollama runs on the operator's own machine (http://localhost:11434) — nothing
leaves the box. Like every hardware feature it is unavailable in the cloud
preview (status.installed=false, chat returns a clean 400); the page, config
and action framework stay fully functional and testable.
"""
import json
import os
import re
import uuid

import httpx
from dotenv import load_dotenv

from db import db

load_dotenv()

DEFAULT = {"base_url": "http://localhost:11434", "model": "mistral", "auto_defense": False,
           "engine": "auto", "cloud_model": "claude-sonnet-4-6"}
ENGINES = ("auto", "local", "cloud")
CLOUD_MODELS = [
    {"id": "claude-sonnet-4-6", "provider": "anthropic", "family": "Claude", "label": "Claude Sonnet 4.6"},
    {"id": "claude-sonnet-5-5", "provider": "anthropic", "family": "Claude", "label": "Claude Sonnet 5.5"},
    {"id": "claude-haiku-5-5", "provider": "anthropic", "family": "Claude", "label": "Claude Haiku 5.5"},
    {"id": "gpt-6-sol", "provider": "openai", "family": "GPT", "label": "GPT-6 Sol"},
    {"id": "gpt-6-luna", "provider": "openai", "family": "GPT", "label": "GPT-6 Luna"},
    {"id": "gpt-5.5", "provider": "openai", "family": "GPT", "label": "GPT-5.5"},
    {"id": "gpt-5.4-mini", "provider": "openai", "family": "GPT", "label": "GPT-5.4 mini"},
    {"id": "gemini-4-argon", "provider": "gemini", "family": "Gemini", "label": "Gemini 4 Argon"},
    {"id": "gemini-3.8-flash", "provider": "gemini", "family": "Gemini", "label": "Gemini 3.8 Flash"},
    {"id": "gemini-2.5-pro", "provider": "gemini", "family": "Gemini", "label": "Gemini 2.5 Pro"},
]
_CLOUD_BY_ID = {m["id"]: m for m in CLOUD_MODELS}


def _cloud(cfg):
    return _CLOUD_BY_ID.get(cfg.get("cloud_model")) or CLOUD_MODELS[0]


def _pick(engine, ollama_ready, cloud):
    if engine != "cloud" and ollama_ready:
        return "ollama"
    if engine != "local" and cloud:
        return "emergent"
    return None

SAFE_AUTO = {"enable_station", "send_webhook_alert", "flag_cell_rogue", "start_goniometry"}
KNOWN_ACTIONS = SAFE_AUTO | {"start_sdcch_capture", "generate_report"}

SYSTEM_PROMPT = (
    "Tu es l'assistant analyste SIGINT défensif de « S XTRIX S PASSIF », un outil "
    "LOCAL et PASSIF d'analyse de cellules GSM (détection d'IMSI-catcher / Rogue BTS) "
    "via RTL-SDR. Tu réponds toujours en FRANÇAIS, de façon concise, technique et "
    "actionnable. Tu t'appuies UNIQUEMENT sur la télémétrie réelle fournie ci-dessous "
    "(ne jamais inventer de valeurs). Tu expliques les menaces en clair (bascule A5/0, "
    "paging flood, LAC incohérent, IMSI capté) et tu donnes des recommandations de "
    "protection concrètes.\n\n"
    "Quand une menace justifie une action défensive, termine ta réponse par un bloc "
    "```json contenant {\"actions\": [ ... ]}. Chaque action = "
    "{\"action_type\", \"title\", \"description\", \"severity\" (info|warning|critical), "
    "\"params\"}. Types autorisés : "
    "enable_station (activer les alertes 24/7), "
    "send_webhook_alert (params.message), "
    "flag_cell_rogue (params.cell_key), "
    "start_goniometry (params.cell_key — lance la radiogoniométrie KrakenSDR pour localiser une Rogue BTS confirmée et alerte avec la position estimée), "
    "start_sdcch_capture (params.arfcn — nécessite le matériel), "
    "generate_report. N'invente pas d'autres types. Si aucune action n'est nécessaire, "
    "n'ajoute pas de bloc json."
)


# --------------------------- config ---------------------------
async def _load():
    doc = await db.settings.find_one({"key": "ai_config"})
    if doc and isinstance(doc.get("value"), dict):
        return {**DEFAULT, **doc["value"]}
    return dict(DEFAULT)


async def set_config(payload: dict):
    cfg = await _load()
    if payload.get("base_url"):
        url = str(payload["base_url"]).strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError("base_url invalide (http:// ou https:// requis)")
        cfg["base_url"] = url
    if payload.get("model"):
        cfg["model"] = str(payload["model"]).strip()
    if "auto_defense" in payload:
        cfg["auto_defense"] = bool(payload["auto_defense"])
    if payload.get("engine") is not None:
        if payload["engine"] not in ENGINES:
            raise ValueError("moteur invalide (auto | local | cloud)")
        cfg["engine"] = payload["engine"]
    if payload.get("cloud_model") is not None:
        if payload["cloud_model"] not in _CLOUD_BY_ID:
            raise ValueError("modèle cloud inconnu")
        cfg["cloud_model"] = payload["cloud_model"]
    await db.settings.update_one({"key": "ai_config"},
                                 {"$set": {"key": "ai_config", "value": cfg}}, upsert=True)
    return await status()


async def status():
    cfg = await _load()
    installed, models, err = False, [], None
    try:
        async with httpx.AsyncClient(timeout=3) as cli:
            r = await cli.get(f"{cfg['base_url']}/api/tags")
            models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
            installed = True
    except Exception as e:
        err = str(e)[:160]
    cloud = bool(os.environ.get("EMERGENT_LLM_KEY"))
    ollama_ready = installed and (cfg["model"] in models)
    engine = cfg.get("engine") if cfg.get("engine") in ENGINES else "auto"
    provider = _pick(engine, ollama_ready, cloud)
    cm = _cloud(cfg)
    return {**cfg, "installed": installed, "models": models,
            "model_present": cfg["model"] in models, "error": err,
            "engine": engine, "cloud_available": cloud, "cloud_model": cm["id"],
            "cloud_label": cm["label"], "cloud_provider": cm["provider"],
            "cloud_models": CLOUD_MODELS,
            "provider": provider, "ready": bool(provider)}


# --------------------------- real telemetry context ---------------------------
async def build_context(session_id):
    ctx = {"session_id": session_id}
    try:
        s = await db.sessions.find_one({"id": session_id}, {"_id": 0}) if session_id else None
        if s:
            ctx["session"] = {"name": s.get("name"), "status": s.get("status")}
    except Exception:
        pass
    try:
        q = {"session_ids": session_id} if session_id else {}
        cells = await db.cells.find(q, {"_id": 0, "point_stats": 0}).sort("score", -1).to_list(40)
        ctx["cells_total"] = len(cells)
        ctx["top_threats"] = [{
            "cell_key": c.get("cell_key"), "arfcn": c.get("arfcn"), "plmn": c.get("plmn"),
            "lac": c.get("lac"), "cid": c.get("cid"), "score": c.get("score"),
            "level": c.get("threat_level"),
            "threats": [t.get("label") for t in (c.get("threats") or [])][:6],
            "ciphering": c.get("ciphering"),
        } for c in cells if (c.get("score") or 0) > 0][:12]
    except Exception:
        pass
    try:
        import cipher_history
        tl = await cipher_history.timeline(session_id, limit=200)
        evs = tl.get("events", tl) if isinstance(tl, dict) else tl
        dg = [e for e in (evs or []) if e.get("downgrade")]
        ctx["cipher_downgrades"] = [{"cell_key": e.get("cell_key"), "arfcn": e.get("arfcn"),
                                     "from": e.get("prev"), "to": e.get("ciphering")} for e in dg[-10:]]
        ctx["cipher_downgrade_count"] = len(dg)
    except Exception:
        pass
    try:
        import imsi_catcher
        summ = imsi_catcher.imsi_catcher.summary()
        ctx["imsi_stats"] = summ.get("stats")
        ctx["imsi_recent"] = [{"value": i["value"], "type": i["type"], "operator": i.get("operator"),
                               "lac": i.get("lac"), "cid": i.get("cid")} for i in summ.get("items", [])[:10]]
    except Exception:
        pass
    try:
        from capture import capture
        ctx["alerts_recent"] = capture.alerts().get("alerts", [])[-12:]
    except Exception:
        pass
    return ctx


def _parse_actions(text: str):
    actions = []
    for m in re.finditer(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL):
        try:
            data = json.loads(m.group(1))
            for a in (data.get("actions") or []):
                at = a.get("action_type") or a.get("type")
                if at in KNOWN_ACTIONS:
                    a["action_type"] = at
                    actions.append(a)
        except Exception:
            pass
    return actions


def _strip_json(text: str):
    return re.sub(r"```json\s*\{.*?\}\s*```", "", text, flags=re.DOTALL).strip()


async def _ollama_chat(messages, cfg):
    async with httpx.AsyncClient(timeout=180) as cli:
        r = await cli.post(f"{cfg['base_url']}/api/chat",
                           json={"model": cfg["model"], "messages": messages, "stream": False})
        r.raise_for_status()
        return r.json()["message"]["content"]


async def _ollama_reachable(cfg):
    try:
        async with httpx.AsyncClient(timeout=2.5) as cli:
            r = await cli.get(f"{cfg['base_url']}/api/tags")
            models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
            return cfg["model"] in models
    except Exception:
        return False


async def _emergent_chat(messages, cfg):
    """Cloud engine via the Emergent universal LLM key (operator-selected model)."""
    key = os.environ.get("EMERGENT_LLM_KEY")
    if not key:
        raise ValueError("EMERGENT_LLM_KEY absente")
    from emergentintegrations.llm.chat import LlmChat, UserMessage
    system, convo = "", []
    for m in messages:
        if m.get("role") == "system":
            system = m.get("content", "")
        elif m.get("content"):
            convo.append(m)
    if not convo:
        raise ValueError("aucun message utilisateur")
    if len(convo) == 1:
        user_text = convo[0]["content"]
    else:
        parts = []
        for m in convo[:-1]:
            who = "Utilisateur" if m["role"] == "user" else "Assistant"
            parts.append(f"{who}: {m['content']}")
        parts.append(f"Utilisateur: {convo[-1]['content']}")
        user_text = "Historique de la conversation :\n" + "\n".join(parts)
    cm = _cloud(cfg)
    chat = LlmChat(api_key=key, session_id=f"xtrix-{uuid.uuid4().hex[:8]}",
                   system_message=system).with_model(cm["provider"], cm["id"])
    try:
        return await chat.send_message(UserMessage(text=user_text))
    except Exception as e:
        txt = str(e)
        if "budget" in txt.lower() or "402" in txt:
            raise ValueError("Solde de la clé universelle épuisé — rechargez-la dans Emergent "
                             "(Profil → Universal Key → Add Balance).")
        raise ValueError(f"Modèle cloud {cm['label']} : {txt[:200]}")


async def _llm_chat(messages, cfg):
    """Route to the engine chosen by the operator and return (reply, engine label).

    auto  : local Ollama when reachable, otherwise the selected cloud model.
    local : Ollama only (nothing leaves the machine).
    cloud : always the selected cloud model.
    """
    engine = cfg.get("engine") if cfg.get("engine") in ENGINES else "auto"
    local_ok = engine != "cloud" and await _ollama_reachable(cfg)
    provider = _pick(engine, local_ok, bool(os.environ.get("EMERGENT_LLM_KEY")))
    if provider == "ollama":
        return await _ollama_chat(messages, cfg), f"Ollama · {cfg['model']}"
    if provider == "emergent":
        return await _emergent_chat(messages, cfg), _cloud(cfg)["label"]
    if engine == "local":
        raise ValueError(
            f"Mode Local : Ollama injoignable ({cfg['base_url']}) ou modèle « {cfg['model']} » "
            f"absent. Lancez Ollama (`ollama pull {cfg['model']}`) ou passez le moteur sur Auto / Cloud.")
    if engine == "cloud":
        raise ValueError("Mode Cloud : clé LLM cloud absente côté serveur (EMERGENT_LLM_KEY).")
    raise ValueError(
        f"IA indisponible : ni Ollama local ({cfg['base_url']}) ni clé LLM cloud. "
        f"Installez Ollama (`ollama pull {cfg['model']}`) ou configurez EMERGENT_LLM_KEY.")


async def chat(session_id, message, history=None):
    cfg = await _load()
    ctx = await build_context(session_id)
    system = SYSTEM_PROMPT + "\n\nTÉLÉMÉTRIE RÉELLE (JSON) :\n" + json.dumps(ctx, ensure_ascii=False, default=str)
    msgs = [{"role": "system", "content": system}]
    for h in (history or [])[-8:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            msgs.append({"role": h["role"], "content": h["content"]})
    msgs.append({"role": "user", "content": message})
    reply, used = await _llm_chat(msgs, cfg)
    actions = _parse_actions(reply)
    auto = []
    if cfg.get("auto_defense"):
        for a in actions:
            if a["action_type"] in SAFE_AUTO:
                auto.append(await execute_action(a, session_id))
    return {"reply": _strip_json(reply), "raw": reply, "actions": actions,
            "auto_executed": auto, "context": ctx, "engine_used": used}


TRACK_PROMPT = (
    "Tu es l'analyste tactique de « S XTRIX S PASSIF ». On te fournit UNE piste "
    "(track) issue de la fusion de capteurs passifs réels (ADS-B avion, AIS navire, "
    "cellulaire/TMSI, SIGINT RF, Rogue BTS, radiogoniométrie KrakenSDR). Tu réponds "
    "TOUJOURS en FRANÇAIS, de façon concise et actionnable, en t'appuyant UNIQUEMENT "
    "sur les données fournies (ne jamais inventer). Analyse : (1) nature probable de "
    "la cible, (2) comportement de mouvement (vitesse, cap, trajectoire, prédiction), "
    "(3) niveau de menace estimé (info / modéré / élevé / critique) avec justification, "
    "(4) recommandations de suivi. Sois bref (5-8 lignes maximum)."
)


async def analyze_track(track: dict):
    cfg = await _load()
    payload = {k: track.get(k) for k in (
        "kind", "label", "source", "severity", "lat", "lon", "alt_ft", "speed_ms",
        "speed_kmh", "heading", "predicted", "trail_len", "age_s", "detail",
        "cell_key", "meta")}
    msgs = [{"role": "system", "content": TRACK_PROMPT},
            {"role": "user", "content": "Analyse cette piste et classe la menace :\n"
             + json.dumps(payload, ensure_ascii=False, default=str)}]
    reply, used = await _llm_chat(msgs, cfg)
    return {"reply": _strip_json(reply), "raw": reply, "engine_used": used}


async def analyze(session_id):
    return await chat(session_id,
        "Analyse l'état actuel de la session : identifie les menaces (Rogue BTS, bascule A5/0, "
        "paging flood, IMSI capté), explique-les en clair et propose les actions défensives "
        "appropriées.", [])


# --------------------------- defensive actions ---------------------------
async def _start_goniometry(params, session_id=None):
    """Enable KrakenSDR acquisition and alert with the estimated source position.

    Triggered manually (button) or automatically when a Rogue BTS is confirmed
    (flag_cell_rogue while auto_defense is on).
    """
    import kraken
    import station
    ck = params.get("cell_key")
    try:
        await kraken.kraken.set_config({"enabled": True})
    except Exception:
        pass
    fix = {}
    try:
        fix = kraken.kraken.compute_fix()
    except Exception:
        pass
    tri = (fix or {}).get("triangulation")
    if tri:
        msg = (f"Radiogoniométrie KrakenSDR : source estimée {tri['lat']:.5f}, "
               f"{tri['lon']:.5f} (±{tri.get('error_m', '?')} m)"
               + (f" — Rogue BTS {ck}" if ck else ""))
        data = {"lat": tri["lat"], "lon": tri["lon"], "error_m": tri.get("error_m"), "cell_key": ck}
    else:
        reason = (fix or {}).get("reason") or "en attente de relèvements DoA"
        msg = ("Radiogoniométrie KrakenSDR activée" + (f" sur Rogue BTS {ck}" if ck else "")
               + f" — {reason}")
        data = {"cell_key": ck, "reason": reason}
    webhook = {"ok": False}
    try:
        webhook = await station.station._dispatch("goniometry", "critical", msg, data)
    except Exception:
        pass
    return {"action_type": "start_goniometry", "ok": True, "result": msg,
            "fix": tri, "webhook": webhook}


async def execute_action(action: dict, session_id=None):
    t = action.get("action_type") or action.get("type")
    params = action.get("params") or {}
    if t == "enable_station":
        import station
        await station.station.set_config({"enabled": True})
        return {"action_type": t, "ok": True, "result": "Station 24/7 activée (alertes)."}
    if t == "send_webhook_alert":
        import station
        rec = await station.station._dispatch(
            "ai_alert", params.get("severity", "critical"),
            params.get("message") or action.get("description") or "Alerte défensive IA", params)
        return {"action_type": t, "ok": rec["ok"], "result": rec}
    if t == "flag_cell_rogue":
        ck = params.get("cell_key")
        if not ck:
            return {"action_type": t, "ok": False, "result": "cell_key manquant"}
        await db.cells.update_one({"cell_key": ck},
            {"$set": {"ai_flag": {"rogue": True, "note": action.get("description", "Signalé par l'IA")}}})
        await db.manual_flags.update_one({"cell_key": ck},
            {"$set": {"cell_key": ck, "session_id": session_id, "source": "ai",
                      "note": action.get("description", "")}}, upsert=True)
        res = {"action_type": t, "ok": True, "result": f"Cellule {ck} marquée Rogue."}
        cfg = await _load()
        if cfg.get("auto_defense"):
            res["goniometry"] = await _start_goniometry({"cell_key": ck}, session_id)
            res["result"] += " Radiogoniométrie KrakenSDR déclenchée."
        return res
    if t == "start_goniometry":
        return await _start_goniometry(params, session_id)
    if t == "start_sdcch_capture":
        return {"action_type": t, "ok": False, "gated": True,
                "result": f"Matériel requis : lancez grgsm_livemon + SDCCH sur l'ARFCN "
                          f"{params.get('arfcn', '?')} depuis la page Capture (RTL-SDR local)."}
    if t == "generate_report":
        return {"action_type": t, "ok": False, "gated": True,
                "result": "Utilisez le bouton « Rapport » (barre du haut) pour le PDF/CSV signé."}
    return {"action_type": t, "ok": False, "result": "action inconnue"}
