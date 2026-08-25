<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/7743b1740719e8b9a110727c55b88ce5246818fd691b863232e14d1bfdf62e5a.jpeg" alt="SDR Passive Recon" width="100%" />

# 📡 SDR Passive Recon

### Cartographie & analyse passive de cellules radio · Détecteur de Rogue BTS / IMSI-catchers

*100 % passif · 100 % légal · 0 donnée simulée — uniquement du réel*

![Passive](https://img.shields.io/badge/mode-100%25%20passif-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/usage-l%C3%A9gal%20uniquement-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/donn%C3%A9es-r%C3%A9elles%20uniquement-orange?style=flat-square)
![Security](https://img.shields.io/badge/s%C3%A9curit%C3%A9-durcie-brightgreen?style=flat-square)
![License](https://img.shields.io/badge/licence-MIT-yellow?style=flat-square)

🇫🇷 Français · [🇬🇧 English](./README.en.md)

</div>

---

## 🛰️ C'est quoi ?

**SDR Passive Recon** est une application locale qui écoute *passivement* les cellules radio autour de vous (GSM/3G/4G/5G), les **cartographie en temps réel**, et repère les **fausses antennes** (Rogue BTS / IMSI-catchers) grâce à un moteur de notation de menaces — 100 % à partir des BTS que **vous** détectez lors de vos scans (RTL-SDR / S XTRIX), sans base externe. 🇫🇷

> 🔒 **Cadre strictement passif et légal** : aucune émission, aucune interception de contenu, aucune interférence. On observe uniquement ce qui est diffusé publiquement par le réseau.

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

## ✨ Fonctionnalités

| | Fonctionnalité | Description |
|---|---|---|
| 🗺️ | **Carte interactive** | Cellules colorées par opérateur, drapeaux de menace, position GPS temps réel |
| 🚨 | **Détecteur Rogue BTS** | Notation de menace (Critique → Faible) avec indices détaillés (chiffrement A5/0, signal, LAC, voisinage, réselection forcée…) |
| ⚙️ | **Réglage des seuils** | Panneau pour ajuster les **poids** des indices et les **seuils** (niveaux, dBm signal fort, CRO, distances) selon votre terrain — persistant |
| 🔥 | **Carte de chaleur** | Zones de détection d'IMSI-catchers agrégées **au fil du temps** |
| 🔗 | **Corrélation avancée** | Persistance inter-sessions · IMSI-catcher **mobile** · vue campagne globale |
| ⏱️ | **Rejeu temporel** | Curseur de temps (lecture/pause · ×1/×2/×4) rejouant l'**apparition des détections** + histogramme d'activité |
| 🛰️ | **Base communautaire** | Toutes les cellules **fusionnées** (multi-sessions) avec un **score de fiabilité** · base 100 % crowdsourcée, aucune base gouvernementale |
| 📶 | **Vue spectrale** | Rendu des fréquences détectées (2G/3G/4G/5G, calcul EARFCN/UARFCN/NR-ARFCN) |
| 🦈 | **Export Wireshark** | Flux **GSMTAP** live + fichiers **PCAP** rejouables |
| 🧬 | **Transcription GSM** | Décodage détaillé des trames (arbre façon Wireshark) |
| 🔔 | **Alertes menaces** | Alarme **sonore + visuelle** dès qu'un Rogue BTS critique est détecté |
| ⚡ | **Sync temps réel** | Import continu & persistant depuis l'app **S XTRIX S** |

---

## 🔌 Sources de données (aucune simulation)

| Source | Cloud ☁️ | Local 💻 | Prérequis |
|---|:---:|:---:|---|
| 📱 **S XTRIX S** (cellules réelles du téléphone) | ✅ | ✅ | Compte S XTRIX connecté |
| 🛜 **USB RTL-SDR** (`grgsm_scanner`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 📁 **Import de capture** (gr-gsm / PCAP) | ✅ | ✅ | Un fichier à importer |

> 💡 Zéro donnée fausse : le générateur de simulation a été entièrement retiré. Ce que vous voyez est réel.

---

## 🧱 Stack technique

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query *(thème tactique sombre)*
- **Backend** — 🐍 FastAPI · Motor (MongoDB async)
- **Base** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm (`grgsm_scanner`, `grgsm_livemon`) · GSMTAP/PCAP

---

## 🛡️ Sécurité

- 🚫 **Anti-SSRF** : les URL sortantes (connecteur S XTRIX) sont validées — cibles internes/privées bloquées
- 🔐 **Secrets chiffrés au repos** (Fernet)
- 📡 **Egress UDP restreint** au loopback / LAN privé pour le flux live
- 🧩 **CORS durci**

> ⚠️ Outil **mono-utilisateur local** sans authentification par conception. Ajoutez une protection d'accès avant toute exposition publique.

---

## 🚀 Démarrage rapide (local, avec RTL-SDR)

> ⚡ **Le plus simple :** `chmod +x install.sh && ./install.sh` puis `./run_local.sh` — voir le guide complet **[INSTALL.md](./INSTALL.md)**.

<details><summary>Ou étape par étape 👇</summary>

```bash
# 1) Pilotes & outils radio
sudo apt update && sudo apt install rtl-sdr gr-gsm wireshark

# 2) Débloquer la clé (piège classique : pilote TV DVB)
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtl.conf
sudo reboot

# 3) Vérifier que la clé est vue
rtl_test -t          # -> "Found 1 device(s)"

# 4) Installer & lancer (génère les .env, démarre Mongo + backend 8001 + frontend 3000)
./install.sh && ./run_local.sh
```

Le badge **RTL-SDR** passe au vert 🟢 → créez une session → **Démarrer** → scan réel ! 🎯

</details>

### 🐳 Ou tout-en-Docker (juste à brancher l'USB)

```bash
chmod +x docker-up.sh && ./docker-up.sh   # MongoDB + backend radio + frontend
```

Puis ouvrez **http://localhost:3000** et branchez la clé 🔌. Guide complet : **[DOCKER.md](./DOCKER.md)** (blacklist DVB côté hôte, passthrough USB, dépannage).

---

## ⚖️ Avertissement légal

Cet outil est destiné **exclusivement** à l'analyse passive autorisée, à des fins de recherche, de sécurité défensive et de sensibilisation. Le respect de la réglementation locale relève de la responsabilité de l'utilisateur. **Aucune émission, aucune interception de communications.**

## 📄 Licence

Distribué sous licence **MIT** — voir [`LICENSE`](./LICENSE).

<div align="center">

---

*Fait avec ❤️ et beaucoup d'ondes 📻*

</div>
