"""Application version — used to detect a stale local build.

Bump APP_VERSION whenever a user-visible feature lands, and keep
frontend/src/lib/version.js in sync: the UI compares both and warns when a
Docker image was not rebuilt (the React bundle is baked at image build time).
"""
APP_VERSION = "2.15.0"
BUILD_DATE = "2026-12-30"

FEATURES = [
    "Suivi tactique : rejeu temporel des pistes (frise + lecture accélérée ×10 à ×3600, historique réel conservé 7 jours), zones de geofencing dessinées à main levée (polygones) avec ETA d'intrusion prédite",
    "Assistant IA : sélecteur de moteur (Auto / Local / Cloud) et choix du modèle cloud (Claude, GPT, Gemini) depuis la page",
    "Suivi tactique unifié (/tracker) : fusion multi-capteurs (ADS-B avion, AIS navire, cellulaire/TMSI, SIGINT RF, Rogue BTS, radiogoniométrie KrakenSDR) en pistes uniques sur une carte tactique temps réel — trajectoire qui s'estompe, filtre de Kalman (vecteur vitesse/cap + position prédite à T+30s), fusion spatiale (union-find), verrouillage de cible + fiche détaillée, zones d'alerte / geofencing (entrée/sortie → webhook Station 24/7), analyse IA locale de piste (Ollama)",
    "BTS Guardian : moniteur passif anti-clone / anti-spoof — empreinte des cellules de confiance (ARFCN, hash SI, voisins, A5 attendu, puissance) + détection de clonage/usurpation (CGI déplacé, downgrade A5/0, voisins vidés, sur-puissance), alertes vers Menaces temps réel",
    "modules RF : ADS-B aviation (1090 MHz), AIS maritime (162 MHz), survey spectre large bande + heatmap d'occupation, moniteur de brouillage/spoofing GNSS L1 — 100% passifs, données réelles, endpoints /ingest testables",
    "tableau de bord Menaces temps réel : agrégation Rogue BTS + scanners TSCM hostiles + cibles TMSI re-paginées + détections SIGINT sur une carte unifiée + flux d'alertes 24/7",
    "rapport de terrain signé PDF/CSV (chaîne de custody SHA-256 + HMAC)",
    "multi-récepteur : plusieurs ARFCN en parallèle (multi-clés + large bande channelisée)",
    "détecteur de paging (débit de Paging Request par cellule, signature IMSI-catcher)",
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
    "alarme + toast renforcés sur bascule chiffré → A5/0",
    "mini-lecteur des voix décodées (TCH) dans la liste des fichiers",
    "décodeur TETRA (tetra-kit : phy π/4-DQPSK → decoder → recorder, voix, SDS, talkgroups, chiffrement)",
    "IMSI/TMSI catcher (portage natif de 95M730c : identités paginées sur CCCH + LAC/CI/opérateur)",
    "détecteur RF toute fréquence (balayage rtl_power + base RF-Protocol-Database 692 protocoles Sub-GHz)",
    "cascade balayage RF → livemon (porteuse GSM détectée → écoute directe du canal)",
    "station 24/7 autonome (watchdog du balayage + alertes webhook sur A5/0, paging flood, nouvelle IMSI)",
    "assistant IA local (Ollama/mistral) avec repli cloud automatique (Emergent LLM · Claude Sonnet 4.6) : analyse des menaces, Q&R, synthèse, actions défensives — 100% local si Ollama présent, sinon cloud sécurisé pour rester fonctionnel en déploiement 24/7",
    "cascade rtl_433 (décodage réel des capteurs/télécommandes 433/868/915 MHz depuis le détecteur RF)",
    "navigation groupée repliable + en-têtes uniformes + transitions fluides",
    "radiogoniométrie KrakenSDR (relèvements DoA → triangulation + trilatération RSSI → source sur carte)",
    "station : journal d'événements persistant (A5/0 noté) + surveillance rtl_433 continue",
    "module SIGINT / RF Map : détections multi-protocoles (GSM/WiFi/BLE/PMR-446), flag Karma/Pineapple/Rogue, triangulation RSSI d'un émetteur sur carte",
    "carte KrakenSDR : ellipse d'incertitude réelle (matrice de covariance) + piste GPS du récepteur tracée",
    "auto-goniométrie IA : radiogoniométrie KrakenSDR déclenchée automatiquement sur Rogue BTS confirmée + alerte position estimée",
    "pont GopherTrunk : scanner radio numérique trunked (P25/DMR/TETRA/NXDN/Motorola/EDACS/LTR) — démon Go headless + journal d'appels + voix décodées",
    "décodeur TMSI EAP-SIM/AKA (3GPP S3-020654) : pseudonyme → IMSI par clé AES du serveur 3GPP-AAA",
    "mappeur MSISDN→TMSI (attaque par intersection d'ensembles, port tmsi-sniffer) sur le flux de paging réel",
    "contre-surveillance / TSCM (port rf_surveillance) : détection de scanners hostiles (séquentiel/aléatoire/ciblé/sonde active) + empreinte d'appareil + score de menace 0-10",
    "support SDR large bande (HackRF/USRP/bladeRF/Airspy/LimeSDR via hackrf_sweep/soapy_power) + bandes LTE/5G (700/800/900/1800/2100/2600 MHz, n78 3.5 GHz)",
    "carte live GopherTrunk : appels trunked épinglés par talkgroup géolocalisé",
]
