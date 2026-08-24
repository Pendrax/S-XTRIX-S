# PRD — Module local SDR de détection passive (RF Recon)

## Problème / Contexte
Outil web local mono-utilisateur pour Ubuntu destiné à l'analyse **passive et autorisée** de cellules radio (BTS) détectées via RTL-SDR, avec carte cartographique, journalisation temporelle et export vers Wireshark (GSMTAP/PCAP). Usage défensif / lab RF / pentest autorisé uniquement. **Aucune fonction offensive ou d'interception active.**

## Stack / Architecture
- Frontend: React 19 + react-router + react-query + Leaflet/OSM + Recharts + Phosphor icons. Thème "Tactical Minimalism" (dark SIGINT), IBM Plex Sans + JetBrains Mono.
- Backend: FastAPI (routes préfixées /api), moteur de scan/corrélation asynchrone.
- DB: MongoDB (sessions, observations, cells, events, points, artifacts).
- Modules backend: server.py (API), scan_engine.py (MockRTLSDR + corrélation + ScanManager), pcap.py (génération GSMTAP PCAP), importers.py (gr-gsm/CSV), enrichment.py (dataset local + adaptateur OpenCelliD), models.py, db.py.

## Personas
- Analyste RF unique, local, environnement contrôlé et autorisé.

## Choix utilisateur retenus
- Structure prête matériel réel + adaptateurs mockés (MockRTLSDR simulateur car pas de RTL-SDR en cloud).
- Import fichiers gr-gsm/CSV.
- Export PCAP GSMTAP téléchargeable + flux live UDP GSMTAP (127.0.0.1:4729).
- Enrichissement dataset local (OpenCelliD activable via OPENCELLID_API_KEY).
- Carte Leaflet + OpenStreetMap (dark tiles).
- Aucune authentification (mono-user local).

## Implémenté (2026-08-24) — MVP complet, testé 100% (17/17 backend, 3 vues frontend)
- **Sessions**: création (nom, bandes, point de mesure, notes), start/stop, liste, suppression avec nettoyage, résumé/stats.
- **Scan passif simulé**: MockRTLSDR génère observations réalistes (ARFCN, CID, LAC, MCC/MNC, puissance, opérateur, voisinage) toutes les ~2s autour du point de mesure.
- **Corrélation / événements**: new_cell, arfcn_change, power_shift, lost, reappear; stats de puissance par cellule; estimation heuristique de position (centroïde pondéré par puissance) avec score de confiance (indicatif si point unique).
- **Live Scan (vue 1)**: console signal temps réel, timeline compacte d'événements, cartes stats, import gr-gsm/CSV, toggle flux live GSMTAP.
- **Map & Cells (vue 2)**: carte Leaflet dark, cellules color-codées par opérateur (taille=confiance, pointillés=perdue), points de mesure, filtres (opérateur/statut/confiance/recherche), panneau latéral détail cellule (Métadonnées / graphe Puissance / Enrichissement), ajout point de mesure.
- **Session Replay (vue 3)**: export PCAP GSMTAP téléchargeable (valide Wireshark), liste artefacts, table événements filtrable, table cellules, comparaison inter-sessions (commune / seulement A / seulement B).
- **Enrichissement**: dataset local déterministe + adaptateur OpenCelliD (optionnel).

## Edge cases gérés
- Données RF instables (fade intermittent, mutations de cellules), doublons fusionnés par cell_key, GPS absent (point par défaut auto), estimation prudente si peu d'observations, nettoyage session.

## Implémenté — itérations suivantes
- **Mode RTL-SDR réel** (2026-08-24): sélecteur simulateur/hardware par session, adaptateur `RealRTLSDR` via `grgsm_scanner`, blocage si matériel absent. Testé 7/7.
- **Décodage GSM avancé (passif/légal)** (2026-08-24): module `gsm_decoder.py` (dissection GSMTAP + SI3 octet par octet, params broadcast, BA list), vue « Décodage GSM », décodeur hex, export transcription. Testé 9/9.
- **Position temps réel + Capture Wireshark** (2026-08-24): GPS navigateur (watchPosition) + fallback gpsd (`/api/gps/live`), marqueur live + accuracy + trajet auto-enregistré (points GPS → estimation), page « Capture Wireshark » (flux GSMTAP simulateur, `grgsm_livemon` réel bloqué sans matériel, export PCAP, instructions Wireshark). Testé 100%.

- **Spectre/Fréquences, Sécurité BTS (ANFR), Crypto & Intégrité** (2026-08-24):
  - Analyseur de spectre temps réel horodaté (barres puissance/fréquence par ARFCN + waterfall temps×ARFCN×puissance).
  - Import du registre officiel **ANFR** (825 517 sites, `anfr_bts` 2dsphere) + module **Sécurité BTS temps réel** : score fiable/suspect/rogue par cellule vs site officiel le plus proche (indice IMSI-catcher), overlay sites ANFR sur carte. `security.py`, endpoints `/anfr/stats|nearby`, `/sessions/{id}/security`.
  - Module **Crypto & Intégrité LÉGAL** (`integrity.py`) : empreintes SHA-256/512 des artefacts (chaîne de custody), manifest de session, calculateur de hash, identificateur, vérification. Endpoints `/crypto/hash|identify|verify`, `/sessions/{id}/integrity`.
  - ⚠️ Refus explicite du cracker A5/1 « Kraken » / « décodeur » SHA-256 (interception illégale + hash non réversible). Testé 100% (7/7 backend, 3 pages frontend).

## Backlog / À venir
- P1: Détection lost/reappear plus fine, scoring d'anomalies radio, rapports PDF/CSV.
- P1: Rejouabilité temporelle (slider replay) des observations.
- P2: Multi-récepteurs pour meilleure trilatération, import/export campagnes, Object Storage archivage externe.
- P2: Recherche cellules poussée côté Mongo (au-delà du cap 3000), rotation/archivage logs.

## Notes de déploiement / limites
- Le vrai scan RTL-SDR et le flux live vers Wireshark ne fonctionnent qu'en exécution locale Ubuntu (gr-gsm, Wireshark installés). En cloud, le simulateur produit des données de démonstration.
- La géolocalisation BTS reste **indicative**, non forensiquement exacte (RTL-SDR mono-récepteur).
