#!/usr/bin/env bash
#
# 📡 SDR Passive Recon — Lancement Docker en une commande.
# Génère une clé de chiffrement (au 1er run) puis build + démarre toute la stack
# (MongoDB + backend radio + frontend). Branchez la clé RTL-SDR et c'est parti.
#
# Usage :  chmod +x docker-up.sh && ./docker-up.sh
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

info() { echo -e "\033[1;36m➜ $*\033[0m"; }
ok()   { echo -e "\033[1;32m✔ $*\033[0m"; }
warn() { echo -e "\033[1;33m⚠ $*\033[0m"; }

# Aide à l'installation de Compose v2 selon le paquet Docker réellement présent :
# `docker-compose-v2` (dépôt Ubuntu) dépend de docker.io et entre en conflit avec
# Docker CE, où le plugin s'appelle `docker-compose-plugin`.
compose_v2_hint() {
  if dpkg -s docker-ce >/dev/null 2>&1; then
    echo "   • Docker CE détecté  →  sudo apt install docker-compose-plugin"
  elif dpkg -s docker.io >/dev/null 2>&1; then
    echo "   • docker.io détecté  →  sudo apt install docker-compose-v2"
  else
    echo "   • Dépôt Ubuntu       →  sudo apt install docker.io docker-compose-v2"
    echo "   • Docker CE          →  sudo apt install docker-compose-plugin"
  fi
  echo "   • Sans apt (toujours valable) :"
  echo "       sudo mkdir -p /usr/local/lib/docker/cli-plugins"
  echo "       sudo curl -SL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-\$(uname -m) \\"
  echo "            -o /usr/local/lib/docker/cli-plugins/docker-compose"
  echo "       sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose"
}

# 1) Docker + Compose (v2 de préférence, v1 accepté)
command -v docker >/dev/null 2>&1 || { echo "✘ Docker n'est pas installé. https://docs.docker.com/engine/install/"; exit 1; }
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
  warn "docker-compose v1 détecté (fin de support, mais compatible avec ce projet)."
  echo "   Pour passer à Compose v2, voir la commande adaptée à votre Docker :"
  compose_v2_hint
else
  echo "✘ Docker Compose est requis. Installez-le selon votre Docker :"
  compose_v2_hint
  exit 1
fi
info "Compose utilisé : $DC"

# 2) Clé de chiffrement Fernet (générée une seule fois, stockée dans .env)
if [ ! -f .env ]; then
  KEY="$(head -c 32 /dev/urandom | base64 | tr '+/' '-_')"
  echo "XTRIX_SECRET_KEY=$KEY" > .env
  ok ".env généré (clé de chiffrement S XTRIX fraîche)."
else
  ok ".env déjà présent (conservé)."
fi

# 3) Rappel : blacklist du pilote DVB côté HÔTE (indispensable pour la clé RTL-SDR)
if [ ! -f /etc/modprobe.d/blacklist-rtl.conf ]; then
  warn "Le pilote TV DVB peut bloquer la clé RTL-SDR. Sur l'HÔTE, exécutez :"
  echo  "    echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtl.conf"
  echo  "    sudo reboot"
fi

# 4) Build + démarrage
info "Build & démarrage de la stack (la compilation de gr-gsm au 1er run peut prendre 10-20 min)…"
$DC up --build -d

echo
ok "Stack lancée 🎉"
echo -e "\033[1;36m  Frontend :\033[0m http://localhost:3000"
echo -e "\033[1;36m  Backend  :\033[0m http://localhost:8001/api/"
echo -e "\033[1;36m  Logs     :\033[0m $DC logs -f"
echo -e "\033[1;36m  Arrêter  :\033[0m $DC down"
echo
echo "👉 Branchez la clé RTL-SDR : le badge RTL-SDR passe au vert 🟢 dans l'UI."
