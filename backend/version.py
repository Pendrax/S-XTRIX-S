"""Application version — used to detect a stale local build.

Bump APP_VERSION whenever a user-visible feature lands, and keep
frontend/src/lib/version.js in sync: the UI compares both and warns when a
Docker image was not rebuilt (the React bundle is baked at image build time).
"""
APP_VERSION = "1.8.0"
BUILD_DATE = "2026-06-26"

FEATURES = [
    "diagnostic radio (rtl_test / lsusb / gr-gsm)",
    "ingestion temps réel des trames GSMTAP en cellules",
    "compteur trames/s",
    "décodage SI1/SI2/SI2bis/SI2ter/SI3/SI4 (voisins BA list)",
    "capture SDCCH + chiffrement A5 réel",
    "alerte immédiate A5/0",
    "correctif port GSMTAP 4729 (gr-gsm) via --serverport",
    "balayage automatique des ARFCN (voisins de proche en proche)",
    "carte du balayage en direct (coloration par niveau de menace)",
    "saisie manuelle de la fréquence (MHz) et balayage par plage",
    "module grgsm_decode complet (BCCH/SDCCH/TCH, A5+Kc, voix)",
    "enregistrement d'une capture IQ (.cfile) depuis la clé RTL-SDR pour le décodeur",
    "indicateur de qualité de capture (RMS/écrêtage/DC)",
    "historique du chiffrement par cellule (frise + détection de bascule A5/0)",
]
