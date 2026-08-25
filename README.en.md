<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/7743b1740719e8b9a110727c55b88ce5246818fd691b863232e14d1bfdf62e5a.jpeg" alt="SDR Passive Recon" width="100%" />

# 📡 SDR Passive Recon

### Passive radio-cell mapping & analysis · Rogue BTS / IMSI-catcher detector

*100% passive · 100% legal · 0 simulated data — real signals only*

![Version](https://img.shields.io/badge/version-1.6.5-06B6D4?style=flat-square)
![Passive](https://img.shields.io/badge/mode-100%25%20passive-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/use-legal%20only-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/data-real%20only-orange?style=flat-square)
![Radio](https://img.shields.io/badge/radio-RTL--SDR%20%2B%20gr--gsm-critical?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-yellow?style=flat-square)

[🇫🇷 Français](./README.md) · 🇬🇧 English · 🚀 [Install](./INSTALL.md) · 🐳 [Docker](./DOCKER.md)

</div>

---

## 🛰️ What is it?

**SDR Passive Recon** is a **local** app that *passively* listens to the radio cells around you, **maps them in real time** and spots **fake base stations** (Rogue BTS / IMSI-catchers) with a threat-scoring engine.

Everything comes from your own hardware: an **RTL-SDR dongle** + `gr-gsm` demodulate the GSM broadcast channel, the app decodes the **real GSMTAP frames** (SI1/SI2/SI3/SI4), derives the cells, their **neighbours** and their **A5 ciphering**, and alerts you the moment something looks wrong.

> 🔒 **Strictly passive & legal**: no transmission, no interception of content, no interference. It only observes what the network broadcasts publicly (BCCH/CCCH).
>
> 🚫 **Zero fabricated data**: no simulation generator, no default GPS coordinates, no external database. A value that was not observed stays "not observed".

---

## 🖼️ Preview

<div align="center">

**🗺️ Map & Rogue BTS detector**

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/02922fe1a4208eac841b884fea3c51aa0a63867fab4dca5f4ec9346c0c8cd914.jpeg" alt="Map & detector" width="80%" />

**🔥 Heatmap of IMSI-catcher detections**

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/e147097095b2c5aa115439f01595ba06b97dce2a7d6b836680239e03919473f8.jpeg" alt="Heatmap" width="80%" />

<sub>💡 Interface previews. Drop your own screenshots into <code>docs/screenshots/</code> to feature them here.</sub>

</div>

---

## 📡 Real-time radio chain

| | Feature | Description |
|---|---|---|
| 🩺 | **Radio diagnostics** | Runs `lsusb`, `rtl_test`, `grgsm_scanner` and shows the **raw output**: you know exactly why the dongle or `grgsm_livemon` won't start |
| 📶 | **Live GSMTAP frames** | `grgsm_livemon` pushes real GSMTAP to **UDP 4729**; the app ingests it, counts **frames/s** and turns SI messages into **cells** on the map |
| 🛰️ | **Neighbours & SI parameters** | Decodes **SI1 / SI2 / SI2bis / SI2ter** (BA neighbour lists: bit map 0 and range 1024/512/256/128, `libosmocore` formulas) and **SI3 / SI4** (CRO, T3212, cell barred, CCCH, GPRS) |
| 🔐 | **SDCCH capture → A5 ciphering** | Records the raw signal (`rtl_sdr`) then decodes it (`grgsm_decode`): **Cipher Mode Command** frames reveal the **A5 algorithm actually in use** around you |
| 🚨 | **Instant A5/0 alert** | **Audible + visual** alarm as soon as missing encryption (A5/0) is observed — a classic IMSI-catcher signature |
| 🔄 | **Automatic ARFCN sweep** | `grgsm_livemon` demodulates one channel at a time: the sweep hops by itself, records what was picked up per channel and **skips silent channels** after 8 s |
| 🎚️ | **Hand-typed frequency** | Type **943.8 MHz** instead of an ARFCN: the app shows the mapping (`↔ ARFCN 44 · P-GSM900`), the offset from the channel centre, and keeps your **last 6 frequencies** |
| 🦈 | **Wireshark export** | Live **GSMTAP** stream (filter `gsmtap`, UDP 4729) + replayable **PCAP** files |

### 🔄 Sweep sources

| Source | What it sweeps |
|---|---|
| **Auto** *(recommended)* | Channels **already observed** + **neighbours decoded from SI2** → the queue expands from cell to cell on every discovery |
| **Full band** | GSM900 (124 channels) · E-GSM900 (194) · DCS1800 (374) · GSM850 (124) |
| **Manual list** | Your ARFCNs: `44, 62, 75` |
| **Frequency list** | Your frequencies in MHz: `925.2, 943.8, 1842.6` → snapped to their channel (200 kHz grid) |
| **Frequency range** | Start / end / step: `935 → 940 MHz` in 200 kHz steps = 26 channels in a row |

Options: dwell per channel (10-120 s), **continuous loop** or single pass, skip silent channels, and **automatic SDCCH capture** on the strongest channel of each cycle.

---

## 🧭 Analysis, map & threats

| | Feature | Description |
|---|---|---|
| 🗺️ | **Interactive map** | Cells coloured by **threat level** (or by operator), threat flags, real-time GPS position, recorded track |
| 🔴 | **Live sweep map** | Live banner (current ARFCN, progress, cycle), **animated halo** on cells just picked up, **BAL** badge and a "sweep discoveries only" filter |
| 🚨 | **Rogue BTS detector** | Threat scoring (Critical → Low) with detailed indicators: A5/0 ciphering, abnormal signal, inconsistent LAC, empty neighbour list, forced reselection (CRO)… |
| ⚙️ | **Threshold tuning** | Adjust indicator **weights** and **thresholds** (levels, strong-signal dBm, CRO, distances) to your field — persisted |
| 🔥 | **Heatmap** | IMSI-catcher detection hotspots aggregated **over time** |
| 🔗 | **Advanced correlation** | Cross-session persistence · **mobile** IMSI-catcher · global campaign view |
| ⏱️ | **Time replay** | Time slider (play/pause · ×1/×2/×4) replaying the **appearance of detections** + activity histogram |
| 🛰️ | **Community base** | All cells **merged** (multi-session) with a **reliability score** · 100% crowdsourced, no government database |
| 📶 | **Spectrum view** | Rendering of detected frequencies (2G/3G/4G/5G, EARFCN/UARFCN/NR-ARFCN math) |
| 🧬 | **GSM transcription** | Detailed frame decoding (Wireshark-style tree) |
| ⚡ | **Real-time sync** | Continuous, persistent import from the **S XTRIX S** app |

---

## 🔌 Data sources (no simulation)

| Source | Cloud ☁️ | Local 💻 | Requirements |
|---|:---:|:---:|---|
| 🛜 **USB RTL-SDR** (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 📱 **S XTRIX S** (real cells from your phone) | ✅ | ✅ | Connected S XTRIX account |
| 📁 **Capture import** (gr-gsm / PCAP) | ✅ | ✅ | A file to import |

> ⚠️ With no dongle plugged in, every hardware feature answers an explicit **"RTL-SDR hardware missing"** (HTTP 400) — never with invented data.

---

## 🚀 Quick start

### 🐳 Docker (recommended — everything is compiled for you)

```bash
git clone <your-repo>.git sdr-passive-recon
cd sdr-passive-recon
chmod +x docker-up.sh update.sh
./docker-up.sh            # MongoDB + radio backend (gr-gsm compiled) + frontend
```

⏳ The **first build takes 10-20 min** (GNU Radio + `gr-gsm` compiled from source). Then open **http://localhost:3000**, plug the dongle in 🔌, and the **RTL-SDR** badge turns green 🟢.

### 💻 Or native install (Ubuntu/Debian)

```bash
chmod +x install.sh run_local.sh
./install.sh && ./run_local.sh
```

📘 Detailed guides: **[INSTALL.md](./INSTALL.md)** (step by step, first scan, troubleshooting) · **[DOCKER.md](./DOCKER.md)** (USB passthrough, DVB blacklist, Docker troubleshooting).

### 🔄 Updating

```bash
git pull && ./update.sh    # fast: Docker cache is kept
./update.sh --full         # full rebuild (recompiles gr-gsm)
```

The **version badge** in the top-right corner must read `v1.6.5` in grey. If it turns **red "MAJ requise"**, your frontend bundle is stale → `./update.sh` then `Ctrl+Shift+R`.

---

## 🧱 Tech stack

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query *(tactical dark theme)*
- **Backend** — 🐍 FastAPI · Motor (async MongoDB) · real-time GSMTAP UDP ingestion
- **Database** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`, `rtl_sdr`) · GSMTAP / PCAP

### 📁 Repository layout

```
backend/          FastAPI · capture.py (GSMTAP ingestion) · si_decoder.py (SI1-SI4)
                  sweeper.py (ARFCN sweep) · sdcch.py (A5 ciphering)
                  grgsm_apps.py (UDP 4729 port workaround) · diagnostics.py
frontend/         React · pages/ (Map, Threats, Capture, Replay, Spectrum…)
                  components/ (SweepAuto, SdcchCapture, SiObserved, MapView…)
docker-compose.yml · docker-up.sh · update.sh · install.sh · run_local.sh
tests/ · backend/tests/       integration & unit tests
```

### 🌐 Ports

| Service | Port |
|---|---|
| Frontend | `3000` |
| Backend API | `8001` (routes prefixed with `/api`) |
| MongoDB | `27017` |
| GSMTAP (UDP) | `4729` |

---

## 🧪 Tests

```bash
# unit / API (no hardware needed)
export REACT_APP_BACKEND_URL=http://localhost:8001
cd backend && python3 -m pytest tests/ -q

# integration (injects real GSMTAP frames on UDP 4729)
cd .. && API=http://localhost:8001 python3 tests/test_sweep.py
API=http://localhost:8001 python3 tests/test_gsmtap_ingest.py
```

---

## 🛡️ Security

- 🚫 **Anti-SSRF**: outbound URLs (S XTRIX connector) are validated — internal/private targets blocked
- 🔐 **Secrets encrypted at rest** (Fernet)
- 📡 **UDP egress restricted** to loopback / private LAN for the live stream
- 🧩 **Hardened CORS**
- 🔒 **Hardware lock**: only one process at a time on the dongle (scan / sweep / SDCCH), released automatically when a session stops

> ⚠️ **Single-user local tool** with no authentication by design. Add access protection before any public exposure.

---

## ⚖️ Legal notice

This tool is intended **solely** for authorized passive analysis, for research, defensive security and awareness purposes. Complying with local regulations is the user's responsibility. **No transmission, no interception of communications.**

## 📄 License

Released under the **MIT** license — see [`LICENSE`](./LICENSE).

<div align="center">

---

*Made with ❤️ and lots of radio waves 📻*

</div>
