#!/usr/bin/env bash
#
# 📡 SDR Passive Recon — Installateur local (Ubuntu/Debian)
# Installe les dépendances radio (RTL-SDR + gr-gsm), le backend (FastAPI) et le
# frontend (React), puis génère les fichiers .env. 100% passif / légal.
#
# Usage :  chmod +x install.sh && ./install.sh
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"

info()  { echo -e "\033[1;36m➜ $*\033[0m"; }
ok()    { echo -e "\033[1;32m✔ $*\033[0m"; }
warn()  { echo -e "\033[1;33m⚠ $*\033[0m"; }
die()   { echo -e "\033[1;31m✘ $*\033[0m"; exit 1; }

[ -d "$BACKEND" ] && [ -d "$FRONTEND" ] || die "Lancez ce script depuis la racine du dépôt (dossiers backend/ et frontend/ attendus)."

# ─── 1. Paquets système (radio + outils) ────────────────────────────────────
if command -v apt-get >/dev/null 2>&1; then
  info "Installation des paquets système (RTL-SDR, gr-gsm, Wireshark, Python, Node)…"
  sudo apt-get update
  sudo apt-get install -y \
    rtl-sdr gr-gsm wireshark \
    python3 python3-venv python3-pip \
    curl git build-essential || warn "Certains paquets n'ont pas pu être installés (gr-gsm peut nécessiter une compilation manuelle selon votre version d'Ubuntu)."
  ok "Paquets système installés."
else
  warn "apt-get introuvable : installez manuellement rtl-sdr, gr-gsm, wireshark, python3, node/yarn."
fi

# ─── 2. Débloquer la clé RTL-SDR (piège classique : pilote TV DVB) ───────────
if [ ! -f /etc/modprobe.d/blacklist-rtl.conf ]; then
  info "Désactivation du pilote TV DVB qui bloque la clé RTL-SDR…"
  echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtl.conf >/dev/null
  warn "Un redémarrage sera nécessaire pour que la clé RTL-SDR soit reconnue (sudo reboot)."
else
  ok "Pilote DVB déjà blacklisté."
fi

# ─── 3. Node.js / Yarn ───────────────────────────────────────────────────────
if ! command -v node >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    info "Node.js absent — installation de Node.js 20 LTS (NodeSource)…"
    if curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt-get install -y nodejs; then
      ok "Node.js $(node -v) installé."
    else
      warn "Échec de l'installation auto de Node.js. Installez Node 18+ manuellement (https://nodejs.org) puis relancez."
    fi
  else
    warn "Node.js absent. Installez Node 18+ (https://nodejs.org) puis relancez."
  fi
fi
if command -v node >/dev/null 2>&1 && ! command -v yarn >/dev/null 2>&1; then
  info "Activation de Yarn via corepack…"
  sudo corepack enable 2>/dev/null || corepack enable 2>/dev/null || sudo npm install -g yarn 2>/dev/null || warn "Installez Yarn manuellement (sudo npm i -g yarn)."
fi

# ─── 4. Backend : venv + dépendances Python (Python 3.9+ requis) ─────────────
info "Configuration du backend (environnement virtuel Python)…"
cd "$BACKEND"

# numpy/pandas/pyjwt exigent Python >= 3.9 → trouver le meilleur interpréteur
PYBIN=""
for c in python3.12 python3.11 python3.10 python3.9; do
  if command -v "$c" >/dev/null 2>&1; then PYBIN="$c"; break; fi
done
if [ -z "$PYBIN" ] && command -v python3 >/dev/null 2>&1 \
   && python3 -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,9) else 1)' 2>/dev/null; then
  PYBIN="python3"
fi
# Aucun Python 3.9+ dispo : installer Python 3.11 via deadsnakes (apt)
if [ -z "$PYBIN" ]; then
  if command -v apt-get >/dev/null 2>&1; then
    info "Python 3.9+ introuvable — installation de Python 3.11 (deadsnakes)…"
    sudo apt-get install -y software-properties-common
    sudo add-apt-repository -y ppa:deadsnakes/ppa
    sudo apt-get update
    sudo apt-get install -y python3.11 python3.11-venv python3.11-dev
    PYBIN="python3.11"
  else
    die "Python 3.9+ requis (numpy/pandas/pyjwt). Installez Python 3.11 puis relancez."
  fi
fi
# S'assurer que le module venv est disponible pour cet interpréteur
if ! "$PYBIN" -m venv --help >/dev/null 2>&1; then
  command -v apt-get >/dev/null 2>&1 && { sudo apt-get install -y "${PYBIN}-venv" 2>/dev/null || sudo apt-get install -y python3-venv; }
fi
ok "Interpréteur backend : $("$PYBIN" --version 2>&1)"

rm -rf .venv
"$PYBIN" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip setuptools wheel >/dev/null
pip install -r requirements.txt
ok "Dépendances backend installées."

# ─── 5. backend/.env (généré si absent, clé de chiffrement fraîche) ──────────
if [ ! -f "$BACKEND/.env" ]; then
  info "Génération de backend/.env…"
  SECRET="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
  cat > "$BACKEND/.env" <<EOF
MONGO_URL="mongodb://localhost:27017"
DB_NAME="sdr_recon"
CORS_ORIGINS="*"
XTRIX_SECRET_KEY="$SECRET"
EOF
  ok "backend/.env créé (clé de chiffrement S XTRIX générée)."
else
  ok "backend/.env déjà présent (conservé)."
fi
deactivate

# ─── 6. Frontend : dépendances + .env ────────────────────────────────────────
info "Installation des dépendances frontend (yarn)…"
cd "$FRONTEND"
yarn install
if [ ! -f "$FRONTEND/.env" ]; then
  echo 'REACT_APP_BACKEND_URL=http://localhost:8001' > "$FRONTEND/.env"
  ok "frontend/.env créé (REACT_APP_BACKEND_URL=http://localhost:8001)."
else
  ok "frontend/.env déjà présent (conservé)."
fi

# ─── 7. MongoDB ──────────────────────────────────────────────────────────────
if command -v mongod >/dev/null 2>&1; then
  ok "MongoDB détecté (mongod)."
elif command -v docker >/dev/null 2>&1; then
  warn "MongoDB non installé — un conteneur Docker sera lancé au démarrage (voir run_local.sh)."
else
  warn "MongoDB absent : installez MongoDB Community ou Docker (https://www.mongodb.com/try/download/community)."
fi

echo
ok "Installation terminée 🎉"
echo -e "\033[1;36mProchaines étapes :\033[0m"
echo "  1) Si demandé, redémarrez pour activer la clé RTL-SDR :  sudo reboot"
echo "  2) Branchez la clé RTL-SDR puis vérifiez :               rtl_test -t"
echo "  3) Lancez l'application :                                ./run_local.sh"
echo "  4) Ouvrez http://localhost:3000  →  le badge RTL-SDR passe au vert 🟢"
