#!/usr/bin/env bash
#
# 📡 SDR Passive Recon — Lancement local
# Démarre MongoDB (si besoin), le backend FastAPI (port 8001) et le frontend
# React (port 3000). Ctrl+C arrête proprement les deux services.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"

info() { echo -e "\033[1;36m➜ $*\033[0m"; }
ok()   { echo -e "\033[1;32m✔ $*\033[0m"; }

# ─── MongoDB ─────────────────────────────────────────────────────────────────
if command -v mongod >/dev/null 2>&1; then
  if ! pgrep -x mongod >/dev/null 2>&1; then
    info "Démarrage de MongoDB (mongod)…"
    sudo systemctl start mongod 2>/dev/null || (mkdir -p "$ROOT/.mongo-data" && mongod --dbpath "$ROOT/.mongo-data" --fork --logpath "$ROOT/.mongo.log")
  fi
  ok "MongoDB en cours d'exécution."
elif command -v docker >/dev/null 2>&1; then
  if ! docker ps --format '{{.Names}}' | grep -q '^sdr-mongo$'; then
    info "Démarrage de MongoDB via Docker…"
    docker run -d --name sdr-mongo -p 27017:27017 -v sdr-mongo-data:/data/db mongo:7 >/dev/null 2>&1 \
      || docker start sdr-mongo >/dev/null
  fi
  ok "MongoDB (Docker) en cours d'exécution."
else
  echo "⚠ MongoDB introuvable — installez MongoDB ou Docker avant de continuer." && exit 1
fi

# ─── Backend ─────────────────────────────────────────────────────────────────
info "Démarrage du backend FastAPI (http://localhost:8001)…"
cd "$BACKEND"
# shellcheck disable=SC1091
source .venv/bin/activate
uvicorn server:app --host 0.0.0.0 --port 8001 --reload &
BACK_PID=$!

# ─── Frontend ────────────────────────────────────────────────────────────────
info "Démarrage du frontend React (http://localhost:3000)…"
cd "$FRONTEND"
yarn start &
FRONT_PID=$!

cleanup() {
  echo
  info "Arrêt des services…"
  kill "$BACK_PID" "$FRONT_PID" 2>/dev/null || true
  exit 0
}
trap cleanup INT TERM

ok "Application lancée → http://localhost:3000  (Ctrl+C pour arrêter)"
wait
