#!/usr/bin/env bash
#
# install-wideband.sh — installe les outils SDR large bande pour étendre les
# balayages au-delà du RTL-SDR (24–1766 MHz) : LTE / 5G / WiFi 5 GHz.
#
#   • HackRF     → hackrf_sweep   (1 MHz – 6 GHz)          [paquet: hackrf]
#   • USRP       → soapy_power + SoapySDR module UHD        [uhd-host, soapysdr-module-uhd]
#   • bladeRF    → soapy_power + SoapySDR module bladeRF    [soapysdr-module-bladerf]
#   • Airspy     → soapy_power + SoapySDR module Airspy     [soapysdr-module-airspy]
#   • LimeSDR    → soapy_power + SoapySDR module LMS7        [soapysdr-module-lms7]
#
# soapy_power émet du CSV au format rtl_power → réutilisé tel quel par le backend.
# Après installation, sélectionnez le SDR dans « Détecteur RF » ou
# « Contre-surveillance » ; les bandes LTE/5G apparaissent automatiquement.
#
# Usage :  ./install-wideband.sh            (dans le conteneur Docker backend)
#          ./install-wideband.sh --native   (sur l'hôte Ubuntu/Debian, sudo)
#
set -euo pipefail

install_tools() {
  set -e
  export DEBIAN_FRONTEND=noninteractive
  echo "==> apt-get update"
  apt-get update -y
  echo "==> Installation des outils SDR large bande…"
  apt-get install -y --no-install-recommends \
    hackrf libhackrf0 \
    soapysdr-tools libsoapysdr-dev python3-soapysdr \
    soapysdr-module-uhd soapysdr-module-bladerf soapysdr-module-airspy \
    soapysdr-module-lms7 soapysdr-module-rtlsdr soapysdr-module-hackrf \
    uhd-host libuhd-dev python3-pip \
    2>/dev/null || echo "   (certains paquets optionnels indisponibles — on continue)"
  echo "==> Installation de soapy_power (front-end de balayage)…"
  pip3 install --no-cache-dir soapy_power 2>/dev/null \
    || pip3 install --no-cache-dir --break-system-packages soapy_power 2>/dev/null \
    || echo "   (soapy_power non installé via pip — vérifiez pip3)"
  echo "==> Images FPGA UHD (USRP, optionnel)…"
  (uhd_images_downloader 2>/dev/null || /usr/lib/uhd/utils/uhd_images_downloader.py 2>/dev/null) || true
  echo ""
  echo "== Vérification =="
  command -v hackrf_sweep >/dev/null && echo "  ✅ hackrf_sweep : $(command -v hackrf_sweep)" || echo "  ❌ hackrf_sweep absent"
  command -v soapy_power  >/dev/null && echo "  ✅ soapy_power  : $(command -v soapy_power)"  || echo "  ❌ soapy_power absent"
  command -v SoapySDRUtil >/dev/null && SoapySDRUtil --info 2>/dev/null | grep -i "module" | head -8 || true
  echo ""
  echo "✅ Terminé. Branchez votre SDR large bande, puis choisissez-le dans"
  echo "   « Détecteur RF » / « Contre-surveillance » (bandes LTE/5G incluses)."
}

if [ "${1:-}" = "--native" ]; then
  echo "### Installation NATIVE (hôte) ###"
  if [ "$(id -u)" -ne 0 ]; then echo "Relancez avec sudo : sudo ./install-wideband.sh --native"; exit 1; fi
  install_tools
  exit 0
fi

# ---- Installation dans le conteneur Docker ----
DC="docker compose"
if ! docker compose version >/dev/null 2>&1; then
  if command -v docker-compose >/dev/null 2>&1; then DC="docker-compose"; fi
fi
echo "### Installation dans le conteneur backend ($DC) ###"
if ! $DC ps backend 2>/dev/null | grep -q "Up\|running"; then
  echo "==> Démarrage du backend…"; $DC up -d backend; sleep 4
fi
$DC exec -T backend bash -c "$(declare -f install_tools); install_tools"
echo ""
echo "ℹ️  Ces paquets système sont installés dans le conteneur en cours. Pour qu'ils"
echo "    persistent après un rebuild d'image, ajoutez-les au Dockerfile du backend."
echo "==> Terminé. Ouvrez « Détecteur RF » → sélecteur SDR."
