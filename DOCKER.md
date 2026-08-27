# 🐳 Déploiement Docker — S XTRIX S PASSIF

Stack **prête à l'emploi** : MongoDB + backend (FastAPI + radio) + frontend (React), avec la clé **RTL-SDR** accessible en USB. Objectif : *« juste à brancher l'USB »*.

> 🖥️ **Recommandé : hôte Linux x86_64** (Ubuntu/Debian). Le passthrough USB RTL-SDR et la compilation de gr-gsm sont fiables sur Linux ; ils ne fonctionnent pas dans Docker Desktop macOS/Windows (pas d'accès USB natif).

---

## ✅ Prérequis

- 🐧 **Linux** avec **Docker Engine** + plugin **Docker Compose v2** (`docker compose version`)
- 📡 Une clé **RTL-SDR (RTL2832U)** + antenne

---

## 1️⃣ Débloquer la clé RTL-SDR (côté HÔTE, une fois)

Le noyau Linux charge par défaut le pilote TV **DVB** qui « capture » la clé et empêche `librtlsdr`/`gr-gsm` de l'utiliser. À faire **sur l'hôte** (pas dans le conteneur) :

```bash
sudo tee /etc/modprobe.d/blacklist-rtl.conf >/dev/null <<'EOF'
blacklist dvb_usb_rtl28xxu
blacklist rtl2832
blacklist rtl2830
blacklist dvb_usb_v2
EOF
sudo reboot
```

Après redémarrage, branchez la clé et vérifiez côté hôte (si `rtl-sdr` y est installé) : `rtl_test -t` → `Found 1 device(s)`.

---

## 2️⃣ Démarrer (une commande)

```bash
chmod +x docker-up.sh
./docker-up.sh
```

Le script :
1. 🔐 génère un fichier `.env` avec une **clé de chiffrement** fraîche (au 1er run) ;
2. 🏗️ build les images (⏳ **la compilation de gr-gsm au 1er build prend 10–20 min** et télécharge GNU Radio) ;
3. 🚀 démarre les 3 conteneurs en arrière-plan.

Équivalent manuel :
```bash
echo "XTRIX_SECRET_KEY=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_')" > .env
docker compose up --build -d
```

---

## 3️⃣ Utiliser

- 🌐 **Frontend** : http://localhost:3000
- 🔌 **API backend** : http://localhost:8001/api/
- 📡 Branchez la clé RTL-SDR → le badge **RTL-SDR** passe au **vert 🟢** → **Nouvelle session** → **Démarrer** → scan réel 🎯
- 🎧 **Capture continue (recommandé)** : page *Capture Wireshark* → carte **grgsm_livemon** → ARFCN + **Lancer**. L'**ingestion est activée automatiquement** : chaque trame **SI3** reçue (MCC/MNC/LAC/CID/ARFCN/niveau) devient une observation → la **Live Signal Console**, la **carte** et les **menaces** se remplissent en direct. Le compteur **« X trames/s »** confirme immédiatement que la clé capte.
- 🛰️ **Voisins & chiffrement** : la carte *« Paramètres SI observés »* décode en direct les **SI1/SI2/SI2bis/SI2ter** (liste de voisins BA — bit map 0 et range 1024/512/256/128) et les **SI3/SI4** (CRO, T3212, cellule barrée, CCCH, GPRS).
- 🔄 **Balayage automatique (sans intervention)** : carte *« Balayage automatique des ARFCN »* → **Lancer**. `grgsm_livemon` ne démodule qu'un canal à la fois : le balayage l'enchaîne d'un ARFCN à l'autre (durée de séjour réglable, 20 s par défaut), note ce qui a été capté par canal (cellule, voisins, chiffrement, niveau) et **saute automatiquement les canaux muets** au bout de 8 s. Cinq sources : **auto** (canaux déjà observés + voisins décodés dans les SI2 → la file s'étend de proche en proche à chaque découverte), **bande complète** (GSM900 / E-GSM900 / DCS1800 / GSM850), **liste d'ARFCN**, **liste de fréquences en MHz** ou **plage de fréquences** (début / fin / pas de 200 kHz). Option **capture SDCCH automatique** sur le canal le plus fort à chaque tour → chiffrement A5 réel sans rien faire.
- 🎚️ **Fréquence saisie à la main** : sur la carte *grgsm_livemon*, un champ **MHz** remplace l'ARFCN si vous préférez (`943.8` → `ARFCN 44 · P-GSM900`, écart au centre du canal affiché, 6 dernières fréquences en raccourcis). Une fréquence hors grille GSM est signalée mais reste autorisée.
- 🔴 **Carte du balayage en direct** : page *Carte & Cellules* → cellules colorées par **niveau de menace** (bascule Opérateur/Menace), bandeau live du balayage, **halo animé** sur les cellules qui viennent d'être captées et filtre « découvertes du balayage ».
- 🔐 **Capture SDCCH (chiffrement A5 réel)** : carte *« Capture SDCCH »* → choisissez un ARFCN observé + une durée (10-60 s) → l'app enregistre le signal réel (`rtl_sdr`), le convertit en cfile et le décode (`grgsm_decode -m SDCCH8|BCCH_SDCCH4`). Les trames **Cipher Mode Command** révèlent l'**A5** réellement utilisé. Tant qu'aucune n'est capturée, le chiffrement reste « non observé » (jamais inventé). Ne bougez pas l'antenne pendant l'enregistrement ; la clé est réservée pendant la capture.
- 🚨 **Alerte terrain A5/0** : dès qu'une trame annonce **A5/0 (aucun chiffrement)**, une alarme sonore + une alerte rouge se déclenchent immédiatement, et un **événement critique** est journalisé dans la session.
- 📍 Pour voir les cellules sur la carte, une position est nécessaire : bouton **« Utiliser ma position GPS »** (bandeau de la carte des trames) ou ajout d'un point de mesure depuis *Map & Cells*.
- 📻 **Décodeur TETRA (optionnel, tetra-kit)** : le module TETRA n'est **pas** embarqué dans l'image (pour ne pas l'alourdir). Compilez-le une seule fois dans le volume persistant :
  ```bash
  ./install-tetra.sh      # compile tetra-kit dans le conteneur backend (volume tetra-kit)
  ```
  Puis page *Décodeur TETRA* → fréquence (936.4 MHz par défaut) → **Démarrer**. Chaîne `phy (π/4-DQPSK) → decoder (UDP 42000) → JSON (UDP 42100) → recorder` : voix décodées (lecteurs audio in-app), messages **SDS**, **talkgroups (GSSI)**, **SSI** et détection de **chiffrement** en temps réel. Tant que tetra-kit n'est pas compilé, la page affiche « build local requis » et le bouton reste désactivé.
- 🕵️ **IMSI Catcher** (page *IMSI Catcher*) : portage natif de [95M730c](https://github.com/TheEyeOfCyber/95M730c) — dès qu'une capture GSM tourne (`grgsm_livemon` + ingestion, page *Capture*), la table se remplit des identités **IMSI / TMSI** réellement paginées sur le canal CCCH/PCH, appariées au **LAC / CI / opérateur**. Aucun Wireshark requis, signalisation descendante uniquement.
- 📡 **Détecteur RF — toute fréquence** (page *Détecteur RF*) : navigateur de la base [RF-Protocol-Database](https://github.com/Ringmast4r/RF-Protocol-Database) (**692 protocoles Sub-GHz**, 315/433/868/915 MHz), et un **balayage `rtl_power`** qui détecte les porteuses actives d'une bande ISM et les identifie via la base. `rtl_power` fait partie du paquet `rtl-sdr` déjà présent dans l'image → fonctionne en local sans installation supplémentaire. **Cascade** : si une porteuse détectée tombe sur une grille GSM (bandes de balayage `gsm900`/`gsm850`), un bouton **« Écouter (livemon ARFCN X) »** lance directement `grgsm_livemon` sur ce canal.
- 💓 **Station 24/7** (page *Station 24/7*) : mode autonome — un **watchdog** relance le balayage automatique des ARFCN s'il s'arrête, et envoie une alerte à votre **webhook** (aucune clé requise ; LAN autorisé) sur **bascule A5/0**, **paging flood** ou **nouvelle IMSI**. Collez l'URL, cliquez **Tester** (POST JSON réel), activez les 3 événements souhaités et basculez **Surveillance**. Journal des livraisons webhook affiché en direct.
- 🧠 **Assistant IA local** (page *Assistant IA*) : IA **100% locale via [Ollama](https://ollama.com)** (aucune donnée ne sort). Sur l'hôte : installez Ollama, puis `ollama pull mistral` (modèle configurable dans l'UI). L'assistant lit la télémétrie **réelle** de la session (cellules, menaces, bascules A5/0, IMSI, paging), l'explique, répond aux questions, rédige une synthèse et **propose des actions défensives** (activer la Station, envoyer une alerte webhook, marquer une cellule Rogue) exécutables en un clic — ou automatiquement si « Défense auto » est activée. Tant qu'Ollama n'est pas lancé, la page affiche « Ollama hors ligne ».
- 📶 **Cascade rtl_433** (page *Détecteur RF*) : installez `rtl-433` sur l'hôte (`apt install rtl-433`). Sur une porteuse Sub-GHz (315/433/868/915 MHz) détectée par le balayage, le bouton **« Décoder (rtl_433) »** lance une écoute courte et affiche le **contenu réel décodé** des capteurs/télécommandes (modèle, id, température, humidité, bouton…). La *Station 24/7* peut aussi surveiller ces bandes **en continu** (option « rtl_433 continue ») et journaliser les capteurs vus.
- 🧭 **Radiogoniométrie KrakenSDR** (page *Radiogoniométrie*) : avec un **KrakenSDR** (5 canaux cohérents) + `krakensdr_doa`, l'app poll son flux `DOA_value.html` (angle, confiance, RSSI, lat/lon) — renseignez l'URL dans la config (ex. `http://krakensdr.local:8081`). Vous pouvez aussi pointer le « Full POST » du krakensdr_doa vers `POST /api/kraken/doa`. À partir des **relèvements d'azimut** pris depuis plusieurs positions (KrakenSDR mobile), l'app **triangule** (intersection des azimuts, moindres carrés) et **trilatère** (corrélation RSSI) pour **pointer la source suspecte sur la carte** (lat/lon + cercle d'incertitude).

Commandes utiles :
```bash
docker compose logs -f            # suivre les logs
docker compose logs -f backend    # logs du backend uniquement
docker compose down               # arrêter (les données Mongo sont conservées)
docker compose down -v            # arrêter + effacer la base de données
docker compose up --build -d      # reconstruire après modification du code
./update.sh                       # mise à jour rapide (cache conservé)
./update.sh --full                # reconstruction complète (recompile gr-gsm)
```

---

## ⚙️ Comment ça marche

| Service | Image / build | Rôle |
|---|---|---|
| `mongo` | `mongo:7` | Base de données (volume `mongo-data`) |
| `backend` | `./backend/Dockerfile` (Debian Bullseye + GNU Radio 3.8 + gr-gsm compilé + venv Python 3.11 via `uv`) | FastAPI (port 8001), invoque `rtl_test` / `grgsm_scanner` |
| `frontend` | `./frontend/Dockerfile` (build React servi en statique) | UI (port 3000) |

- 🔌 **USB** : le backend tourne en `privileged` avec `/dev/bus/usb` monté → il voit la clé branchée sur l'hôte.
- 🧠 **Pourquoi Debian Bullseye ?** GNU Radio 3.8 y est packagé en `main` → gr-gsm compile de façon fiable, sans dépôt `universe` ni PPA. Le **Python 3.9 système** porte les bindings GNU Radio (utilisés par `grgsm_scanner`). Le backend FastAPI, lui, tourne dans un venv **isolé en Python 3.11** provisionné par `uv` : ses dépendances (numpy 2.4 / pandas 3.0…) exigent Python ≥ 3.11, mais restent séparées du Python système.
- 🔐 `XTRIX_SECRET_KEY` (optionnel) chiffre au repos les identifiants du connecteur S XTRIX. Sans clé, l'app démarre quand même (stockage en clair).

---

## 🩺 Dépannage

> 🧪 **Commencez toujours par le diagnostic intégré** : page **Capture Wireshark** → carte **« Diagnostic radio (RTL-SDR / gr-gsm) »** → bouton *Lancer le diagnostic*. Il exécute les vraies commandes dans le conteneur (`lsusb`, `rtl_test -t`, `grgsm_scanner --help`, import des bindings python) et affiche la **sortie brute** + des pistes de correction. Le bouton *Copier le rapport* permet de tout coller ici en cas de blocage.
> La même carte affiche aussi la **sortie brute du dernier balayage `grgsm_scanner`** (lignes reçues, stderr, nombre de cellules parsées) et les **logs de `grgsm_livemon`** en cas de crash immédiat.

| Symptôme | Solution |
|---|---|
| 🔌 Badge RTL-SDR reste **gris** | Clé non vue par l'hôte : refaites le blacklist DVB (§1) + `sudo reboot`, rebranchez la clé, puis `docker compose restart backend`. |
| ❌ `No supported devices found` dans les logs backend | La clé n'est pas passée au conteneur : vérifiez qu'elle est branchée **avant** `docker compose up`, et que l'hôte est bien Linux (pas Docker Desktop mac/win). |
| ⛔ `usb_claim_interface error -6` / clé occupée | Un autre processus tient la clé (`grgsm_livemon` déjà lancé, scan en cours, ou un `rtl_*` côté hôte). Arrêtez-le puis relancez. |
| 🔁 `RuntimeError: bind: Address already in use` au lancement de `grgsm_livemon` / `grgsm_livemon_headless` / `grgsm_decode` | Ces apps gr-gsm ouvrent **elles aussi** un serveur UDP sur **4729** (sans `SO_REUSEADDR`) alors que le backend y écoute pour décoder les trames → elles meurent instantanément. L'application déplace automatiquement ce port : `--serverport 4739` si le script expose l'option (gr-gsm récent), sinon exécution d'une **copie corrigée** du script. Le GSMTAP continue d'être émis vers 4729 (`--collectorport`). **Utilisez les boutons de l'UI** (le lancement manuel en ligne de commande, lui, entre bien en conflit). Manuellement : `grgsm_livemon_headless -f 943.8M --serverport 4739`, ou `docker compose stop backend` d'abord. Le *Diagnostic radio* indique la méthode appliquée. |
| 🧱 `ModuleNotFoundError: grgsm` dans le diagnostic | Les bindings python de gr-gsm ne sont pas dans le `sys.path` : reconstruisez avec `docker compose build --no-cache backend` (le Dockerfile ajoute désormais le bon chemin automatiquement). |
| 🧩 `docker compose: command not found` | Le projet fonctionne aussi avec l'ancien `docker-compose` (v1). Pour installer Compose v2, la commande dépend de votre Docker : **Docker CE** (dépôt officiel) → `sudo apt install docker-compose-plugin` ; **docker.io** (dépôt Ubuntu) → `sudo apt install docker.io docker-compose-v2`. |
| ⛔ `docker-compose-v2 : Dépend: docker.io mais ne sera pas installé` | Conflit de paquets : `docker-compose-v2` (Ubuntu) exige `docker.io`, incompatible avec **Docker CE**. Trois issues : (1) rien à faire, `sudo docker-compose up --build -d` suffit — le fichier est compatible v1 ; (2) `sudo apt install docker-compose-plugin` si vous êtes en Docker CE ; (3) installation manuelle du plugin : `sudo mkdir -p /usr/local/lib/docker/cli-plugins && sudo curl -SL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$(uname -m) -o /usr/local/lib/docker/cli-plugins/docker-compose && sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose`. Les scripts `docker-up.sh` / `update.sh` affichent la commande adaptée à votre système. |
| ⛔ `ERROR: Invalid interpolation format ... "${XTRIX_SECRET_KEY:-}"` | Vous utilisez **docker-compose v1** avec une ancienne version du fichier. Récupérez le code à jour (`./update.sh`) : `docker-compose.yml` est désormais compatible v1 (clé `version` + interpolation simple). Sinon, passez à Compose v2 : `sudo apt install docker-compose-v2` puis `docker compose up -d`. |
| 🧮 `shmget` / `Cannot allocate memory` au scan | Mémoire partagée insuffisante pour GNU Radio : `shm_size: "2gb"` est déjà dans `docker-compose.yml`. Si l'erreur persiste, ajoutez `ipc: "host"` au service `backend` (Compose v2 uniquement) et/ou sur l'hôte : `sudo sysctl kernel.shmmni=32000`. |
| 🐍 `No matching distribution found for aiohappyeyeballs==2.7.1` / `numpy==2.4.6` au build backend | Le `requirements.txt` est figé en Python 3.11 (numpy 2.4 / pandas 3.0 exigent ≥ 3.11). Récupérez le code à jour (`./update.sh --full`) : le Dockerfile provisionne désormais un **venv Python 3.11 via `uv`** pour le backend (le python3.9 système reste dédié à gr-gsm). |
| 🐢 Build très long / échoue sur gr-gsm | Le build compile GNU Radio + gr-gsm (long). En cas d'échec réseau, relancez `docker compose build backend`. |
| 🍃 Backend ne se connecte pas à Mongo | Attendez quelques secondes que `mongo` démarre, ou `docker compose restart backend`. |
| 🌐 UI ok mais aucun appel API | Le frontend appelle `http://localhost:8001` (figé au build). Ne changez pas les ports publiés, ou reconstruisez le frontend avec le bon `REACT_APP_BACKEND_URL`. |

---

## ⚖️ Rappel légal

Usage **strictement passif et légal** uniquement — aucune émission, aucune interception de contenu. Le respect de la réglementation locale relève de votre responsabilité.
