<div align="center">

<img src="https://static.prod-images.emergentagent.com/jobs/884e4df3-264f-4c92-9d9f-2752ab90e1a3/images/7743b1740719e8b9a110727c55b88ce5246818fd691b863232e14d1bfdf62e5a.jpeg" alt="SDR Passive Recon" width="100%" />

# 📡 SDR Passive Recon

### Passive radio-cell mapping & analysis · Rogue BTS / IMSI-catcher detector

*100% passive · 100% legal · 0 simulated data — real signals only*

![Passive](https://img.shields.io/badge/mode-100%25%20passive-2ea44f?style=flat-square)
![Legal](https://img.shields.io/badge/use-legal%20only-blue?style=flat-square)
![Stack](https://img.shields.io/badge/stack-React%20%C2%B7%20FastAPI%20%C2%B7%20MongoDB-8957e5?style=flat-square)
![Real Data](https://img.shields.io/badge/data-real%20only-orange?style=flat-square)
![Security](https://img.shields.io/badge/security-hardened-brightgreen?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-yellow?style=flat-square)

[🇫🇷 Français](./README.md) · 🇬🇧 English

</div>

---

## 🛰️ What is it?

**SDR Passive Recon** is a local app that *passively* listens to the radio cells around you (GSM/3G/4G/5G), **maps them in real time**, and spots **fake base stations** (Rogue BTS / IMSI-catchers) with a threat-scoring engine — built 100% from the BTS **you** detect during your own scans (RTL-SDR / S XTRIX), with no external database. 🇫🇷

> 🔒 **Strictly passive & legal**: no transmission, no interception of content, no interference. It only observes what the network broadcasts publicly.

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

## ✨ Features

| | Feature | Description |
|---|---|---|
| 🗺️ | **Interactive map** | Cells colored by operator, threat flags, real-time GPS position |
| 🚨 | **Rogue BTS detector** | Threat scoring (Critical → Low) with detailed indicators (A5/0 encryption, signal, LAC, neighbours, forced reselection…) |
| ⚙️ | **Threshold tuning** | Panel to adjust indicator **weights** and **thresholds** (levels, strong-signal dBm, CRO, distances) to your field — persisted |
| 🔥 | **Heatmap** | IMSI-catcher detection hotspots aggregated **over time** |
| 🔗 | **Advanced correlation** | Cross-session persistence · **mobile** IMSI-catcher · global campaign view |
| ⏱️ | **Time replay** | Time slider (play/pause · ×1/×2/×4) replaying the **appearance of detections** + activity histogram |
| 🛰️ | **Community base** | All cells **merged** (multi-session) with a **reliability score** · 100% crowdsourced, no government database |
| 📶 | **Spectrum view** | Rendering of detected frequencies (2G/3G/4G/5G, EARFCN/UARFCN/NR-ARFCN math) |
| 🦈 | **Wireshark export** | Live **GSMTAP** stream + replayable **PCAP** files |
| 🧬 | **GSM transcription** | Detailed frame decoding (Wireshark-style tree) |
| 🔔 | **Threat alerts** | **Audible + visual** alarm the moment a critical Rogue BTS is detected |
| ⚡ | **Real-time sync** | Continuous, persistent import from the **S XTRIX S** app |

---

## 🔌 Data sources (no simulation)

| Source | Cloud ☁️ | Local 💻 | Requirements |
|---|:---:|:---:|---|
| 📱 **S XTRIX S** (real cells from your phone) | ✅ | ✅ | Connected S XTRIX account |
| 🛜 **USB RTL-SDR** (`grgsm_scanner`) | ❌ | ✅ | Ubuntu + `rtl-sdr` + `gr-gsm` |
| 📁 **Capture import** (gr-gsm / PCAP) | ✅ | ✅ | A file to import |

> 💡 Zero fake data: the simulation generator has been fully removed. What you see is real.

---

## 🧱 Tech stack

- **Frontend** — ⚛️ React 19 · TailwindCSS · shadcn/ui · Leaflet · React Query *(tactical dark theme)*
- **Backend** — 🐍 FastAPI · Motor (async MongoDB)
- **Database** — 🍃 MongoDB
- **Radio** — 📡 RTL-SDR + gr-gsm (`grgsm_scanner`, `grgsm_livemon`) · GSMTAP/PCAP

---

## 🛡️ Security

- 🚫 **Anti-SSRF**: outbound URLs (S XTRIX connector) are validated — internal/private targets blocked
- 🔐 **Secrets encrypted at rest** (Fernet)
- 📡 **UDP egress restricted** to loopback / private LAN for the live stream
- 🧩 **Hardened CORS**

> ⚠️ **Single-user local tool** with no authentication by design. Add access protection before any public exposure.

---

## 🚀 Quick start (local, with RTL-SDR)

> ⚡ **Easiest:** `chmod +x install.sh && ./install.sh` then `./run_local.sh` — see the full guide **[INSTALL.md](./INSTALL.md)**.

<details><summary>Or step by step 👇</summary>

```bash
# 1) Radio drivers & tools
sudo apt update && sudo apt install rtl-sdr gr-gsm wireshark

# 2) Unblock the dongle (classic gotcha: the DVB TV driver)
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtl.conf
sudo reboot

# 3) Confirm the dongle is detected
rtl_test -t          # -> "Found 1 device(s)"

# 4) Install & run (generates .env files, starts Mongo + backend 8001 + frontend 3000)
./install.sh && ./run_local.sh
```

The **RTL-SDR** badge turns green 🟢 → create a session → **Start** → real scan! 🎯

</details>

### 🐳 Or all-in-Docker (just plug in the USB)

```bash
chmod +x docker-up.sh && ./docker-up.sh   # MongoDB + radio backend + frontend
```

Then open **http://localhost:3000** and plug in the dongle 🔌. Full guide: **[DOCKER.md](./DOCKER.md)** (host-side DVB blacklist, USB passthrough, troubleshooting).

---

## ⚖️ Legal notice

This tool is intended **solely** for authorized passive analysis, for research, defensive security and awareness purposes. Complying with local regulations is the user's responsibility. **No transmission, no interception of communications.**

## 📄 License

Released under the **MIT** license — see [`LICENSE`](./LICENSE).

<div align="center">

---

*Made with ❤️ and lots of radio waves 📻*

</div>
