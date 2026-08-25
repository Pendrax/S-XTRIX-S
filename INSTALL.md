# 🛠️ Installation — SDR Passive Recon

Guide d'installation **locale** (Ubuntu/Debian) pour utiliser l'application avec un **vrai RTL-SDR** branché en USB.

> ℹ️ **Cloud vs Local**
> - 🌐 **Version déployée / preview** : fonctionne, mais **sans accès à un RTL-SDR USB** (serveur distant). Les données réelles y arrivent via le connecteur **📱 S XTRIX S** ou l'**import de captures**. Toute action matérielle y répond « Matériel RTL-SDR absent ».
> - 💻 **Installation locale** (ce guide) : indispensable pour scanner avec votre **clé RTL-SDR** physique via `gr-gsm`.

**Deux voies possibles :**

| | Voie | Pour qui | Temps |
|---|---|---|---|
| 🐳 | **[Docker](#-voie-a--docker-recommandé)** *(recommandée)* | Tout le monde — `gr-gsm` est compilé dans l'image, rien à installer sur votre système | 10-20 min (1er build) |
| 💻 | **[Native](#-voie-b--installation-native)** | Vous voulez `gr-gsm` directement sur la machine (dév, Wireshark local) | 5-15 min |

---

## 🔓 Étape 0 (obligatoire) — débloquer la clé RTL-SDR

Le noyau charge par défaut le pilote **TV DVB**, qui « confisque » la clé. À faire **une seule fois, sur l'hôte** (même avec Docker) :

```bash
sudo tee /etc/modprobe.d/blacklist-rtl.conf >/dev/null <<'EOF'
blacklist dvb_usb_rtl28xxu
blacklist rtl2832
blacklist rtl2830
blacklist dvb_usb_v2
EOF
sudo reboot
```

Après redémarrage, branchez la clé et vérifiez :

```bash
lsusb | grep -i rtl        # → Realtek RTL2838 / RTL2832U
rtl_test -t                # → "Found 1 device(s)"  (Ctrl+C pour sortir)
```

---

## 🐳 Voie A — Docker (recommandé)

### 1) Prérequis

```bash
# Docker + plugin Compose (Ubuntu / Debian)
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker "$USER"      # puis déconnexion/reconnexion (ou: newgrp docker)
```

> ⚠️ **Conflit apt classique** : `docker-compose-v2` de Debian/Ubuntu **et** `docker-ce` du dépôt Docker officiel ne cohabitent pas.
> - Si vous utilisez **`docker.io`** (dépôt Ubuntu) → installez **`docker-compose-v2`**.
> - Si vous utilisez **`docker-ce`** (dépôt Docker) → installez **`docker-compose-plugin`** et **pas** `docker-compose-v2`.
> - Ancien `docker-compose` v1 en Python : ça marche aussi, `docker-up.sh` et `update.sh` détectent automatiquement `docker compose` **ou** `docker-compose`.

### 2) Récupérer le code et lancer

```bash
git clone <votre-dépôt>.git sdr-passive-recon
cd sdr-passive-recon
chmod +x docker-up.sh update.sh
./docker-up.sh
```

`docker-up.sh` : génère le `.env` racine (avec une **clé de chiffrement** S XTRIX fraîche, conservée entre les mises à jour), détecte votre variante de Compose, puis construit et démarre les 3 conteneurs (MongoDB · backend radio · frontend).

⏳ **Le premier build prend 10 à 20 min** : GNU Radio et `gr-gsm` sont **compilés depuis les sources** dans l'image. C'est normal, ne l'interrompez pas. Pour suivre :

```bash
docker compose logs -f backend
```

### 3) Ouvrir l'application

- 🖥️ Interface : **http://localhost:3000**
- 🔌 API : http://localhost:8001/api/version → doit renvoyer la version courante
- 📡 Branchez la clé → le badge **RTL-SDR** en haut passe au **vert** 🟢

> 📘 Détails (passthrough USB, réseau, dépannage Docker) : **[DOCKER.md](./DOCKER.md)**

---

## 💻 Voie B — installation native

### Prérequis

- 🐧 Ubuntu / Debian (ou dérivé) avec `sudo`
- 📡 Une clé **RTL-SDR** (RTL2832U) + antenne
- 🐍 Python 3.9+ · ⚛️ Node.js 18+ · 🍃 MongoDB (ou Docker pour Mongo seul)

### Installation en 3 commandes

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

> ⚠️ Si le blacklist DVB vient d'être posé, **redémarrez** (`sudo reboot`) avant de scanner.

### Lancer l'application

```bash
rtl_test -t          # → "Found 1 device(s)"
./run_local.sh       # MongoDB + backend (8001) + frontend (3000)
```

> 🧩 **`gr-gsm` absent des dépôts de votre version d'Ubuntu ?** C'est fréquent depuis Ubuntu 22.04. Deux options : compilez `gr-gsm` depuis les sources, ou utilisez la **voie Docker** (qui le fait pour vous).

---

## 🎯 Premier scan réel (pas à pas)

1. **Page Capture Wireshark** → carte **« Diagnostic radio »** → *Lancer le diagnostic*.
   Vérifie `lsusb`, `rtl_test`, `grgsm_scanner`, les bindings Python et le port UDP 4729, et affiche la **sortie brute**. Tout doit être vert avant d'aller plus loin.
2. Carte **« grgsm_livemon »** → saisissez un **ARFCN** (ex. `44`) **ou** une **fréquence en MHz** (ex. `943.8`) → *Lancer*.
   L'app affiche la correspondance (`943.8 MHz ↔ ARFCN 44 · P-GSM900`) et mémorise vos 6 dernières fréquences.
3. Le compteur **« X trames/s »** doit bouger → les cellules apparaissent dans la console live et sur la carte.
4. Activez **« Utiliser ma position GPS »** (page Carte) : sans point de mesure, une cellule captée **n'a pas de position** et n'apparaît donc pas sur la carte (aucune coordonnée n'est inventée).
5. Carte **« Balayage automatique des ARFCN »** → source *Auto* (ou une liste/plage de fréquences) → *Lancer le balayage* : l'app enchaîne les canaux toute seule et cartographie le voisinage.
6. Carte **« Capture SDCCH »** → ARFCN + durée → révèle le **chiffrement A5 réel**. Alarme immédiate si **A5/0**.
7. 🦈 Wireshark en parallèle : `wireshark -k -Y gsmtap -i lo` (UDP **4729**).

---

## 🔄 Mise à jour

```bash
cd sdr-passive-recon
git pull
./update.sh          # rapide (cache Docker conservé) — quelques dizaines de secondes
./update.sh --full    # reconstruction complète (recompile gr-gsm, 10-20 min)
```

Puis **`Ctrl+Shift+R`** dans le navigateur. Le **badge de version** en haut à droite doit être **gris** ; s'il est **rouge « MAJ requise »**, le bundle frontend affiché est plus vieux que l'API → relancez `./update.sh`.

> 📦 Téléchargé en **ZIP** au lieu de `git clone` ? Vous ne pourrez pas faire `git pull`. Préférez `git clone` (ou re-téléchargez l'archive complète à chaque mise à jour).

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

> 🐳 En Docker, la clé de chiffrement est générée dans le `.env` **à la racine** par `docker-up.sh`, et les URL internes (Mongo, API) sont gérées par `docker-compose.yml` — n'y touchez pas sans raison.

---

## 🩺 Dépannage

| Symptôme | Solution |
|---|---|
| ❌ `rtl_test` : *No supported devices found* | Débranchez/rebranchez la clé ; vérifiez le blacklist DVB de l'**étape 0** puis `sudo reboot`. |
| 🔌 Badge RTL-SDR gris | La clé n'est pas vue par le système, ou `grgsm_scanner`/`grgsm_livemon` sont absents. Lancez le **Diagnostic radio** : il dit précisément quoi. |
| 🔁 `RuntimeError: bind: Address already in use` au lancement de `grgsm_livemon` | Les apps gr-gsm ouvrent **elles aussi** un serveur UDP sur **4729** (sans `SO_REUSEADDR`) alors que le backend y écoute. L'app déplace ce port automatiquement (`--serverport 4739`, ou copie corrigée du script). **Utilisez les boutons de l'UI** ; en ligne de commande, ajoutez `--serverport 4739` ou arrêtez d'abord le backend. |
| 📉 `[R82XX] PLL not locked!` | Normal à l'initialisation du tuner R820T. Si le message boucle **et** que vous restez à 0 trame/s, essayez un autre ARFCN, réduisez le gain ou vérifiez l'antenne (900 MHz). |
| 🕳️ 0 trame/s alors que livemon tourne | Mauvais canal : les BCCH ne sont pas partout. Lancez un **balayage automatique** (source *Auto* avec un ARFCN d'amorce, ou une **plage de fréquences**) : il saute les canaux muets et trouve les bons. |
| 🗺️ Cellules absentes de la carte | Elles n'ont pas de **position** tant qu'aucun point de mesure n'existe : activez la **position temps réel** (elle s'active automatiquement quand un balayage démarre) ou ajoutez un point à la main. |
| 🔒 « Clé RTL-SDR occupée par : … » | Un scan / balayage / capture SDCCH tient déjà la clé. Arrêtez-le : un seul processus peut utiliser le RTL-SDR à la fois. |
| 🧩 `gr-gsm` introuvable via apt | Compilez-le depuis les sources, ou utilisez la **voie Docker**. |
| 🍃 Erreur de connexion MongoDB | Lancez MongoDB (`sudo systemctl start mongod`) ou utilisez Docker (géré par `run_local.sh` / `docker-up.sh`). |
| 🐳 Conflit apt `docker.io` / `docker-ce` / `docker-compose-v2` | Voir l'encadré des **prérequis Docker** ci-dessus : une seule famille de paquets à la fois. |
| 🕸️ Interface visiblement plus ancienne que l'API | Badge de version **rouge** → `./update.sh` puis `Ctrl+Shift+R` (cache navigateur). |
| 🦈 Wireshark : rien sur `gsmtap` | Filtre `gsmtap`, UDP port **4729**, interface `lo` ; lancez `grgsm_livemon` depuis la page **Capture**. |

### 🔍 Commandes utiles (Docker)

```bash
docker compose ps                 # état des conteneurs
docker compose logs -f backend    # logs du backend
docker compose restart backend    # redémarrer le backend
docker compose down               # arrêter (les données Mongo sont conservées)
docker compose down -v            # arrêter + effacer la base
```

---

## 🧪 Vérifier que tout est sain (sans matériel)

```bash
export REACT_APP_BACKEND_URL=http://localhost:8001
cd backend && python3 -m pytest tests/ -q          # unitaires / API
cd .. && API=http://localhost:8001 python3 tests/test_sweep.py   # intégration GSMTAP
```

---

## 🔒 Rappel légal

Usage **strictement passif et légal** uniquement. Aucune émission, aucune interception de contenu. Le respect de la réglementation locale relève de votre responsabilité.
