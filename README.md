<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/7743b1740719e8b9a110727c55b88ce5246818fd691b863232e14d1bfdf62e5a.jpeg" alt="SDR Passive Recon" width="100%" />

# 📡 SDR Passive Recon

### Cartographie & analyse passive de cellules radio · Détecteur de Rogue BTS / IMSI-catchers

*100 % passif · 100 % légal · 0 donnée simulée — uniquement du réel*

![Version](https://img.shields.io/badge/version-1.6.5-06B6D4?style=flat-square)
![Passive](https://img.shields.io/badge/mode-100%25%20passif-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/usage-l%C3%A9gal%20uniquement-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/donn%C3%A9es-r%C3%A9elles%20uniquement-orange?style=flat-square)
![Radio](https://img.shields.io/badge/radio-RTL--SDR%20%2B%20gr--gsm-critical?style=flat-square)
![License](https://img.shields.io/badge/licence-MIT-yellow?style=flat-square)

🇫🇷 Français · [🇬🇧 English](./README.en.md) · 🚀 [Installation](./INSTALL.md) · 🐳 [Docker](./DOCKER.md)

</div>

---

## 🛰️ C'est quoi ?

**SDR Passive Recon** est une application **locale** qui écoute *passivement* les cellules radio autour de vous, les **cartographie en temps réel** et repère les **fausses antennes** (Rogue BTS / IMSI-catchers) grâce à un moteur de notation de menaces.

Tout part de votre matériel : une **clé RTL-SDR** + `gr-gsm` démodulent le canal de diffusion GSM, l'application décode les **trames GSMTAP réelles** (SI1/SI2/SI3/SI4), en déduit les cellules, leurs **voisins** et leur **chiffrement A5**, et vous alerte immédiatement en cas d'anomalie.

> 🔒 **Cadre strictement passif et légal** : aucune émission, aucune interception de contenu, aucune interférence. On observe uniquement ce que le réseau diffuse publiquement (BCCH/CCCH).
>
> 🚫 **Zéro donnée fabriquée** : pas de générateur de simulation, pas de coordonnée GPS par défaut, pas de base externe. Une valeur non observée reste « non observée ».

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

## 📡 Chaîne radio temps réel

| | Fonctionnalité | Description |
|---|---|---|
| 🩺 | **Diagnostic radio** | Exécute `lsusb`, `rtl_test`, `grgsm_scanner` et affiche la **sortie brute** : vous savez exactement pourquoi la clé ou `grgsm_livemon` ne démarre pas |
| 📶 | **Trames GSMTAP en direct** | `grgsm_livemon` pousse le GSMTAP réel sur **UDP 4729** ; l'app l'ingère, compte les **trames/s** et transforme les SI en **cellules** sur la carte |
| 🛰️ | **Voisins & paramètres SI** | Décodage **SI1 / SI2 / SI2bis / SI2ter** (listes de voisins BA : bit map 0 et range 1024/512/256/128, formules `libosmocore`) et **SI3 / SI4** (CRO, T3212, cellule barrée, CCCH, GPRS) |
| 🔐 | **Capture SDCCH → chiffrement A5** | Enregistre le signal (`rtl_sdr`) puis le décode (`grgsm_decode`) : les trames **Cipher Mode Command** révèlent l'algorithme **A5 réellement utilisé** autour de vous |
| 🚨 | **Alerte A5/0 immédiate** | Alarme **sonore + visuelle** dès qu'une absence de chiffrement (A5/0) est observée — signature classique d'IMSI-catcher |
| 🔄 | **Balayage automatique des ARFCN** | `grgsm_livemon` ne démodule qu'un canal à la fois : le balayage l'enchaîne tout seul, note ce qui a été capté par canal et **saute les canaux muets** au bout de 8 s |
| 🎚️ | **Fréquence saisie à la main** | Tapez **943.8 MHz** au lieu d'un ARFCN : l'app affiche la correspondance (`↔ ARFCN 44 · P-GSM900`), l'écart au centre du canal, et garde vos **6 dernières fréquences** |
| 🦈 | **Export Wireshark** | Flux **GSMTAP** live (filtre `gsmtap`, UDP 4729) + fichiers **PCAP** rejouables |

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

## 🧭 Analyse, carte & menaces

| | Fonctionnalité | Description |
|---|---|---|
| 🗺️ | **Carte interactive** | Cellules colorées par **niveau de menace** (ou par opérateur), drapeaux de menace, position GPS temps réel, trajet enregistré |
| 🔴 | **Carte du balayage en direct** | Bandeau live (ARFCN en cours, progression, tour), **halo animé** sur les cellules qui viennent d'être captées, badge **BAL** et filtre « découvertes du balayage » |
| 🚨 | **Détecteur Rogue BTS** | Notation de menace (Critique → Faible) avec indices détaillés : chiffrement A5/0, signal anormal, LAC incohérent, voisinage vide, réselection forcée (CRO)… |
| ⚙️ | **Réglage des seuils** | Ajustez les **poids** des indices et les **seuils** (niveaux, dBm signal fort, CRO, distances) selon votre terrain — persistant |
| 🔥 | **Carte de chaleur** | Zones de détection d'IMSI-catchers agrégées **au fil du temps** |
| 🔗 | **Corrélation avancée** | Persistance inter-sessions · IMSI-catcher **mobile** · vue campagne globale |
| ⏱️ | **Rejeu temporel** | Curseur de temps (lecture/pause · ×1/×2/×4) rejouant l'**apparition des détections** + histogramme d'activité |
| 🛰️ | **Base communautaire** | Toutes les cellules **fusionnées** (multi-sessions) avec un **score de fiabilité** · 100 % crowdsourcée, aucune base gouvernementale |
| 📶 | **Vue spectrale** | Rendu des fréquences détectées (2G/3G/4G/5G, calcul EARFCN/UARFCN/NR-ARFCN) |
| 🧬 | **Transcription GSM** | Décodage détaillé des trames (arbre façon Wireshark) |
| ⚡ | **Sync temps réel** | Import continu & persistant depuis l'app **S XTRIX S** |

---

## 🔌 Sources de données (aucune simulation)

| Source | Cloud ☁️ | Local 💻 | Prérequis |
|---|:---:|:---:|---|
| 🛜 **USB RTL-SDR** (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 📱 **S XTRIX S** (cellules réelles du téléphone) | ✅ | ✅ | Compte S XTRIX connecté |
| 📁 **Import de capture** (gr-gsm / PCAP) | ✅ | ✅ | Un fichier à importer |

> ⚠️ Sans clé RTL-SDR branchée, toutes les fonctions matérielles répondent explicitement **« Matériel RTL-SDR absent »** (HTTP 400) — jamais par des données inventées.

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

📘 Guides détaillés : **[INSTALL.md](./INSTALL.md)** (pas à pas, premier scan, dépannage) · **[DOCKER.md](./DOCKER.md)** (passthrough USB, blacklist DVB, dépannage Docker).

### 🔄 Mettre à jour

```bash
git pull && ./update.sh    # rapide : le cache Docker est conservé
./update.sh --full         # reconstruction complète (recompile gr-gsm)
```

Le **badge de version** en haut à droite de l'interface doit afficher `v1.6.5` en gris. S'il est **rouge « MAJ requise »**, votre bundle frontend est périmé → `./update.sh` puis `Ctrl+Shift+R`.

---

## 🧱 Stack technique

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query *(thème tactique sombre)*
- **Backend** — 🐍 FastAPI · Motor (MongoDB async) · ingestion UDP GSMTAP temps réel
- **Base** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`, `rtl_sdr`) · GSMTAP / PCAP

### 📁 Organisation du dépôt

```
backend/          FastAPI · capture.py (ingestion GSMTAP) · si_decoder.py (SI1-SI4)
                  sweeper.py (balayage ARFCN) · sdcch.py (chiffrement A5)
                  grgsm_apps.py (contournement du port UDP 4729) · diagnostics.py
frontend/         React · pages/ (Carte, Menaces, Capture, Rejeu, Spectre…)
                  components/ (SweepAuto, SdcchCapture, SiObserved, MapView…)
docker-compose.yml · docker-up.sh · update.sh · install.sh · run_local.sh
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

## 🛡️ Sécurité

- 🚫 **Anti-SSRF** : les URL sortantes (connecteur S XTRIX) sont validées — cibles internes/privées bloquées
- 🔐 **Secrets chiffrés au repos** (Fernet)
- 📡 **Egress UDP restreint** au loopback / LAN privé pour le flux live
- 🧩 **CORS durci**
- 🔒 **Verrou matériel** : un seul processus à la fois sur la clé RTL-SDR (scan / balayage / SDCCH), libéré automatiquement à l'arrêt d'une session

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
