<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/abf3fe27b8f8558f1cc526fdee4bc00f1ce016c5b7c84499a8ec7a34e4fd491c.jpeg" alt="S XTRIX S PASSIF" width="100%" />

# 📡 S XTRIX S PASSIF

### Plateforme SIGINT passive multi-protocoles · Rogue BTS / IMSI-catchers · Radiogoniométrie · Contre-surveillance · Surveillance 24/7

*100 % passif · 100 % légal · 0 donnée simulée — uniquement du réel*

![Version](https://img.shields.io/badge/version-2.12.0-06B6D4?style=flat-square)
![Passive](https://img.shields.io/badge/mode-100%25%20passif-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/usage-l%C3%A9gal%20uniquement-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/donn%C3%A9es-r%C3%A9elles%20uniquement-orange?style=flat-square)
![Radio](https://img.shields.io/badge/radio-RTL--SDR%20%C2%B7%20KrakenSDR%20%C2%B7%20HackRF-critical?style=flat-square)
![License](https://img.shields.io/badge/licence-MIT-yellow?style=flat-square)

🇫🇷 Français · [🇬🇧 English](./README.en.md) · 🚀 [Installation](./INSTALL.md) · 🐳 [Docker](./DOCKER.md)

</div>

---

## 🛰️ C'est quoi ?

**S XTRIX S PASSIF** est une **plateforme locale d'analyse SIGINT passive**. Elle écoute *passivement* le spectre radio autour de vous, **cartographie les cellules et émetteurs en temps réel**, repère les **fausses antennes** (Rogue BTS / IMSI-catchers), **localise les sources suspectes par radiogoniométrie**, détecte les **scanners hostiles qui vous surveillent** et peut **surveiller un site 24/7** avec alertes automatiques.

Partie du cœur GSM (RTL-SDR + `gr-gsm`), l'outil couvre aujourd'hui un large éventail de protocoles : **GSM/2G**, signalisation **LTE/5G** (bandes), **TETRA**, **radio numérique trunked** (P25 / DMR / NXDN / Motorola / EDACS…) et **Sub-GHz** (433 / 868 / 915 MHz).

> 🔒 **Cadre strictement passif et légal** : aucune émission, aucune interception de contenu, aucune interférence. On observe uniquement ce qui est diffusé publiquement (BCCH/CCCH, balises, en-têtes de signalisation).
>
> 🚫 **Zéro donnée fabriquée** : pas de générateur de simulation, pas de coordonnée GPS par défaut, pas de base externe. Une valeur non observée reste « non observée ». Sans matériel, les fonctions concernées répondent **HTTP 400** de manière explicite.

---

## 🖼️ Aperçu

<div align="center">

**🗺️ Carte & détecteur de Rogue BTS**

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/02922fe1a4208eac841b884fea3c51aa0a63867fab4dca5f4ec9346c0c8cd914.jpeg" alt="Carte & détecteur" width="80%" />

**🔥 Carte de chaleur des détections d'IMSI-catchers**

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/e147097095b2c5aa115439f01595ba06b97dce2a7d6b836680239e03919473f8.jpeg" alt="Carte de chaleur" width="80%" />

<sub>💡 Aperçus de l'interface. Déposez vos propres captures dans <code>docs/screenshots/</code> pour les afficher ici.</sub>

</div>

---

## 🧩 Modules

L'interface est organisée en **5 groupes** (barre latérale repliable). Chaque module fonctionne à 100 % sur données réelles ; les fonctions matérielles sont indisponibles en cloud (réponse 400 explicite) et actives en local avec le matériel.

### 📥 Capture & Temps Réel

| Module | Rôle |
|---|---|
| 🌊 **Live Scan** | Console signal temps réel, timeline d'événements, cartes de stats, compteur **trames/s** GSMTAP, import gr-gsm/CSV |
| 💓 **Station 24/7** | Mode autonome persistant avec **watchdog** (relance le balayage seul) + **alertes webhook** (A5/0, paging flood, nouvelle IMSI, capteur RF) et journal des livraisons |
| 🗂️ **Multi-Récepteur** | Plusieurs ARFCN en parallèle : mode **multi-clés** (un `grgsm_livemon` par dongle) ou **large bande** (flowgraph GNU Radio auto-généré) |
| 🦈 **Capture Wireshark** | Diagnostic radio, flux **GSMTAP** live (UDP 4729), décodage SI1-SI4, capture **SDCCH → A5**, balayage automatique, fréquence manuelle, export **PCAP** |

### 🚨 Analyse & Menaces

| Module | Rôle |
|---|---|
| 🚨 **Menaces temps réel** | **Tableau de bord SOC unifié** : agrège Rogue BTS + **clones BTS (Guardian)** + scanners hostiles TSCM + cibles TMSI re-paginées + détections SIGINT sur **une seule carte** + un **flux d'alertes 24/7** (sévérité, source, position, horodatage) |
| 🛡️ **BTS Guardian** | **Anti-clone / anti-spoof passif** : marquez vos cellules **de confiance** → empreinte figée (ARFCN, hash SI, voisins, A5 attendu, puissance) ; **alerte au clonage / usurpation** (CGI déplacé sur un autre ARFCN, downgrade A5/0, voisins vidés, sur-puissance) |
| ⚠️ **Détecteur Rogue BTS** | Notation de menace (Critique → Faible) : A5/0, signal anormal, LAC incohérent, voisinage vide, réselection forcée (CRO)… + **réglage des seuils** persistant |
| 🕵️ **IMSI Catcher** | Extraction **IMSI / TMSI / LAC / CI** des Paging Request réelles (portage natif de **95M730c**, sans pyshark) — signalisation descendante uniquement |
| 🪪 **TMSI / Identités** | **Décodeur EAP-SIM/AKA** (pseudonyme → IMSI, AES-128) + **mappeur MSISDN→TMSI** par intersection d'ensembles + **verrouillage de cible** (alerte à la re-pagination, **auto-goniométrie** optionnelle) |
| 🛡️ **Contre-surveillance (TSCM)** | Détecte les **scanners hostiles** qui vous observent : sonde active / écoute ciblée / balayage séquentiel, empreinte d'appareil + score de menace 0-10 |
| 🔔 **Détecteur de paging** | Compte les vraies **Paging Request** par ARFCN (fenêtre glissante) → alerte au-delà du seuil (signature IMSI-catcher / StingRay) |
| 🔗 **Corrélations** | Persistance inter-sessions · IMSI-catcher **mobile** · vue campagne globale |
| 🔓 **Historique chiffrement** | **Frise A5 par cellule** avec détection de **bascule → A5/0** (signature IMSI-catcher) + alarme renforcée |

### 🗺️ Carte & Rejeu

| Module | Rôle |
|---|---|
| 🗺️ **Map & Cells** | Cellules colorées par **niveau de menace** (ou opérateur), drapeaux, position GPS temps réel, **carte du balayage en direct** (halo animé, badge BAL) |
| 🧭 **Radiogoniométrie** | **KrakenSDR** (5 canaux cohérents) : azimut → **triangulation** (moindres carrés pondérés, **ellipse d'incertitude** de covariance) + **trilatération RSSI**, piste GPS du récepteur |
| 🎯 **SIGINT / RF Map** | Détections multi-protocoles (GSM / WiFi / BLE / PMR-446) colorées + flag Karma/Pineapple/Rogue + **triangulation RSSI** log-distance |
| 📶 **Spectre / Fréquences** | Rendu des fréquences détectées (2G/3G/4G/5G, calcul EARFCN/UARFCN/NR-ARFCN) + waterfall |
| ⏱️ **Rejeu temporel** | Curseur de temps (lecture/pause · ×1/×2/×4) rejouant l'apparition des détections + histogramme d'activité |
| 🌍 **Base communautaire** | Toutes les cellules **fusionnées** (multi-sessions) avec **score de fiabilité** · 100 % crowdsourcée, aucune base gouvernementale |

### 🔬 Décodage & RF

| Module | Rôle |
|---|---|
| 〰️ **Détecteur RF** | Balayage **toute fréquence** (`rtl_power` / SDR large bande) + base **RF-Protocol-Database** (692 protocoles Sub-GHz) + décodage réel **rtl_433** (433/868/915 MHz) |
| 🔢 **Décodage GSM** | Transcription détaillée des trames (arbre façon Wireshark), décodeur hex, mesures radio observées |
| 📻 **Décodeur TETRA** | Chaîne **tetra-kit** (π/4-DQPSK) : trames, SSI/GSSI, SDS, chiffrement, **voix décodées** (lecteurs audio intégrés) |
| 📡 **GopherTrunk** | Pont vers le scanner **trunked** (P25/DMR/TETRA/NXDN/Motorola/EDACS/LTR/MPT1327…) : **carte live** des appels par talkgroup (traînée animée) + **rejeu temporel** |
| 🎙️ **Décodeur de fichiers** | Enregistrement **IQ (.cfile)** (`rtl_sdr`) avec **contrôle qualité** (RMS/écrêtage/DC) + décodage `grgsm_decode` + mini-lecteur des voix décodées |

### ✈️ Aéro · Maritime · GNSS

| Module | Rôle |
|---|---|
| ✈️ **ADS-B Aviation** | Aéronefs en direct sur la carte (position, altitude, indicatif, squawk, vitesse, cap) via `dump1090` — Mode-S / ADS-B **1090 MHz**, 100 % passif |
| 🚢 **AIS Maritime** | Navires en direct (MMSI, nom, cap, vitesse, type) via `rtl_ais` + décodage **AIVDM** (`pyais`) — **162 MHz** |
| 📊 **Survey spectre large bande** | Balayage permanent (`rtl_power` / `hackrf_sweep` / `soapy_power`) → **carte d'occupation** du spectre (max-hold + %), détection d'émetteurs et **alerte sur nouvel émetteur** |
| 🛰️ **Brouillage / spoofing GNSS** | Moniteur passif de la bande **GPS L1 (1575.42 MHz)** : apprend un repère puis **alerte brouillage** (pic de puissance) / **anomalie** (spoofing possible) |

### 🧰 Outils

| Module | Rôle |
|---|---|
| 🔏 **Crypto & Intégrité** | Empreintes SHA-256/512 des artefacts (chaîne de custody), manifest de session, calculateur / vérificateur de hash |
| ⏪ **Session Replay** | Export **PCAP GSMTAP**, artefacts, tables d'événements/cellules, comparaison inter-sessions |
| 🧠 **Assistant IA** | Analyste SIGINT **100 % local (Ollama, `mistral`)** : chat contextuel sur votre télémétrie réelle + **décisions de protection** (station, flag cellule, goniométrie), défense automatique opt-in |

> 🧾 **Rapport de terrain signé** — depuis la barre du haut (bouton **Rapport**), exportez un **PDF** ou **CSV** professionnel avec **empreinte SHA-256 + signature HMAC** (chaîne de custody vérifiable et déterministe).

---

## 📡 Chaîne radio GSM temps réel (détail)

| | Fonctionnalité | Description |
|---|---|---|
| 🩺 | **Diagnostic radio** | Exécute `lsusb`, `rtl_test`, `grgsm_scanner` et affiche la **sortie brute** : vous savez exactement pourquoi la clé ou `grgsm_livemon` ne démarre pas |
| 📶 | **Trames GSMTAP en direct** | `grgsm_livemon` pousse le GSMTAP réel sur **UDP 4729** ; l'app l'ingère, compte les **trames/s** et transforme les SI en **cellules** sur la carte |
| 🛰️ | **Voisins & paramètres SI** | Décodage **SI1 / SI2 / SI2bis / SI2ter** (listes de voisins BA : bit map 0 et range 1024/512/256/128, formules `libosmocore`) et **SI3 / SI4** (CRO, T3212, cellule barrée, CCCH, GPRS) |
| 🔐 | **Capture SDCCH → chiffrement A5** | Enregistre le signal (`rtl_sdr`) puis le décode (`grgsm_decode`) : les trames **Cipher Mode Command** révèlent l'algorithme **A5 réellement utilisé** autour de vous |
| 🚨 | **Alerte A5/0 immédiate** | Alarme **sonore + visuelle** dès qu'une absence de chiffrement (A5/0) est observée — signature classique d'IMSI-catcher |
| 🔄 | **Balayage automatique des ARFCN** | `grgsm_livemon` ne démodule qu'un canal à la fois : le balayage l'enchaîne tout seul, note ce qui a été capté par canal et **saute les canaux muets** au bout de 8 s |
| 🎚️ | **Fréquence saisie à la main** | Tapez **943.8 MHz** au lieu d'un ARFCN : l'app affiche la correspondance (`↔ ARFCN 44 · P-GSM900`), l'écart au centre du canal, et garde vos **6 dernières fréquences** |

### 🔄 Sources du balayage

| Source | Ce qu'elle balaie |
|---|---|
| **Auto** *(recommandé)* | Les canaux **déjà observés** + les **voisins décodés dans les SI2** → la file s'étend de proche en proche à chaque découverte |
| **Bande complète** | GSM900 (124 canaux) · E-GSM900 (194) · DCS1800 (374) · GSM850 (124) |
| **Liste manuelle** | Vos ARFCN : `44, 62, 75` |
| **Liste de fréquences** | Vos fréquences en MHz : `925.2, 943.8, 1842.6` → ramenées à leur canal (grille 200 kHz) |
| **Plage de fréquences** | Début / fin / pas : `935 → 940 MHz` par 200 kHz = 26 canaux enchaînés |

Options : durée par canal (10-120 s), **boucle continue** ou passage unique, saut des canaux muets, et **capture SDCCH automatique** sur le canal le plus fort à chaque tour.

---

## 🔌 Sources de données (aucune simulation)

| Source | Cloud ☁️ | Local 💻 | Prérequis |
|---|:---:|:---:|---|
| 🛜 **USB RTL-SDR** (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`, `rtl_sdr`, `rtl_power`, `rtl_433`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 🧭 **KrakenSDR** (radiogoniométrie 5 canaux) | ❌ | ✅ | KrakenSDR + `krakensdr_doa` |
| 📡 **SDR large bande** (HackRF / USRP / bladeRF / Airspy / LimeSDR) | ❌ | ✅ | `hackrf` / `SoapySDR` / `uhd` (`./install-wideband.sh`) |
| 📻 **TETRA** (tetra-kit) | ❌ | ✅ | tetra-kit compilé (`./install-tetra.sh`) |
| 📡 **GopherTrunk** (radio trunked) | ❌ | ✅ | binaire GopherTrunk (`./install-gophertrunk.sh`) |
| 📱 **S XTRIX S** (cellules réelles du téléphone) | ✅ | ✅ | Compte S XTRIX connecté |
| 📁 **Import de capture** (gr-gsm / PCAP / .cfile) | ✅ | ✅ | Un fichier à importer |

> ⚠️ Sans matériel branché, toutes les fonctions concernées répondent explicitement **« Matériel absent »** (HTTP 400) — jamais par des données inventées. Le décodeur EAP-SIM/AKA, le mappeur TMSI, l'analyseur de contre-surveillance, la base RF, les cartes et la triangulation fonctionnent **partout** (données réelles ingérées).

---

## 🖥️ Matériel supporté

| Matériel | Usage |
|---|---|
| **RTL-SDR** (RTL2832U) | Cœur GSM/2G, capture SDCCH, Sub-GHz (`rtl_power`/`rtl_433`) |
| **KrakenSDR** | Radiogoniométrie (5 canaux cohérents) → azimut, triangulation, ellipse d'incertitude |
| **HackRF One** | Balayage large bande 1-6000 MHz (`hackrf_sweep`), signalisation LTE/5G |
| **USRP / bladeRF / Airspy / LimeSDR** | Balayages large bande via `SoapySDR` (`soapy_power driver=…`) |

Préréglages **LTE/5G** inclus : `lte_b20_dl`, `lte_b8_dl`, `lte_b3_dl`, `lte_b1_dl`, `lte_b7_dl`, `lte_b38`, `nr_n78` (3.5 GHz), plus WiFi 2.4/5 GHz, ADS-B 1090 MHz, GNSS L1.

---

## 🚀 Démarrage rapide

### 🐳 Docker (recommandé — tout est compilé pour vous)

```bash
git clone <votre-dépôt>.git sdr-passive-recon
cd sdr-passive-recon
chmod +x docker-up.sh update.sh
./docker-up.sh            # MongoDB + backend radio (gr-gsm compilé) + frontend
```

⏳ Le **premier build prend 10-20 min** (GNU Radio + `gr-gsm` compilés depuis les sources). Ensuite : **http://localhost:3000**, branchez la clé 🔌, le badge **RTL-SDR** passe au vert 🟢.

### 💻 Ou installation native (Ubuntu/Debian)

```bash
chmod +x install.sh run_local.sh
./install.sh && ./run_local.sh
```

### ➕ Modules optionnels (opt-in, matériel local)

```bash
./install-wideband.sh     # HackRF + SoapySDR + UHD (balayages LTE/5G, Sub-GHz large bande)
./install-tetra.sh        # tetra-kit (décodeur TETRA + voix)
./install-gophertrunk.sh  # binaire GopherTrunk (radio numérique trunked)
```

L'**Assistant IA** nécessite [Ollama](https://ollama.com) local (`ollama run mistral`) sur `http://localhost:11434`.

📘 Guides détaillés : **[INSTALL.md](./INSTALL.md)** (pas à pas, premier scan, dépannage) · **[DOCKER.md](./DOCKER.md)** (passthrough USB, blacklist DVB, dépannage Docker).

### 🔄 Mettre à jour

```bash
git pull && ./update.sh    # rapide : le cache Docker est conservé
./update.sh --full         # reconstruction complète (recompile gr-gsm)
```

Le **badge de version** en haut à droite de l'interface doit afficher `v2.9.0` en gris. S'il est **rouge « MAJ requise »**, votre bundle frontend est périmé → `./update.sh` puis `Ctrl+Shift+R`.

---

## 🧱 Stack technique

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query · Framer Motion *(thème tactique sombre)*
- **Backend** — 🐍 FastAPI · Motor (MongoDB async) · ingestion UDP GSMTAP temps réel · reportlab (rapports) · cryptography (EAP/HMAC)
- **Base** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm · KrakenSDR (`krakensdr_doa`) · HackRF/SoapySDR/UHD · tetra-kit · GopherTrunk · GSMTAP / PCAP
- **IA** — 🧠 Ollama local (`mistral`), aucune donnée ne sort de la machine

### 📁 Organisation du dépôt

```
backend/   FastAPI
  capture.py        ingestion GSMTAP temps réel     si_decoder.py   SI1-SI4 + paging
  sweeper.py        balayage ARFCN                   sdcch.py        capture SDCCH → A5
  cipher_history.py frise/bascule A5                 grgsm_apps.py   contournement port UDP 4729
  kraken.py         radiogoniométrie KrakenSDR       sigint_scan.py  SIGINT / RF Map
  tmsi_mapper.py    mappeur MSISDN→TMSI + cible       eap_tmsi.py     décodeur EAP-SIM/AKA
  imsi_catcher.py   IMSI/TMSI (portage 95M730c)      paging.py       détecteur de paging flood
  rf_surveillance.py contre-surveillance TSCM         rf_detector.py  détecteur RF + base 692 protocoles
  sdr_backends.py   SDR large bande (LTE/5G)         tetra.py        décodeur TETRA (tetra-kit)
  gophertrunk.py    pont radio trunked               multirx.py      multi-récepteur
  station.py        surveillance 24/7 + webhook      ai_assistant.py assistant IA (Ollama)
  report.py         rapport signé PDF/CSV            iq_capture.py   enregistrement IQ .cfile
  diagnostics.py    diagnostic radio                 xtrix.py        connecteur S XTRIX S
frontend/  React · pages/ (31 modules) · components/ (MapView, SweepAuto, SdcchCapture…)
docker-compose.yml · docker-up.sh · update.sh · install.sh · run_local.sh
install-wideband.sh · install-tetra.sh · install-gophertrunk.sh
tests/ · backend/tests/       tests d'intégration & unitaires
```

### 🌐 Ports

| Service | Port |
|---|---|
| Frontend | `3000` |
| API backend | `8001` (routes préfixées `/api`) |
| MongoDB | `27017` |
| GSMTAP (UDP) | `4729` |

---

## 🧪 Tests

```bash
# unitaires / API (sans matériel)
export REACT_APP_BACKEND_URL=http://localhost:8001
cd backend && python3 -m pytest tests/ -q

# intégration (injecte de vraies trames GSMTAP sur UDP 4729)
cd .. && API=http://localhost:8001 python3 tests/test_sweep.py
API=http://localhost:8001 python3 tests/test_gsmtap_ingest.py
```

---

## 🙏 Portages & inspirations open-source

Cette plateforme intègre des portages fidèles ou des ponts vers plusieurs projets de la communauté SDR/SIGINT :

- **[gr-gsm](https://github.com/ptrkrysik/gr-gsm)** / **libosmocore** — démodulation GSM & formules SI
- **[95M730c](https://github.com/TheEyeOfCyber/95M730c)** — extraction IMSI/TMSI (portage natif sans pyshark)
- **[RF-Protocol-Database](https://github.com/Ringmast4r/RF-Protocol-Database)** — base de 692 protocoles Sub-GHz
- **[tetra-kit](https://gitlab.com/larryth/tetra-kit)** — décodeur TETRA
- **[GopherTrunk](https://github.com/MattCheramie/GopherTrunk)** — scanner radio numérique trunked
- **tmsi_decoder** (acom-networks) · **tmsi-sniffer** (axilirator) — décodeur/mappeur TMSI
- **rf_surveillance** (sec0ps) — contre-surveillance TSCM
- **[KrakenSDR](https://github.com/krakenrf)** — radiogoniométrie multi-canaux

---

## 🛡️ Sécurité

- 🚫 **Anti-SSRF** : les URL sortantes (connecteur S XTRIX, webhooks) sont validées — cibles internes/métadonnées bloquées
- 🔐 **Secrets chiffrés au repos** (Fernet)
- 🧾 **Rapports signés** (SHA-256 + HMAC) — chaîne de custody déterministe et vérifiable
- 🧩 **CORS durci**
- 🔒 **Verrou matériel** : un seul processus à la fois sur la clé (scan / balayage / SDCCH / TETRA / IQ / multi-RX / RF), libéré automatiquement à l'arrêt d'une session

> ⚠️ Outil **mono-utilisateur local** sans authentification par conception. Ajoutez une protection d'accès avant toute exposition publique.

---

## ⚖️ Avertissement légal

Cet outil est destiné **exclusivement** à l'analyse passive autorisée, à des fins de recherche, de sécurité défensive et de sensibilisation. Le respect de la réglementation locale relève de la responsabilité de l'utilisateur. **Aucune émission, aucune interception de communications.**

## 📄 Licence

Distribué sous licence **MIT** — voir [`LICENSE`](./LICENSE).

<div align="center">

---

*Fait avec ❤️ et beaucoup d'ondes 📻*

</div>
