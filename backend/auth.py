"""State-grade authentication, RBAC and audit trail for S XTRIX S PASSIF.

Self-hosted JWT (no external identity provider — the tool runs in a sovereign
local Docker environment). Bearer token in the Authorization header (works over
plain HTTP locally and HTTPS on the preview, unlike Secure cookies).

Roles
-----
- admin    : full control + user management + audit log.
- operator : run scans / captures / sweeps, edit configuration.
- viewer   : read-only (every mutating request is refused by the middleware).

Everything security-relevant is written to an append-only `audit_log`.
"""
import os
import uuid
from datetime import datetime, timezone, timedelta

import bcrypt
import jwt
from fastapi import APIRouter, HTTPException, Request, Body, Depends

from db import db

JWT_ALG = "HS256"
TOKEN_TTL_DAYS = int(os.environ.get("JWT_TTL_DAYS", "7"))
MAX_FAILS = 5
LOCK_MINUTES = 15
ROLES = ("admin", "operator", "viewer")


# ---------------------------------------------------------------- crypto
def _secret() -> str:
    return os.environ["JWT_SECRET"]


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), (hashed or "").encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_token(user: dict) -> str:
    payload = {"sub": user["id"], "email": user["email"], "role": user["role"],
               "type": "access",
               "exp": datetime.now(timezone.utc) + timedelta(days=TOKEN_TTL_DAYS)}
    return jwt.encode(payload, _secret(), algorithm=JWT_ALG)


def decode_token(token: str) -> dict:
    return jwt.decode(token, _secret(), algorithms=[JWT_ALG])


def token_from_request(request: Request):
    h = request.headers.get("Authorization", "")
    if h.startswith("Bearer "):
        return h[7:]
    return request.query_params.get("token")  # for <audio>/<a> file downloads


def client_ip(request) -> str:
    """Real client IP, honouring a single trusted X-Forwarded-For hop (ingress)."""
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request and request.client else "?"


def public_user(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u.get("name"),
            "role": u["role"], "created_at": u.get("created_at"),
            "last_login": u.get("last_login")}


async def resolve_user(token: str):
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("bad type")
    u = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
    if not u:
        raise jwt.InvalidTokenError("unknown user")
    return u


# ---------------------------------------------------------------- dependencies
async def current_user(request: Request) -> dict:
    u = getattr(request.state, "user", None)
    if not u:
        raise HTTPException(401, "Non authentifié")
    return u


def require_role(*roles):
    async def dep(request: Request):
        u = await current_user(request)
        if u["role"] != "admin" and u["role"] not in roles:
            raise HTTPException(403, "Accès refusé — rôle insuffisant")
        return u
    return dep


# ---------------------------------------------------------------- audit trail
async def audit(request, action: str, detail=None, user=None, status="ok"):
    u = user or (getattr(request.state, "user", None) if request else None)
    doc = {"id": str(uuid.uuid4()),
           "ts": datetime.now(timezone.utc).timestamp(),
           "iso": datetime.now(timezone.utc).isoformat(),
           "actor": (u or {}).get("email"),
           "actor_role": (u or {}).get("role"),
           "action": action, "detail": detail or {}, "status": status,
           "ip": (request.client.host if request and request.client else None),
           "method": (request.method if request else None),
           "path": (str(request.url.path) if request else None)}
    try:
        await db.audit_log.insert_one(doc)
    except Exception:
        pass


# ---------------------------------------------------------------- brute force
async def _locked(identifier: str):
    row = await db.login_attempts.find_one({"identifier": identifier}, {"_id": 0})
    if not row:
        return False
    if row.get("fails", 0) >= MAX_FAILS:
        if datetime.now(timezone.utc).timestamp() - row.get("last", 0) < LOCK_MINUTES * 60:
            return True
        await db.login_attempts.delete_one({"identifier": identifier})
    return False


async def _register_fail(identifier: str):
    await db.login_attempts.update_one(
        {"identifier": identifier},
        {"$inc": {"fails": 1}, "$set": {"last": datetime.now(timezone.utc).timestamp()}},
        upsert=True)


async def _clear_fails(identifier: str):
    await db.login_attempts.delete_one({"identifier": identifier})


# ---------------------------------------------------------------- startup
async def ensure_indexes():
    await db.users.create_index("email", unique=True)
    await db.users.create_index("id", unique=True)
    await db.login_attempts.create_index("identifier")
    await db.audit_log.create_index("ts")


async def seed_admin() -> dict:
    email = os.environ.get("ADMIN_EMAIL", "admin@sxtrix.local").strip().lower()
    pw = os.environ.get("ADMIN_PASSWORD", "ChangeMe!2026")
    existing = await db.users.find_one({"email": email})
    if not existing:
        u = {"id": str(uuid.uuid4()), "email": email, "password_hash": hash_password(pw),
             "name": "Administrateur", "role": "admin",
             "created_at": datetime.now(timezone.utc).isoformat()}
        await db.users.insert_one(u)
        return {"email": email, "password": pw, "created": True}
    return {"email": email, "password": pw, "created": False}


# ---------------------------------------------------------------- router
router = APIRouter(prefix="/api/auth")


