<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/abf3fe27b8f8558f1cc526fdee4bc00f1ce016c5b7c84499a8ec7a34e4fd491c.jpeg" alt="S XTRIX S PASSIF" width="100%" />

# 📡 S XTRIX S PASSIF

### Passive multi-protocol SIGINT platform · Rogue BTS / IMSI-catchers · Direction finding · Counter-surveillance · 24/7 monitoring

*100% passive · 100% legal · 0 simulated data — real signals only*

![Version](https://img.shields.io/badge/version-2.12.0-06B6D4?style=flat-square)
![Passive](https://img.shields.io/badge/mode-100%25%20passive-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/use-legal%20only-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/data-real%20only-orange?style=flat-square)
![Radio](https://img.shields.io/badge/radio-RTL--SDR%20%C2%B7%20KrakenSDR%20%C2%B7%20HackRF-critical?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-yellow?style=flat-square)

[🇫🇷 Français](./README.md) · 🇬🇧 English · 🚀 [Install](./INSTALL.md) · 🐳 [Docker](./DOCKER.md)

</div>

---

## 🛰️ What is it?

**S XTRIX S PASSIF** is a **local passive SIGINT platform**. It *passively* listens to the radio spectrum around you, **maps cells and emitters in real time**, spots **fake base stations** (Rogue BTS / IMSI-catchers), **locates suspicious sources through direction finding**, detects **hostile scanners watching you** and can **monitor a site 24/7** with automatic alerts.

Starting from the GSM core (RTL-SDR + `gr-gsm`), the tool now covers a broad range of protocols: **GSM/2G**, **LTE/5G** signalling (bands), **TETRA**, **trunked digital radio** (P25 / DMR / NXDN / Motorola / EDACS…) and **Sub-GHz** (433 / 868 / 915 MHz).

> 🔒 **Strictly passive & legal**: no transmission, no interception of content, no interference. It only observes what is broadcast publicly (BCCH/CCCH, beacons, signalling headers).
>
> 🚫 **Zero fabricated data**: no simulation generator, no default GPS coordinates, no external database. A value that was not observed stays "not observed". Without hardware, the relevant features answer an explicit **HTTP 400**.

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

## 🧩 Modules

The interface is organised into **5 groups** (collapsible sidebar). Every module runs 100% on real data; hardware features are unavailable in the cloud (explicit 400 response) and active locally with the hardware.

### 📥 Capture & Real-Time

| Module | Purpose |
|---|---|
| 🌊 **Live Scan** | Real-time signal console, event timeline, stat cards, GSMTAP **frames/s** counter, gr-gsm/CSV import |
| 💓 **24/7 Station** | Persistent autonomous mode with a **watchdog** (restarts the sweep by itself) + **webhook alerts** (A5/0, paging flood, new IMSI, RF sensor) and a delivery log |
| 🗂️ **Multi-Receiver** | Several ARFCNs in parallel: **multi-dongle** mode (one `grgsm_livemon` per dongle) or **wideband** (auto-generated GNU Radio flowgraph) |
| 🦈 **Wireshark Capture** | Radio diagnostics, live **GSMTAP** stream (UDP 4729), SI1-SI4 decoding, **SDCCH → A5** capture, automatic sweep, manual frequency, **PCAP** export |

### 🚨 Analysis & Threats

| Module | Purpose |
|---|---|
| 🚨 **Real-time threats** | **Unified SOC dashboard**: aggregates Rogue BTS + **BTS clones (Guardian)** + hostile TSCM scanners + re-paged TMSI targets + SIGINT detections on **one map** + a **24/7 alert feed** (severity, source, position, timestamp) |
| 🛡️ **BTS Guardian** | **Passive anti-clone / anti-spoof**: mark your **trusted** cells → frozen fingerprint (ARFCN, SI hash, neighbours, expected A5, power); **alerts on cloning / spoofing** (CGI moved to another ARFCN, A5/0 downgrade, emptied neighbours, over-powering) |
| ⚠️ **Rogue BTS detector** | Threat scoring (Critical → Low): A5/0, abnormal signal, inconsistent LAC, empty neighbour list, forced reselection (CRO)… + persistent **threshold tuning** |
| 🕵️ **IMSI Catcher** | Extracts **IMSI / TMSI / LAC / CI** from real Paging Requests (native port of **95M730c**, no pyshark) — downlink signalling only |
| 🪪 **TMSI / Identities** | **EAP-SIM/AKA decoder** (pseudonym → IMSI, AES-128) + **MSISDN→TMSI mapper** by set intersection + **target lock** (alert on re-paging, optional **auto direction finding**) |
| 🛡️ **Counter-surveillance (TSCM)** | Detects **hostile scanners** watching you: active probe / targeted listening / sequential sweep, device fingerprint + 0-10 threat score |
| 🔔 **Paging detector** | Counts real **Paging Requests** per ARFCN (sliding window) → alert above threshold (IMSI-catcher / StingRay signature) |
| 🔗 **Correlation** | Cross-session persistence · **mobile** IMSI-catcher · global campaign view |
| 🔓 **Cipher history** | **Per-cell A5 timeline** with **downgrade → A5/0** detection (IMSI-catcher signature) + reinforced alarm |

### 🗺️ Map & Replay

| Module | Purpose |
|---|---|
| 🗺️ **Map & Cells** | Cells coloured by **threat level** (or operator), flags, real-time GPS position, **live sweep map** (animated halo, BAL badge) |
| 🧭 **Direction finding** | **KrakenSDR** (5 coherent channels): bearing → **triangulation** (confidence-weighted least squares, covariance **uncertainty ellipse**) + **RSSI trilateration**, receiver GPS track |
| 🎯 **SIGINT / RF Map** | Multi-protocol detections (GSM / WiFi / BLE / PMR-446) coloured + Karma/Pineapple/Rogue flag + log-distance **RSSI triangulation** |
| 📶 **Spectrum / Frequencies** | Rendering of detected frequencies (2G/3G/4G/5G, EARFCN/UARFCN/NR-ARFCN math) + waterfall |
| ⏱️ **Time replay** | Time slider (play/pause · ×1/×2/×4) replaying the appearance of detections + activity histogram |
| 🌍 **Community base** | All cells **merged** (multi-session) with a **reliability score** · 100% crowdsourced, no government database |

### 🔬 Decoding & RF

| Module | Purpose |
|---|---|
| 〰️ **RF detector** | **All-frequency** sweep (`rtl_power` / wideband SDR) + **RF-Protocol-Database** (692 Sub-GHz protocols) + real **rtl_433** decoding (433/868/915 MHz) |
| 🔢 **GSM decoding** | Detailed frame transcription (Wireshark-style tree), hex decoder, observed radio measurements |
| 📻 **TETRA decoder** | **tetra-kit** chain (π/4-DQPSK): frames, SSI/GSSI, SDS, ciphering, **decoded voice** (built-in audio players) |
| 📡 **GopherTrunk** | Bridge to the **trunked** scanner (P25/DMR/TETRA/NXDN/Motorola/EDACS/LTR/MPT1327…): **live map** of calls per talkgroup (animated trail) + **time replay** |
| 🎙️ **File decoder** | **IQ (.cfile)** recording (`rtl_sdr`) with **quality control** (RMS/clipping/DC) + `grgsm_decode` decoding + mini-player for decoded voice |

### ✈️ Aviation · Maritime · GNSS

| Module | Purpose |
|---|---|
| ✈️ **ADS-B Aviation** | Live aircraft on the map (position, altitude, callsign, squawk, speed, track) via `dump1090` — Mode-S / ADS-B **1090 MHz**, 100% passive |
| 🚢 **AIS Maritime** | Live ships (MMSI, name, course, speed, type) via `rtl_ais` + **AIVDM** decoding (`pyais`) — **162 MHz** |
| 📊 **Wideband spectrum survey** | Continuous sweep (`rtl_power` / `hackrf_sweep` / `soapy_power`) → spectrum **occupancy map** (max-hold + %), emitter detection and **new-emitter alerts** |
| 🛰️ **GNSS jamming / spoofing** | Passive **GPS L1 (1575.42 MHz)** monitor: learns a baseline then raises a **jamming alert** (power spike) / **anomaly** (possible spoofing) |

### 🧰 Tools

| Module | Purpose |
|---|---|
| 🔏 **Crypto & Integrity** | SHA-256/512 fingerprints of artefacts (chain of custody), session manifest, hash calculator / verifier |
| ⏪ **Session Replay** | **GSMTAP PCAP** export, artefacts, event/cell tables, cross-session comparison |
| 🧠 **AI Assistant** | **100% local (Ollama, `mistral`)** SIGINT analyst: contextual chat over your real telemetry + **protective decisions** (station, flag cell, direction finding), opt-in auto-defense |

> 🧾 **Signed field report** — from the top bar (**Report** button), export a professional **PDF** or **CSV** with **SHA-256 fingerprint + HMAC signature** (verifiable, deterministic chain of custody).

---

## 📡 Real-time GSM radio chain (detail)

| | Feature | Description |
|---|---|---|
| 🩺 | **Radio diagnostics** | Runs `lsusb`, `rtl_test`, `grgsm_scanner` and shows the **raw output**: you know exactly why the dongle or `grgsm_livemon` won't start |
| 📶 | **Live GSMTAP frames** | `grgsm_livemon` pushes real GSMTAP to **UDP 4729**; the app ingests it, counts **frames/s** and turns SI messages into **cells** on the map |
| 🛰️ | **Neighbours & SI parameters** | Decodes **SI1 / SI2 / SI2bis / SI2ter** (BA neighbour lists: bit map 0 and range 1024/512/256/128, `libosmocore` formulas) and **SI3 / SI4** (CRO, T3212, cell barred, CCCH, GPRS) |
| 🔐 | **SDCCH capture → A5 ciphering** | Records the raw signal (`rtl_sdr`) then decodes it (`grgsm_decode`): **Cipher Mode Command** frames reveal the **A5 algorithm actually in use** around you |
| 🚨 | **Instant A5/0 alert** | **Audible + visual** alarm as soon as missing encryption (A5/0) is observed — a classic IMSI-catcher signature |
| 🔄 | **Automatic ARFCN sweep** | `grgsm_livemon` demodulates one channel at a time: the sweep hops by itself, records what was picked up per channel and **skips silent channels** after 8 s |
| 🎚️ | **Hand-typed frequency** | Type **943.8 MHz** instead of an ARFCN: the app shows the mapping (`↔ ARFCN 44 · P-GSM900`), the offset from the channel centre, and keeps your **last 6 frequencies** |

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

## 🔌 Data sources (no simulation)

| Source | Cloud ☁️ | Local 💻 | Requirements |
|---|:---:|:---:|---|
| 🛜 **USB RTL-SDR** (`grgsm_livemon`, `grgsm_scanner`, `grgsm_decode`, `rtl_sdr`, `rtl_power`, `rtl_433`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 🧭 **KrakenSDR** (5-channel direction finding) | ❌ | ✅ | KrakenSDR + `krakensdr_doa` |
| 📡 **Wideband SDR** (HackRF / USRP / bladeRF / Airspy / LimeSDR) | ❌ | ✅ | `hackrf` / `SoapySDR` / `uhd` (`./install-wideband.sh`) |
| 📻 **TETRA** (tetra-kit) | ❌ | ✅ | tetra-kit compiled (`./install-tetra.sh`) |
| 📡 **GopherTrunk** (trunked radio) | ❌ | ✅ | GopherTrunk binary (`./install-gophertrunk.sh`) |
| 📱 **S XTRIX S** (real cells from your phone) | ✅ | ✅ | Connected S XTRIX account |
| 📁 **Capture import** (gr-gsm / PCAP / .cfile) | ✅ | ✅ | A file to import |

> ⚠️ With no hardware plugged in, every relevant feature answers an explicit **"hardware missing"** (HTTP 400) — never with invented data. The EAP-SIM/AKA decoder, TMSI mapper, counter-surveillance analyser, RF database, maps and triangulation work **everywhere** (real ingested data).

---

## 🖥️ Supported hardware

| Hardware | Use |
|---|---|
| **RTL-SDR** (RTL2832U) | GSM/2G core, SDCCH capture, Sub-GHz (`rtl_power`/`rtl_433`) |
| **KrakenSDR** | Direction finding (5 coherent channels) → bearing, triangulation, uncertainty ellipse |
| **HackRF One** | Wideband sweep 1-6000 MHz (`hackrf_sweep`), LTE/5G signalling |
| **USRP / bladeRF / Airspy / LimeSDR** | Wideband sweeps via `SoapySDR` (`soapy_power driver=…`) |

Built-in **LTE/5G** presets: `lte_b20_dl`, `lte_b8_dl`, `lte_b3_dl`, `lte_b1_dl`, `lte_b7_dl`, `lte_b38`, `nr_n78` (3.5 GHz), plus WiFi 2.4/5 GHz, ADS-B 1090 MHz, GNSS L1.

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

### ➕ Optional modules (opt-in, local hardware)

```bash
./install-wideband.sh     # HackRF + SoapySDR + UHD (LTE/5G, wideband Sub-GHz sweeps)
./install-tetra.sh        # tetra-kit (TETRA decoder + voice)
./install-gophertrunk.sh  # GopherTrunk binary (trunked digital radio)
```

The **AI Assistant** requires a local [Ollama](https://ollama.com) (`ollama run mistral`) on `http://localhost:11434`.

📘 Detailed guides: **[INSTALL.md](./INSTALL.md)** (step by step, first scan, troubleshooting) · **[DOCKER.md](./DOCKER.md)** (USB passthrough, DVB blacklist, Docker troubleshooting).

### 🔄 Updating

```bash
git pull && ./update.sh    # fast: Docker cache is kept
./update.sh --full         # full rebuild (recompiles gr-gsm)
```

The **version badge** in the top-right corner must read `v2.9.0` in grey. If it turns **red "MAJ requise"**, your frontend bundle is stale → `./update.sh` then `Ctrl+Shift+R`.

---

## 🧱 Tech stack

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query · Framer Motion *(tactical dark theme)*
- **Backend** — 🐍 FastAPI · Motor (async MongoDB) · real-time GSMTAP UDP ingestion · reportlab (reports) · cryptography (EAP/HMAC)
- **Database** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm · KrakenSDR (`krakensdr_doa`) · HackRF/SoapySDR/UHD · tetra-kit · GopherTrunk · GSMTAP / PCAP
- **AI** — 🧠 Local Ollama (`mistral`), no data leaves the machine

### 📁 Repository layout

```
backend/   FastAPI
  capture.py        real-time GSMTAP ingestion       si_decoder.py   SI1-SI4 + paging
  sweeper.py        ARFCN sweep                      sdcch.py        SDCCH → A5 capture
  cipher_history.py A5 timeline/downgrade            grgsm_apps.py   UDP 4729 port workaround
  kraken.py         KrakenSDR direction finding      sigint_scan.py  SIGINT / RF Map
  tmsi_mapper.py    MSISDN→TMSI mapper + target       eap_tmsi.py     EAP-SIM/AKA decoder
  imsi_catcher.py   IMSI/TMSI (95M730c port)         paging.py       paging-flood detector
  rf_surveillance.py TSCM counter-surveillance        rf_detector.py  RF detector + 692-protocol DB
  sdr_backends.py   wideband SDR (LTE/5G)            tetra.py        TETRA decoder (tetra-kit)
  gophertrunk.py    trunked radio bridge             multirx.py      multi-receiver
  station.py        24/7 monitoring + webhook        ai_assistant.py AI assistant (Ollama)
  report.py         signed PDF/CSV report            iq_capture.py   IQ .cfile recording
  diagnostics.py    radio diagnostics                xtrix.py        S XTRIX S connector
frontend/  React · pages/ (31 modules) · components/ (MapView, SweepAuto, SdcchCapture…)
docker-compose.yml · docker-up.sh · update.sh · install.sh · run_local.sh
install-wideband.sh · install-tetra.sh · install-gophertrunk.sh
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

## 🙏 Open-source ports & inspirations

This platform embeds faithful ports of, or bridges to, several community SDR/SIGINT projects:

- **[gr-gsm](https://github.com/ptrkrysik/gr-gsm)** / **libosmocore** — GSM demodulation & SI formulas
- **[95M730c](https://github.com/TheEyeOfCyber/95M730c)** — IMSI/TMSI extraction (native port, no pyshark)
- **[RF-Protocol-Database](https://github.com/Ringmast4r/RF-Protocol-Database)** — 692 Sub-GHz protocol database
- **[tetra-kit](https://gitlab.com/larryth/tetra-kit)** — TETRA decoder
- **[GopherTrunk](https://github.com/MattCheramie/GopherTrunk)** — trunked digital radio scanner
- **tmsi_decoder** (acom-networks) · **tmsi-sniffer** (axilirator) — TMSI decoder/mapper
- **rf_surveillance** (sec0ps) — TSCM counter-surveillance
- **[KrakenSDR](https://github.com/krakenrf)** — multi-channel direction finding

---

## 🛡️ Security

- 🚫 **Anti-SSRF**: outbound URLs (S XTRIX connector, webhooks) are validated — internal/metadata targets blocked
- 🔐 **Secrets encrypted at rest** (Fernet)
- 🧾 **Signed reports** (SHA-256 + HMAC) — deterministic, verifiable chain of custody
- 🧩 **Hardened CORS**
- 🔒 **Hardware lock**: only one process at a time on the dongle (scan / sweep / SDCCH / TETRA / IQ / multi-RX / RF), released automatically when a session stops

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
