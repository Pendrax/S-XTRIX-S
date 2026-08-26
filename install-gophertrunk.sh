#!/usr/bin/env bash
#
# install-gophertrunk.sh — installe le scanner radio numérique trunked
# « GopherTrunk » (github.com/MattCheramie/GopherTrunk) dans le volume persistant
# /opt/gophertrunk.  Binaire Go statique UNIQUE, zéro dépendance C : suit les
# canaux de contrôle trunked (P25 / DMR / TETRA / NXDN / Motorola Type II /
# EDACS / LTR / MPT 1327 / dPMR / D-STAR / YSF) et décode les appels vocaux.
#
# GopherTrunk est OPTIONNEL : il n'est PAS embarqué dans l'image Docker. Ce
# script télécharge le binaire release une seule fois dans le volume persistant
# `gophertrunk` (monté sur /opt/gophertrunk) — il SURVIT aux `./update.sh`.
#
# Le backend S XTRIX S détecte le binaire, peut le lancer en mode headless
# (REST API :8080) et fait le proxy de son journal d'appels / voix dans la
# page « GopherTrunk ».
#
# Usage :  ./install-gophertrunk.sh              (dans le conteneur Docker)
#          ./install-gophertrunk.sh --native     (sur l'hôte, sans Docker)
#          GOPHERTRUNK_VERSION=v1.0.4 ./install-gophertrunk.sh
#
set -euo pipefail

VERSION="${GOPHERTRUNK_VERSION:-v1.0.4}"
KIT_DIR="/opt/gophertrunk"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) GARCH=amd64 ;;
  aarch64|arm64) GARCH=arm64 ;;
  *) GARCH=amd64 ;;
esac

install_binary() {
  set -e
  mkdir -p "$KIT_DIR"
  cd "$KIT_DIR"
  URL="https://github.com/MattCheramie/GopherTrunk/releases/download/${VERSION}/gophertrunk-${VERSION}-linux-${GARCH}.tar.gz"
  echo "==> Téléchargement : $URL"
  if command -v curl >/dev/null 2>&1; then
    curl -fL -o gt.tar.gz "$URL"
  else
    wget -O gt.tar.gz "$URL"
  fi
  echo "==> Extraction…"
  tar xzf gt.tar.gz --strip-components=1 2>/dev/null || tar xzf gt.tar.gz
  rm -f gt.tar.gz
  BIN="$(find "$KIT_DIR" -maxdepth 2 -name gophertrunk -type f | head -1 || true)"
  if [ -n "$BIN" ] && [ "$BIN" != "$KIT_DIR/gophertrunk" ]; then
    cp "$BIN" "$KIT_DIR/gophertrunk"
  fi
  chmod +x "$KIT_DIR/gophertrunk" 2>/dev/null || true
  if [ -f "$KIT_DIR/config.example.yaml" ] && [ ! -f "$KIT_DIR/config.yaml" ]; then
    cp "$KIT_DIR/config.example.yaml" "$KIT_DIR/config.yaml"
    echo "   config.yaml créé depuis config.example.yaml (à éditer : vos systèmes trunked)"
  fi
  echo ""
  "$KIT_DIR/gophertrunk" version 2>/dev/null || echo "   (le binaire ne répond pas à 'version' — vérifiez l'architecture)"
  echo ""
  echo "✅ GopherTrunk installé dans $KIT_DIR"
  echo "   1) Éditez $KIT_DIR/config.yaml (SDR + systèmes trunked)."
  echo "   2) Ouvrez la page « GopherTrunk » → « Démarrer le démon »."
}

if [ "${1:-}" = "--native" ]; then
  echo "### Build NATIF (hôte) ###"
  KIT_DIR="${GOPHERTRUNK_DIR:-$HOME/gophertrunk}"
  echo "GOPHERTRUNK_DIR = $KIT_DIR  (ajoutez-le à backend/.env)"
  install_binary
  exit 0
fi

# ---- Installation dans le conteneur Docker ----
DC="docker compose"
if ! docker compose version >/dev/null 2>&1; then
  if command -v docker-compose >/dev/null 2>&1; then DC="docker-compose"; fi
fi

echo "### Installation dans le conteneur backend ($DC) ###"
if ! $DC ps backend 2>/dev/null | grep -q "Up\|running"; then
  echo "==> Démarrage de la stack (backend requis)…"
  $DC up -d backend
  sleep 4
fi

$DC exec -T backend bash -c "$(declare -f install_binary); VERSION='$VERSION'; KIT_DIR='$KIT_DIR'; GARCH='$GARCH'; install_binary"

echo "==> Terminé. Ouvrez http://localhost:3000 → « GopherTrunk »."
