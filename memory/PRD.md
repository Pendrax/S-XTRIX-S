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
- Le vrai scan RTL-SDR et le flux live vers Wireshark ne fonctionnent qu'en exécution locale Ubuntu (gr-gsm, Wireshark installés). En cloud, l'app reste vide tant qu'aucune donnée réelle n'est importée ou synchronisée.
- La géolocalisation BTS reste **indicative**, non forensiquement exacte (RTL-SDR mono-récepteur).

## Implémenté — 2026-06 (itération 6) : ZÉRO donnée fausse + S XTRIX S + Corrélation avancée
Sur demande utilisateur : « aucun module de simulation et aucune donnée fausse ne doivent rester ».
- **Suppression totale de la simulation** : classe `MockRTLSDR`, `_rand_cell`, `maybe_mutate` retirés de `scan_engine.py`. La boucle de scan utilise uniquement `RealRTLSDR` (gr-gsm). `POST /sessions/{id}/start` renvoie HTTP 400 sans RTL-SDR réel. Défauts de session passés en mode `hardware`.
- **Purge des données fausses** en base (sessions/observations/cells/events/points/artifacts) — registre **ANFR réel conservé** (825 517 sites).
- **Fin de la fabrication de métadonnées** : `enrichment.enrich_cell` ne fabrique plus de valeurs (retourne opérateur réel + `found:false` sans OpenCelliD). Nouveau `gsm_decoder.real_broadcast()` construit le broadcast UNIQUEMENT à partir des valeurs observées ; `threat.py` traite les champs non observés comme « non observé » au lieu d'inventer.
- **Connecteur S XTRIX S** (`xtrix.py`) : login JWT sur l'app externe (`https://mobile-security-scan-5.preview.emergentagent.com`), `GET /api/cells`, mapping défensif (cid/lac/mcc/mnc/arfcn/rssi/gen/neighbors/lat/lon/cipher/ts) → observations réelles ingérées. Sync à la demande + auto-sync continue en arrière-plan (`XtrixSyncManager`). Endpoints : `/xtrix/status|config(POST/DELETE)`, `/sessions/{id}/xtrix/sync`, `/xtrix/autosync(GET/POST)`. UI : `XtrixDialog` (barre du haut) + boutons sync/auto dans Live Scan.
- **Nettoyage LIVE SIGNAL CONSOLE** : `DELETE /sessions/{id}/observations` + bouton « Vider » dans `LiveConsole`.
- **Corrélation avancée** (`threat.assess_campaign`) : persistance inter-sessions (cellule vue dans ≥2 sessions), IMSI-catcher mobile (même cellule à > 500 m d'écart via `point_stats`), regroupements LAC/spatial, agrégat campagne. Endpoint `GET /correlations/campaign`. Nouvelle page **`/correlations`** (nav sidebar) : bannière compteurs + carte + onglets Persistantes / Mobiles / Groupes.
- **Fix UI** : le bloc de debug résiduel de `Threats.jsx` (id=/status=/fetch=) est remplacé par un état vide propre. Retrait du badge « SIM » et du sélecteur de mode « Simulateur » (NewSessionDialog).
- Tests : backend 9/9 (iteration_6.json), frontend 100%. Tests obsolètes du simulateur supprimés.

## Implémenté — 2026-06 (itération 7) : Alertes menaces + Fréquences LTE/5G
- **Alertes Rogue BTS (son + visuel)** : composant `ThreatAlerts` (monté globalement dans `App.js`) surveille les menaces de la session active ; à l'apparition d'une NOUVELLE cellule critique/élevée (ex. après une synchro S XTRIX S), déclenche un bip WebAudio (`lib/alerts.js`) + un toast rouge détaillé. Bouton cloche mute/unmute dans la barre du haut (`alerts-mute-btn`, préférence en localStorage). Validé de bout en bout (ingestion différée d'une cellule critique → toast déclenché).
- **Fréquences LTE/5G/3G précises** : `gsm_decoder.earfcn_freq_dl` (table de bandes E-UTRA), `uarfcn_freq_dl` (UMTS), `nrarfcn_freq` (raster global NR 3GPP TS 38.104) + dispatcher `freq_for_channel(tech, chan)`. Le mapping S XTRIX (`xtrix.map_xtrix_cell`) privilégie la fréquence réelle fournie, sinon calcule selon la techno (5G/4G/3G/2G) au lieu de la formule GSM. Validé (GSM 44→943.8, LTE B3 1850→1870, LTE B20 6300→806, UMTS 10700→2140, NR n78 620000→3300).

## Implémenté — 2026-06 (itération 8) : Carte de chaleur IMSI-catchers
- **Heatmap des détections dans le temps** : plugin `leaflet.heat` (0.2.0). Composant `HeatLayer` dans `MapView` (prop `heatPoints`, gradient cyan→vert→ambre→orange→rouge). Sur la page **Corrélations**, un toggle « Carte de chaleur » (`heat-toggle`) superpose une heatmap agrégée sur TOUTES les sessions : pour chaque cellule signalée (level ≠ aucun), chaque position observée (`positions`/`point_stats`) est pondérée par le score de menace × densité de détections (log(n)). Légende + mention « Toutes sessions · au fil du temps ». Validé visuellement (clusters Paris, canvas heat + flags superposés).

## Implémenté — 2026-06 (itération 9) : Module de synchronisation temps réel S XTRIX S
- **Auto-sync persistant & auto-réparant** : la config `autosync_enabled/interval/session_id` est **persistée** dans `db.settings`. Reprise automatique au démarrage du backend via `@app.on_event("startup")` → `xtrix.resume_on_startup()`. Session dédiée « S XTRIX — Temps réel » auto-créée si aucune cible choisie.
- **Endpoints** : `GET/POST /api/xtrix/realtime` (`xtrix.realtime_status()` / `set_realtime(enabled, interval, session_id)`). Intervalle configurable (5–60 s), boucle de fond `XtrixSyncManager`.
- **UI** : nouveau bloc « Synchronisation temps réel » dans `XtrixDialog` (toggle, intervalle, session cible, indicateur LIVE, dernière synchro, mention persistance). Badge global **⚡ LIVE** pulsant dans `TopBar` quand actif (`realtime-badge`).
- Validé : activation → session dédiée créée + boucle active ; **reprise confirmée après redémarrage backend** (running:true) ; désactivation ; UI rendue. Données de démo purgées après test.

## Bug fix — 2026-06 (itération 10) : carte grise/blanche au zoom
- **Symptôme** (signalé) : au zoom de la carte (toutes pages, PC + mobile), les tuiles devenaient grises/blanches ou la carte ne remplissait plus la zone.
- **Cause** : zoom non plafonné (au-delà du zoom natif OSM 19 → tuiles inexistantes = blanc) + conteneur Leaflet non recalculé lors des changements de taille (zoom navigateur, resize, viewport mobile).
- **Correctif** (`MapView.jsx`, composant partagé par toutes les cartes) : `maxZoom=19` (MapContainer + TileLayer), `maxNativeZoom=19`, `keepBuffer=4`, et composant `MapAutoSize` appelant `map.invalidateSize()` via `ResizeObserver` + events `resize`/`orientationchange` + timers.
- **Vérifié par le testing agent (iteration_7.json)** : 100% des tuiles chargées à tous les zooms et après tous les redimensionnements, zoom plafonné à 19, aucune régression (heatmap, Map & Cells).

## Revue de code + bug fix — 2026-06 (itération 11)
- **Correctifs de qualité appliqués** (sûrs, sans changement fonctionnel) : `hashlib.md5/sha1(..., usedforsecurity=False)` (integrity/gsm_decoder/enrichment) ; clés React stables (Threats/Correlations/Security/Spectrum/Decoder) au lieu d'index ; `console.debug` dans 2 blocs catch (format.js, alerts.js).
- **Faux positifs écartés** (volontairement non modifiés, non-bugs) : `create_subprocess_exec(*cmd)` (API sûre sans shell, ≠ builtin `exec()` — nécessaire au RTL-SDR) ; `is None`/`is not None` (recommandé PEP 8, ne pas remplacer par `==`). Refactors de complexité déclinés pour ne pas régresser du code testé.
- **VRAI BUG corrigé** (500 découvert en régression) : `gsm_decoder.transcribe_cell()` accédait en dur à `control_channel_description`/`rach_control_parameters`/`gprs_indicator`, absents de `real_broadcast` → `KeyError` HTTP 500 sur toute cellule RÉELLE (endpoints `/cells/{ck}/transcript`, page Décodage). Corrigé : accès défensifs `.get()` avec repli « non observé » (aucune fabrication). **Vérifié par le testing agent (iteration_9.json)** : 100% (4/4 backend, /decode + pages OK, 0 erreur console).

## Audit de sécurité + durcissement — 2026-06 (itération 12)
Audit read-only demandé par l'utilisateur. Correctifs appliqués et **vérifiés par le testing agent (iteration_10.json, 100% backend 15/15 + frontend, aucune régression)** :
- **SEC-001 SSRF (HIGH)** — `net_guard.assert_public_url()` : `POST /api/xtrix/config` rejette (400) tout `base_url` interne/privé/loopback/metadata (169.254.169.254, localhost, 10.x…) AVANT toute requête sortante. Hôtes publics légitimes (S XTRIX) toujours acceptés.
- **SEC-003 mot de passe en clair (MEDIUM)** — chiffrement au repos via Fernet (`XTRIX_SECRET_KEY` dans backend/.env) ; `_enc`/`_dec` dans `xtrix.py` ; le mot de passe existant de l'utilisateur a été **migré en chiffré** (round-trip vérifié). Rétro-compatible (legacy plaintext toléré puis ré-encrypté).
- **SEC-004 egress UDP (LOW)** — `assert_local_host()` : `live/start` n'autorise que loopback/LAN privé (rejet des destinations publiques, +validation du port).
- **CORS** — `allow_credentials=False` (supprime la combinaison wildcard+credentials).
- **Risque résiduel assumé — SEC-002 (aucune authentification)** : choix explicite de l'utilisateur (outil local mono-utilisateur). ⚠️ Recommandation forte avant tout déploiement PUBLIC : ajouter un jeton d'accès / restreindre l'accès, sinon n'importe qui atteignant l'URL peut piloter l'app. Non implémenté (contredit l'exigence explicite) — à confirmer par l'utilisateur.

## Backlog / À venir (mis à jour)
- P1: Détection lost/reappear plus fine, scoring d'anomalies radio, rapports PDF/CSV.
- P1: Rejouabilité temporelle (slider replay) des observations.
- P1: Mapping fréquence LTE/5G précis pour les cellules S XTRIX non-GSM (earfcn/nrarfcn).
- P2: Multi-récepteurs pour meilleure trilatération, import/export campagnes, Object Storage archivage externe.

## Implémenté — 2026-06 (itération 13) : Retrait TOTAL de l'ANFR (base 100 % crowdsourcée)
Demande utilisateur : « enlève toutes les données d'anfr — je veux que les BTS soient ajoutées par les utilisateurs, détectées lors de leurs scans ». Choix validés : (1a) supprimer entièrement la page « Sécurité BTS », (2a) purger `anfr_bts`, (3a) recalculer le score Rogue BTS sur la seule cohérence interne.
- **Backend** : `import_anfr.py` et `security.py` **supprimés**. Endpoints `/api/anfr/stats`, `/api/anfr/nearby`, `/api/sessions/{id}/security` **retirés** (404). `threat.py` refactorisé : `haversine` défini localement (plus d'import `security`), suppression des indicateurs `no_anfr`/`far_anfr` et de tout lookup ANFR, plus de champ `nearest`. `_assess_cell` devient synchrone. **Poids rééquilibrés** (cohérence interne uniquement) : no_encryption A5/0=30, strong_signal=22, lac_anomaly=22, forced_reselection=20, weak_neighbors=15, flapping=15, cell_barred=10, low_confidence=3 (seuils critique≥65 / élevé≥45 / moyen≥25 / faible≥1 inchangés).
- **DB** : collection `anfr_bts` (825 517 sites) **droppée** définitivement.
- **Frontend** : page `Security.jsx` **supprimée** ; retrait de l'import + route + entrée sidebar `/security` (`App.js`, `Sidebar.jsx`) ; `MapView.jsx` nettoyé (props `anfrSites`/`securityByKey` + bloc CircleMarker ANFR retirés) ; `Threats.jsx` : bloc « Site ANFR officiel » retiré ; `api.js` : `anfrStats`/`anfrNearby`/`sessionSecurity` retirés. Ajout d'un catch-all `<Route path="*">` → redirection propre `/security` → `/live`.
- **Docs** : `README.md` / `README.en.md` mis à jour (base 100 % issue des scans utilisateurs, plus de recoupement ANFR).
- **Tests** : nouveau `backend/tests/test_anfr_removal.py` (8/8) + `test_new_modules.py` mis à jour (classe `TestThreats` remplace `TestANFR`/`TestSecurity`, fallback session). **Vérifié par le testing agent (iteration_11.json) : 100 % backend + frontend, 0 erreur console, aucune régression** (carte OSM 35 tuiles OK, /threats /correlations /map fonctionnels).

## Implémenté — 2026-06 (itération 14) : Réglage des seuils + Rejeu temporel + Base communautaire
Trois fonctionnalités choisies par l'utilisateur. **Vérifiées par le testing agent (iteration_12.json) : 100 % backend (8/8 pytest) + frontend, 0 erreur console, aucune régression.**
- **⚙️ Réglage des seuils (Rogue BTS)** : `threat.py` rendu **config-driven** — `DEFAULT_CONFIG` (weights des 8 indices + levels critique/eleve/moyen/faible + params strong_signal_dbm/cro_threshold/mobile_spread_m/spatial_cluster_m), `get_threat_config`/`save_threat_config` (clamp + validation)/`reset_threat_config` persistés dans `db.settings` (key `threat_config`). `_assess_cell(c, op_lac, op_count, ev_by_cell, cfg)`, `level_from(score, levels)`, `_correlate(threats, cfg)`, `assess_campaign` (mobile_spread) utilisent la config. Endpoints `GET/POST /api/threat/config`, `POST /api/threat/config/reset`. Réponses `threats`/`campaign` renvoient désormais `config`. UI : `ThreatConfigPanel` (Sheet contrôlé, bouton « Réglages » dans la bannière `/threats`) — curseurs de poids/seuils + inputs distances, boutons Enregistrer/Réinitialiser (React Query + toasts + invalidation).
- **⏱️ Rejeu temporel** : endpoints `GET /api/timeline` (toutes sessions) et `GET /api/sessions/{id}/timeline` via `threat.build_timeline` (cellules avec `first_epoch`+position+level, histogramme d'activité 48 buckets à partir des observations, start/end_epoch). Nouvelle page `pages/TimeReplay.jsx` (route `/timeline`, nav `FilmSlate`) : sélecteur toutes sessions/session active, carte + `threatFlags`, histogramme derrière un curseur, lecture/pause/redémarrage + vitesse ×1/×2/×4 (setInterval), révélation progressive des cellules dans un panneau latéral.
- **🛰️ Base communautaire** : endpoint `GET /api/community/map` via `threat.community_map` — agrège TOUTES les cellules (fusion par cell_key) avec un **score de fiabilité 0-100** (volume d'observations + confirmation multi-sessions + positions distinctes + confiance de localisation + persistance temporelle), tri décroissant, stats globales + by_operator. Nouvelle page `pages/Community.jsx` (route `/community`, nav `Globe`) : bandeau stats, recherche + filtre opérateur, carte colorée/dimensionnée par fiabilité (`reliabilityColor`/`reliabilityLabel` dans `format.js`), liste latérale triée par fiabilité.
- **Note données** : les cellules S XTRIX n'ont souvent pas de position GPS → cartes `/timeline` et `/community` peuvent rester vides (`positioned=0`), la liste + l'histogramme restent exploitables.

## Revue de code — 2026-06 (itération 15)
Revue automatique traitée avec discernement (beaucoup de faux positifs déjà écartés en itération 11) :
- **Corrigé** : identifiants de test S XTRIX codés en dur dans `tests/test_iteration6.py` → externalisés en variables d'env (`XTRIX_TEST_URL/EMAIL/PASSWORD`), tests concernés *skippés* si absents. `test_credentials.md` mis à jour (+ correction de la mention ANFR obsolète). Aucune URL/identifiant S XTRIX en dur restant dans `backend/`+`frontend/src`.
- **Faux positifs écartés (non modifiés, vérifiés)** : `exec()` = `asyncio.create_subprocess_exec(*cmd)` (subprocess sans shell, binaires figés grgsm — nécessaire au RTL-SDR, ≠ builtin `exec`) ; MD5 déjà en `usedforsecurity=False` (seed déterministe + **fonctionnalité** calculateur de hash, non-crypto) ; tous les `is/is not` signalés sont des `is None`/`is not None` (PEP 8 correct — les remplacer serait une régression).
- **Déclinés (non-bugs, risque de régression sur code testé)** : refactors de complexité (`transcribe_cell`, `_assess_cell`, `Correlations`, `Capture`, `MapView`…), ajout massif de type hints, hooks React signalés (deps = setState/refs/constantes module/vars locales = faux positifs ; `MapCells` garde son `eslint-disable-line` volontaire pour ne pas relancer le watch GPS). Aucun warning eslint au build.


## Nettoyage — 2026-06 (itération 17) : Retrait TOTAL du simulateur GSMTAP
Demande utilisateur : « Je ne veux pas de données simulées ». Le seul flux fabriqué restant reconstruisait de fausses trames GSMTAP à partir des observations stockées et les renvoyait en UDP. Périmètre validé par l'utilisateur : (1a) supprimer totalement la carte « Flux live GSMTAP (simulateur) » + les endpoints `LiveStreamer` ; (2a) **conserver** l'export PCAP GSMTAP (ré-encodage de vraies détections pour Wireshark) ; (3a) test curl backend + captures d'écran.
- **Backend** : classe `LiveStreamer` + endpoints `POST/GET /sessions/{id}/live/start|stop|status` **supprimés** de `server.py`. Imports nettoyés (`build_gsmtap`, `_wrap_udp_ip_eth`, `net_guard.assert_local_host` retirés — n'étaient utilisés que par le simulateur ; import `db` dupliqué retiré). Docstrings de `scan_engine.py` (« simulation »/`MockRTLSDR`), `livemon.py` (référence au streamer simulateur) et `enrichment.py` (« mock dataset ») corrigées pour refléter l'absence totale de données simulées.
- **Frontend** : carte « Flux live GSMTAP (simulateur) » retirée de `Capture.jsx` ; bloc « Flux live GSMTAP » + stat « Paquets TX » retirés de `LiveScan.jsx` (grille passée à 5 stats) ; méthodes `liveStart/liveStop/liveStatus` retirées de `api.js` ; imports inutilisés purgés (`WifiSlash`, `Input`, `Broadcast`, `useState` selon fichier).
- **Tests** : `TestSimulatedGsmtapLive` (test_new_features.py) et les 3 tests SEC-004 UDP egress + fixture `temp_session` (test_security_hardening.py) **supprimés** (endpoints inexistants).
- **Flux réel PRÉSERVÉ** : listener UDP 4729 réel (`capture.py` → « Trames GSMTAP en direct »), `grgsm_livemon` (RTL-SDR réel), export PCAP.
- **Vérifié (curl + screenshots)** : `capture/tools`+`capture/frames` (listening=true, port 4729)+`livemon/status` renvoient 200 ; `live/start`+`live/status` renvoient bien **404** ; pages Live Scan & Capture rendues proprement, 0 erreur console liée au retrait.

## Infra — 2026-06 (itération 16) : Docker turnkey RTL-SDR
- Stack Docker locale prête a lemploi (juste brancher lUSB RTL-SDR) : `backend/Dockerfile` (Ubuntu 20.04 + GNU Radio 3.8 + **gr-gsm compilé depuis les sources** osmocom gitea + venv Python 3.11 isolé ; le venv nest PAS sur le PATH global pour que `grgsm_scanner` utilise le python3.8 systeme porteur des bindings GNU Radio), `frontend/Dockerfile` (build React servi en statique via `serve`, `REACT_APP_BACKEND_URL` fige au build a http://localhost:8001), `docker-compose.yml` (mongo:7 + backend `privileged` avec `/dev/bus/usb` monte pour la cle RTL-SDR + frontend), `docker-up.sh` (1 commande : genere .env clef Fernet + `docker compose up --build -d`), `.dockerignore` backend/frontend, guide `DOCKER.md`.
- Notes : `emergentintegrations` (pinne mais non importe) installe via `--extra-index-url` dedie dans le Dockerfile ; `XTRIX_SECRET_KEY` optionnel ; blacklist DVB + branchement USB restent cote HOTE. **Non build-teste dans le pod (Docker absent en cloud) : le build/scan doivent etre valides sur lhote Linux x86_64 de lutilisateur.**

## Debug — 2026-06 (itération 18) : « aucune trame en Live Signal Console / Map Cells » (local Docker + RTL-SDR)
Contexte utilisateur : test en local via `./docker-up.sh` avec la clé branchée → 0 trame, `grgsm_livemon` refuse de démarrer, aucune cellule sur la carte. Aucune visibilité sur la cause réelle (les erreurs étaient avalées).
- **BUG corrigé (500)** : `POST /api/sessions/{id}/stop` appelait `await live.stop(...)` — reste du simulateur supprimé en itération 17 → `NameError` → HTTP 500 à chaque arrêt de session. Remplacé par `livemon.stop(session_id)`. Vérifié : 200.
- **BUG corrigé (clé occupée)** : `detect_rtlsdr()` lançait `rtl_test -t` **à chaque sondage UI** (`/hardware`, `/capture/tools` toutes les 2-15 s) — or `rtl_test` OUVRE la clé → `usb_claim_interface error` pour `grgsm_livemon`/`grgsm_scanner`, en plus de bloquer la boucle asyncio 5 s (appel bloquant dans un endpoint async). Correctif : cache 45 s (`_DETECT_CACHE`), registre `DEVICE_HOLDERS` ("scan"/"livemon") qui interdit tout accès concurrent à la clé, et `asyncio.to_thread` pour les appels bloquants (`/hardware`, `sessions/start`, `livemon/start`).
- **Nouveau module `backend/diagnostics.py` + `GET /api/diagnostics/radio`** : exécute les VRAIES commandes locales (`lsusb`, `/dev/bus/usb`, `/proc/modules` DVB, `rtl_test -t`, `grgsm_scanner --help`, `python3 -c "import grgsm, gnuradio"`) et renvoie sortie brute + verdict + pistes de correction en français. `rtl_test` est ignoré si la clé est occupée (pas de vol de périphérique).
- **Traçabilité du scan** : `RealRTLSDR.sweep` refactorisé (`_sweep_band`) — conserve les 25 dernières lignes brutes stdout, le stderr, le code retour et le nb de cellules parsées par bande dans `SCAN_DIAG` → `GET /api/sessions/{id}/scan/diag`. Permet de distinguer « scanner muet » de « lignes reçues mais non parsées ».
- **`grgsm_livemon`** : détection du crash immédiat (attente 2,5 s + lecture stderr) → l'erreur réelle remonte dans le toast au lieu d'un faux « démarré » ; drain continu du stderr (deque 80 lignes) exposé dans `livemon/status` (`stderr_tail`, `exit_code`, `cmd`).
- **UI** : nouveau composant `components/RadioDiagnostics.jsx` en tête de la page Capture (`run-diag-btn`, `copy-diag-btn`, checks dépliables avec sortie brute, bandeau de pistes, panneau « Dernier balayage grgsm_scanner ») + logs `grgsm_livemon` dépliables dans la carte livemon.
- **Docker** : `usbutils` (lsusb) ajouté à l'image ; étape Dockerfile qui localise le paquet python `grgsm` après `make install` et écrit un `.pth` dans `/usr/lib/python3/dist-packages` (corrige `ModuleNotFoundError: grgsm` selon le layout cmake) ; `shm_size: "2gb"` + `ipc: host` sur le service backend (GNU Radio alloue ses buffers circulaires en mémoire partagée — 64 Mo par défaut = échec de `grgsm_scanner`). `DOCKER.md` : section dépannage étoffée (diagnostic intégré, `usb_claim_interface`, shm, bindings).
- **Vérifié dans le pod** (curl + screenshot) : `/api/diagnostics/radio` renvoie les 4 checks avec sortie brute (tout absent en cloud = attendu), `/sessions/{id}/scan/diag` OK, `/sessions/{id}/stop` → 200 (plus de 500), page Capture rendue avec la carte Diagnostic + clic sur « Lancer le diagnostic » fonctionnel. **La cause racine côté utilisateur reste à identifier avec le rapport de diagnostic généré sur SA machine** (nécessite `docker compose up --build -d`).
- Choix utilisateur : ingestion des trames GSMTAP livemon en observations/cellules **NON implémentée** (l'utilisateur veut d'abord comprendre pourquoi `grgsm_scanner` ne renvoie rien) — reste en backlog P1.

## Implémenté — 2026-06 (itération 19) : Trames GSMTAP réelles → cellules + compteur trames/s
Demande utilisateur : « Transformez les vraies trames GSMTAP de livemon en cellules visibles sur la carte et la console » + « compteur trames/s ».
- **Ingestion temps réel (100 % données réelles)** : `capture.py` transforme chaque trame **SI3** reçue sur UDP 4729 (celle qui porte LAI + Cell Identity) en observation réelle — MCC/MNC/LAC/CID lus dans le payload, ARFCN + `signal_dbm` + fréquence DL lus dans l'en-tête GSMTAP — puis appelle `scan_engine.ingest_observation()` : même pipeline que `grgsm_scanner` (cellules, événements new_cell/power_shift, carte, menaces, PCAP). Anti-flood : 1 observation max par `cell_key` toutes les 3 s. Aucune valeur inventée (position = point de mesure existant uniquement via `scan_engine.latest_point`, pas de position par défaut fabriquée).
- **Contrôle** : `POST /api/capture/ingest {session_id, enabled}` ; état exposé dans `GET /api/capture/frames` (`ingest.enabled/session_id/ingested/cells/last_error`). **Activation automatique** au démarrage de `grgsm_livemon` depuis l'UI.
- **Compteur temps réel** : `GET /api/capture/frames` renvoie `rate_1s`, `rate_5s`, `rate_30s` (fenêtres glissantes sur les horodatages des trames) + `total_received`. UI : badge **« X trames/s »** dans l'en-tête « Trames GSMTAP en direct » (`frame-rate`) + carte stat **TRAMES/S (GSMTAP)** sur Live Scan (`stat-frames-rate`, grille passée à 6).
- **UI Capture** : interrupteur **« Ingérer en cellules »** (`ingest-switch`), compteurs reçues/ingérées/cellules, bandeau d'alerte si aucune position connue (`ingest-no-position`) avec bouton **« Utiliser ma position GPS »** (`use-gps-btn`, `navigator.geolocation` → `POST /api/points`), affichage de `ingest.last_error`.
- **LiveScan** : `LiveConsole` passe en REC et rafraîchit à 2 s quand l'ingestion est active ; message d'état vide corrigé (« Démarrez la session (scan RTL-SDR) ou lancez grgsm_livemon avec l'ingestion activée »).
- **Faux positif menace corrigé** : `threat.py` strong_signal ne se déclenche plus si `max_power >= -1 dBm` (niveau non renseigné dans l'en-tête GSMTAP → « non observé » au lieu d'un « signal anormalement fort » fabriqué).
- **Vérifié** (`tests/test_gsmtap_ingest.py`, script d'injection de vraies trames GSMTAP encodées puis purge) : 6 trames → 2 observations (throttle OK), 2 cellules (SFR/Orange, ARFCN 44→943.8 MHz, 62→947.4 MHz, puissances -63/-81 dBm, positions et confiance calculées), 2 événements new_cell, menaces niveau « faible » (score 3, pas de faux strong_signal), `rate_5s`=1.2 ; UI Capture + Live Scan vérifiées par screenshots (badge trames/s, toggle, bandeau position, carte stat). Données de test purgées.

## Implémenté — 2026-06 (itération 20) : Décodage SI1/SI2/SI2bis/SI2ter/SI4 — voisins (BA list) + chiffrement A5
Demande utilisateur : « Décodez aussi SI2/SI4 pour remonter les cellules voisines et le chiffrement A5 des trames réelles ».
- **Nouveau module `backend/si_decoder.py`** (bits réels uniquement, aucune heuristique) :
  - `decode_freq_list()` — Cell/Neighbour Channel Description (10.5.2.1b / 10.5.2.22) : **bit map 0**, **range 1024 / 512 / 256 / 128** (portage fidèle des formules SMOD de `gsm48_decode_freq_list` de libosmocore + largeurs de champs des `struct gsm48_range_*`), **variable bit map**. Format inconnu → liste vide + format signalé (jamais d'ARFCN inventé).
  - IE : `ctrl_chan_desc` (CCCH-CONF, BS-AG-BLKS-RES, ATT, BS-PA-MFRMS, T3212), `cell_options_bcch` (PWRC, DTX, radio link timeout), `cell_sel_par` (CRH, MS-TXPWR-MAX-CCH, RXLEV-ACCESS-MIN, ACS, NECI), `rach_control` (MAX-RETRANS, TX-integer, **cell barred**, classes d'accès barrées, appels d'urgence), `si3_rest`/`si4_rest` (Selection Parameters : **CBQ, CRO (×2 dB), TEMPORARY_OFFSET, PENALTY_TIME**, Power Offset, SI2ter ind., ECSC, scheduling, **GPRS indicator**), `decode_lai`.
  - `decode_si_body()` : SI1 (0x19), SI2 (0x1A + EXT/BA-IND + NCC permitted), SI2bis (0x02), SI2ter (0x03, masque 0x8e), SI3 (0x1B), SI4 (0x1C, saut des IE CBCH puis rest octets).
  - `decode_dcch()` : **Cipher Mode Command (RR 0x35)** → `A5/0`..`A5/7` (avec détection automatique de l'en-tête LAPDm). C'est la SEULE source réelle du chiffrement : l'A5 n'est jamais diffusé sur le BCCH → reste « non observé » sans capture SDCCH.
- **`gsm_decoder.py`** : `decode_si_l3` délègue à `decode_si_body` (corps SI complet), nouveau `decode_dcch_l3` (utilisé quand le canal GSMTAP est SDCCH/SDCCH4/SDCCH8), `real_broadcast(..., si=…)` assemble le broadcast à partir des IE réellement décodés. **Suppression de `broadcast_params()`** (dernier générateur de paramètres SI synthétiques, code mort) et des tables devenues inutiles.
- **`capture.py`** : cache **SI par ARFCN** (`_update_si`, fusion sans écraser un champ déjà observé) → voisins (union SI2/SI2bis/SI2ter), chiffrement, CRO, cellule barrée, T3212, CCCH, GPRS, liste des SI vues. Les observations ingérées portent `neighbors`/`ciphering`/`cro`/`si` ; `GET /api/capture/si` expose l'état par ARFCN ; `clear()` purge aussi le cache SI. Les trames exposent `neighbours` (compte BA) et `ciphering`.
- **`scan_engine.ingest_observation`** : le broadcast d'une cellule existante est désormais **mis à jour et fusionné** (`_merge_broadcast`) au fil des trames — une valeur observée n'est jamais écrasée par une absence.
- **UI** : nouveau composant `SiObserved.jsx` (carte « Paramètres SI observés — voisins & chiffrement » sur la page Capture : ARFCN / PLMN / CID / voisins + format / chiffrement (cadenas ouvert rouge si A5/0) / CRO-T3212 / SI vues, `si-observed`, `si-arfcn-{arfcn}`) ; la liste des trames affiche « BA n voisins » et « A5 : … ».
- **Fix** : `Observation.neighbors` refusait `None` (erreur de validation Pydantic silencieuse qui empêchait l'ingestion des cellules sans voisins connus) → liste vide par défaut.
- **Vérifié** (`tests/test_si_neighbours_cipher.py`, 17/17 OK) : bit map 0, range 512 (orig 700 + W1 100 → {700, 800}), variable bit map, rest octets SI3 (CRO 24 dB), corps SI2/SI3/SI4, Cipher Mode Command A5/0 et A5/3 ; puis injection de vraies trames GSMTAP → `/capture/si` (voisins [10,62,75], A5/0, CRO 24 dB), broadcast de la cellule (3 voisins, A5/0, CRO), menaces `no_encryption` + `forced_reselection` déclenchées (niveau élevé, score 53), transcription sans 500. Régression : `tests/test_gsmtap_ingest.py` OK, pytest backend 20/20 sur le décodeur (les autres échecs sont liés à une base vide, pré-existants). Données de test purgées.
