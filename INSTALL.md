# 🛠️ Installation — SDR Passive Recon

Guide d'installation **locale** (Ubuntu/Debian) pour utiliser l'application avec un **vrai RTL-SDR** branché en USB.

> ℹ️ **Cloud vs Local**
> - 🌐 **Version déployée** (`https://rf-cell-mapper.emergent.host`) et **preview** : fonctionnent, mais **sans accès à un RTL-SDR USB** (serveur distant). Les données réelles y arrivent via le connecteur **📱 S XTRIX S** ou l'**import de captures**.
> - 💻 **Installation locale** (ce guide) : indispensable pour scanner avec votre **clé RTL-SDR** physique via `gr-gsm`.

---

## ✅ Prérequis

- 🐧 Ubuntu / Debian (ou dérivé) avec `sudo`
- 📡 Une clé **RTL-SDR** (RTL2832U) + antenne
- 🐍 Python 3.9+ · ⚛️ Node.js 18+ · 🍃 MongoDB (ou Docker)

---

## 🚀 Installation en 3 commandes

```bash
git clone <votre-dépôt>.git sdr-passive-recon
cd sdr-passive-recon
chmod +x install.sh run_local.sh && ./install.sh
```

Le script `install.sh` :
1. 📦 installe les paquets système (`rtl-sdr`, `gr-gsm`, `wireshark`, Python, Node/Yarn) ;
2. 🚫 blackliste le pilote TV **DVB** qui bloque la clé RTL-SDR ;
3. 🐍 crée un venv Python + installe les dépendances backend ;
4. 🔐 génère `backend/.env` (avec une **clé de chiffrement** S XTRIX fraîche) ;
5. ⚛️ installe les dépendances frontend + crée `frontend/.env`.

> ⚠️ Si le script blackliste le pilote DVB pour la première fois, **redémarrez** :
> ```bash
> sudo reboot
> ```

---

## ▶️ Lancer l'application

```bash
# 1) Branchez la clé RTL-SDR puis vérifiez qu'elle est détectée
rtl_test -t          # → "Found 1 device(s)"

# 2) Démarrez tout (MongoDB + backend + frontend)
./run_local.sh
```

Ouvrez **http://localhost:3000** → le badge **RTL-SDR** passe au **vert** 🟢 → créez une session → **Démarrer** → scan réel ! 🎯

---

## ⚙️ Configuration (fichiers `.env`)

**`backend/.env`**
```ini
MONGO_URL="mongodb://localhost:27017"
DB_NAME="sdr_recon"
CORS_ORIGINS="*"
XTRIX_SECRET_KEY="<généré automatiquement>"
```

**`frontend/.env`**
```ini
REACT_APP_BACKEND_URL=http://localhost:8001
```

---

## 🩺 Dépannage

| Symptôme | Solution |
|---|---|
| ❌ `rtl_test` : *No supported devices found* | Débranchez/rebranchez la clé ; vérifiez le blacklist DVB puis `sudo reboot`. |
| 🔌 Badge RTL-SDR reste gris | La clé n'est pas vue par le système, ou `grgsm_scanner` est absent (`sudo apt install gr-gsm`). |
| 🧩 `gr-gsm` introuvable via apt | Selon la version d'Ubuntu, compilez `gr-gsm` depuis les sources (voir le dépôt gr-gsm). |
| 🍃 Erreur de connexion MongoDB | Lancez MongoDB (`sudo systemctl start mongod`) ou utilisez Docker (géré par `run_local.sh`). |
| 🦈 Wireshark : rien sur `gsmtap` | Filtre `gsmtap`, UDP port **4729** ; lancez la diffusion depuis la page **Capture**. |

---

## 🔒 Rappel légal

Usage **strictement passif et légal** uniquement. Aucune émission, aucune interception de contenu. Le respect de la réglementation locale relève de votre responsabilité.
