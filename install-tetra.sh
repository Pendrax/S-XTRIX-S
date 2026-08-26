#!/usr/bin/env bash
#
# install-tetra.sh — compile le décodeur TETRA open-source « tetra-kit »
# À L'INTÉRIEUR du conteneur backend (image existante = GNU Radio + gr-osmosdr).
#
# tetra-kit est OPTIONNEL : il n'est PAS embarqué dans l'image Docker pour ne pas
# l'alourdir. Ce script le compile une seule fois dans le volume persistant
# `tetra-kit` (monté sur /opt/tetra-kit), donc il SURVIT aux `docker compose up
# --build` / `./update.sh` suivants.
#
# Chaîne : phy (π/4-DQPSK, GNU Radio)  --UDP 42000-->  decoder  --UDP 42100(JSON)-->  recorder
# Dépôt  : https://gitlab.com/larryth/tetra-kit
#
# Usage :  ./install-tetra.sh          (build dans le conteneur Docker — recommandé)
#          ./install-tetra.sh --native (build sur l'hôte, sans Docker)
#
set -euo pipefail

REPO="https://gitlab.com/larryth/tetra-kit.git"
KIT_DIR="/opt/tetra-kit"

build_kit() {
  # Exécuté DANS l'environnement cible (conteneur ou hôte).
  set -e
  export DEBIAN_FRONTEND=noninteractive
  echo "==> Installation des dépendances de compilation…"
  apt-get update -qq
  apt-get install -y --no-install-recommends \
    git build-essential cmake pkg-config libboost-all-dev \
    gnuradio-dev gr-osmosdr sox >/dev/null 2>&1 || \
    apt-get install -y --no-install-recommends git build-essential cmake pkg-config sox

  if [ ! -d "$KIT_DIR/.git" ]; then
    echo "==> Clonage de tetra-kit dans $KIT_DIR…"
    rm -rf "$KIT_DIR"
    git clone --depth 1 "$REPO" "$KIT_DIR"
  else
    echo "==> Mise à jour de tetra-kit…"
    git -C "$KIT_DIR" pull --ff-only || true
  fi

  echo "==> Compilation (./build.sh)…"
  cd "$KIT_DIR"
  chmod +x build.sh 2>/dev/null || true
  ./build.sh

  echo "==> Génération de la couche phy (flowgraph GNU Radio → Python)…"
  cd "$KIT_DIR/phy"
  GRC=$(ls *.grc 2>/dev/null | head -1 || true)
  if [ -n "$GRC" ]; then
    grcc -o "$KIT_DIR/phy" "$GRC" 2>/dev/null || \
      echo "   (grcc a échoué — définissez TETRA_PHY_CMD ou générez le .py manuellement via gnuradio-companion)"
  fi

  echo ""
  echo "==> Vérification :"
  ls -la "$KIT_DIR/decoder/decoder" 2>/dev/null && echo "   decoder OK"  || echo "   ⚠️ decoder manquant"
  ls -la "$KIT_DIR/recorder/recorder" 2>/dev/null && echo "   recorder OK" || echo "   ⚠️ recorder manquant"
  ls "$KIT_DIR/phy/"*.py 2>/dev/null && echo "   phy python OK" || \
    echo "   ⚠️ phy python manquant — définissez TETRA_PHY_CMD dans backend/.env"
  echo ""
  echo "✅ tetra-kit installé dans $KIT_DIR"
  echo "   Redémarrez le backend puis ouvrez la page « Décodeur TETRA »."
}

if [ "${1:-}" = "--native" ]; then
  echo "### Build NATIF (hôte) ###"
  KIT_DIR="${TETRA_KIT_DIR:-$HOME/tetra-kit}"
  echo "TETRA_KIT_DIR = $KIT_DIR  (ajoutez-le à backend/.env)"
  build_kit
  exit 0
fi

# ---- Build dans le conteneur Docker ----
DC="docker compose"
if ! docker compose version >/dev/null 2>&1; then
  if command -v docker-compose >/dev/null 2>&1; then DC="docker-compose"; fi
fi

echo "### Build dans le conteneur backend ($DC) ###"
if ! $DC ps backend 2>/dev/null | grep -q "Up\|running"; then
  echo "==> Démarrage de la stack (backend requis)…"
  $DC up -d backend
  sleep 4
fi

# Copie ce script dans le conteneur et exécute la fonction build.
$DC exec -T backend bash -c "$(declare -f build_kit); KIT_DIR='$KIT_DIR'; REPO='$REPO'; build_kit"

echo "==> Redémarrage du backend pour prendre en compte tetra-kit…"
$DC restart backend
echo "✅ Terminé. Ouvrez http://localhost:3000 → « Décodeur TETRA »."