@router.post("/login")
async def login(request: Request, body: dict = Body(...)):
    email = str(body.get("email", "")).strip().lower()
    pw = str(body.get("password", ""))
    ip = client_ip(request)
    ident = f"{ip}:{email}"
    if await _locked(ident):
        await audit(request, "login.locked", {"email": email}, status="fail")
        raise HTTPException(429, f"Trop de tentatives — compte verrouillé {LOCK_MINUTES} min")
    u = await db.users.find_one({"email": email}, {"_id": 0})
    if not u or not verify_password(pw, u.get("password_hash", "")):
        await _register_fail(ident)
        await audit(request, "login.fail", {"email": email}, status="fail")
        raise HTTPException(401, "Identifiants invalides")
    await _clear_fails(ident)
    await db.users.update_one({"id": u["id"]},
                              {"$set": {"last_login": datetime.now(timezone.utc).isoformat()}})
    await audit(request, "login", {"email": email}, user=u)
    return {"token": create_token(u), "user": public_user(u)}


@router.get("/me")
async def me(request: Request):
    return public_user(await current_user(request))


@router.post("/logout")
async def logout(request: Request):
    await audit(request, "logout")
    return {"ok": True}


@router.post("/change-password")
async def change_password(request: Request, body: dict = Body(...)):
    u = await current_user(request)
    old = str(body.get("old_password", ""))
    new = str(body.get("new_password", ""))
    full = await db.users.find_one({"id": u["id"]}, {"_id": 0})
    if not verify_password(old, full.get("password_hash", "")):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    if len(new) < 8:
        raise HTTPException(400, "Le nouveau mot de passe doit faire au moins 8 caractères")
    await db.users.update_one({"id": u["id"]}, {"$set": {"password_hash": hash_password(new)}})
    await audit(request, "password.change")
    return {"ok": True}


# ---------- user management (admin only) ----------
@router.get("/users")
async def list_users(request: Request, _=Depends(require_role("admin"))):
    users = await db.users.find({}, {"_id": 0, "password_hash": 0}).to_list(500)
    return [public_user(u) for u in users]


@router.post("/users")
async def create_user(request: Request, body: dict = Body(...), _=Depends(require_role("admin"))):
    email = str(body.get("email", "")).strip().lower()
    pw = str(body.get("password", ""))
    role = str(body.get("role", "viewer"))
    name = str(body.get("name", "")).strip() or email.split("@")[0]
    if not email or "@" not in email:
        raise HTTPException(400, "Email invalide")
    if len(pw) < 8:
        raise HTTPException(400, "Le mot de passe doit faire au moins 8 caractères")
    if role not in ROLES:
        raise HTTPException(400, f"Rôle invalide (attendu : {', '.join(ROLES)})")
    if await db.users.find_one({"email": email}):
        raise HTTPException(409, "Cet email existe déjà")
    u = {"id": str(uuid.uuid4()), "email": email, "password_hash": hash_password(pw),
         "name": name, "role": role, "created_at": datetime.now(timezone.utc).isoformat()}
    await db.users.insert_one(u)
    await audit(request, "user.create", {"email": email, "role": role})
    return public_user(u)


@router.patch("/users/{user_id}")
async def update_user(request: Request, user_id: str, body: dict = Body(...),
                      admin=Depends(require_role("admin"))):
    u = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not u:
        raise HTTPException(404, "Utilisateur introuvable")
    upd = {}
    if body.get("role"):
        if body["role"] not in ROLES:
            raise HTTPException(400, "Rôle invalide")
        if user_id == admin["id"] and body["role"] != "admin":
            raise HTTPException(400, "Impossible de changer votre propre rôle")
        if u["role"] == "admin" and body["role"] != "admin":
            admins = await db.users.count_documents({"role": "admin"})
            if admins <= 1:
                raise HTTPException(400, "Impossible de rétrograder le dernier administrateur")
        upd["role"] = body["role"]
    if body.get("name"):
        upd["name"] = str(body["name"]).strip()
    if body.get("password"):
        if len(str(body["password"])) < 8:
            raise HTTPException(400, "Le mot de passe doit faire au moins 8 caractères")
        upd["password_hash"] = hash_password(str(body["password"]))
    if upd:
        await db.users.update_one({"id": user_id}, {"$set": upd})
    await audit(request, "user.update", {"email": u["email"], "changes": list(upd.keys())})
    u2 = await db.users.find_one({"id": user_id}, {"_id": 0})
    return public_user(u2)


@router.delete("/users/{user_id}")
async def delete_user(request: Request, user_id: str, admin=Depends(require_role("admin"))):
    u = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not u:
        raise HTTPException(404, "Utilisateur introuvable")
    if user_id == admin["id"]:
        raise HTTPException(400, "Impossible de supprimer votre propre compte")
    if u["role"] == "admin":
        admins = await db.users.count_documents({"role": "admin"})
        if admins <= 1:
            raise HTTPException(400, "Impossible de supprimer le dernier administrateur")
    await db.users.delete_one({"id": user_id})
    await audit(request, "user.delete", {"email": u["email"]})
    return {"deleted": u["email"]}


# ---------- audit log (admin only) ----------
@router.get("/audit")
async def audit_log(request: Request, limit: int = 300, action: str = None,
                    _=Depends(require_role("admin"))):
    q = {"action": action} if action else {}
    rows = await db.audit_log.find(q, {"_id": 0}).sort("ts", -1).to_list(min(int(limit), 1000))
    return {"entries": rows, "count": len(rows)}
