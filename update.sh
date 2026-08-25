#!/usr/bin/env bash
#
# 🔄 Mise à jour de l'installation locale (Docker) — SDR Passive Recon.
#
# Le bundle React est COMPILÉ dans l'image Docker : sans reconstruction, l'UI
# reste figée sur l'ancienne version même après avoir récupéré le nouveau code.
# Ce script fait la mise à jour complète en préservant vos données (volume
# MongoDB) et votre clé de chiffrement (.env).
#
# Usage :  chmod +x update.sh && ./update.sh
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

command -v docker >/dev/null 2>&1 || { echo "✘ Docker n'est pas installé."; exit 1; }
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
  warn "docker-compose v1 détecté (fin de support, mais compatible avec ce projet)."
  compose_v2_hint
else
  echo "✘ Docker Compose est requis. Installez-le selon votre Docker :"
  compose_v2_hint
  exit 1
fi

# 1) Récupérer le nouveau code si c'est un dépôt git
if [ -d .git ]; then
  info "git pull…"
  git pull --ff-only || warn "git pull a échoué (modifications locales ?) — le code n'a peut-être pas été mis à jour."
else
  warn "Ce dossier n'est pas un dépôt git : le code doit être remplacé à la main."
  echo  "   → Recommandé : bouton « Save to Github » dans le chat, puis :"
  echo  "       git clone <votre-repo> sdr-passive-recon"
  echo  "   → Sinon : décompressez la nouvelle archive DANS CE MÊME DOSSIER"
  echo  "     (garder le même nom de dossier conserve la base MongoDB), en"
  echo  "     conservant le fichier .env, puis relancez ./update.sh"
  echo
fi

# 2) Version présente dans le code source (référence)
SRC_VER="$(grep -oP 'APP_VERSION\s*=\s*"\K[^"]+' backend/version.py 2>/dev/null || echo '?')"
info "Version du code source : ${SRC_VER}"

# 3) Reconstruction des images puis redémarrage.
#    Par défaut le cache Docker est conservé : les couches lourdes (GNU Radio +
#    compilation de gr-gsm) sont réutilisées et seul le code applicatif est
#    recopié → mise à jour en quelques dizaines de secondes.
#    `./update.sh --full` force une reconstruction complète (--no-cache).
if [ "${1:-}" = "--full" ]; then
  info "Reconstruction COMPLÈTE sans cache — 10 à 20 min (gr-gsm recompilé)…"
  $DC build --no-cache frontend backend
else
  info "Reconstruction des images (cache Docker conservé, quelques secondes)…"
  $DC build frontend backend
fi
info "Redémarrage de la stack…"
$DC up -d

# 4) Vérification : la version servie par l'API doit correspondre au code source
info "Vérification de la version servie par l'API…"
for _ in $(seq 1 30); do
  API_VER="$(curl -fsS http://localhost:8001/api/version 2>/dev/null | grep -oP '"version"\s*:\s*"\K[^"]+' || true)"
  [ -n "${API_VER:-}" ] && break
  sleep 2
done

echo
if [ "${API_VER:-}" = "$SRC_VER" ]; then
  ok "À jour : API v${API_VER} = code source v${SRC_VER}"
else
  warn "API v${API_VER:-injoignable} ≠ code source v${SRC_VER} — consultez : $DC logs -f backend"
  echo  "   Si l'écart persiste, forcez une reconstruction complète : ./update.sh --full"
fi
echo -e "\033[1;36m  Frontend :\033[0m http://localhost:3000   (faites Ctrl+Shift+R pour vider le cache du navigateur)"
echo -e "\033[1;36m  Version  :\033[0m badge en haut à droite de l'interface"
