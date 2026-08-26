"""Wideband SDR backend abstraction — extend sweeps beyond RTL-SDR.

Picks the right spectrum-sweep tool per device so scans cover LTE/5G bands the
RTL-SDR (24–1766 MHz) can't reach:
  * rtl-sdr  → rtl_power     (24–1766 MHz)
  * hackrf   → hackrf_sweep  (1–6000 MHz)
  * usrp/bladerf/airspy/lime → soapy_power (driver=…) up to the device limit
All three emit rtl_power-compatible CSV, so the existing parser is reused.
Tools are gated: absent in the cloud → the caller returns a clean 400.
"""
import shutil

BACKENDS = {
    "rtl-sdr":  {"label": "RTL-SDR",    "tool": "rtl_power",    "lo": 24.0, "hi": 1766.0, "soapy": None},
    "hackrf":   {"label": "HackRF",     "tool": "hackrf_sweep", "lo": 1.0,  "hi": 6000.0, "soapy": None},
    "usrp":     {"label": "USRP (UHD)", "tool": "soapy_power",  "lo": 1.0,  "hi": 6000.0, "soapy": "driver=uhd"},
    "bladerf":  {"label": "bladeRF",    "tool": "soapy_power",  "lo": 47.0, "hi": 6000.0, "soapy": "driver=bladerf"},
    "airspy":   {"label": "Airspy",     "tool": "soapy_power",  "lo": 24.0, "hi": 1800.0, "soapy": "driver=airspy"},
    "lime":     {"label": "LimeSDR",    "tool": "soapy_power",  "lo": 1.0,  "hi": 3800.0, "soapy": "driver=lime"},
}

# LTE / 5G / cellular band presets (MHz) — reachable with HackRF/USRP/bladeRF.
WIDE_BANDS = {
    "lte_b20_dl": (791.0, 821.0, "LTE B20 800 DL (EU)"),
    "lte_b8_dl":  (925.0, 960.0, "LTE B8 900 DL"),
    "lte_b3_dl":  (1805.0, 1880.0, "LTE B3 1800 DL"),
    "lte_b1_dl":  (2110.0, 2170.0, "LTE B1 2100 DL"),
    "lte_b7_dl":  (2620.0, 2690.0, "LTE B7 2600 DL"),
    "lte_b38":    (2570.0, 2620.0, "LTE B38 TDD 2600"),
    "nr_n78":     (3300.0, 3800.0, "5G NR n78 3.5 GHz"),
    "wifi_24":    (2400.0, 2483.5, "WiFi 2.4 GHz / BLE"),
    "wifi_5":     (5150.0, 5875.0, "WiFi 5 GHz"),
    "adsb_1090":  (1085.0, 1095.0, "ADS-B 1090"),
    "gnss_l1":    (1560.0, 1610.0, "GNSS L1"),
}


def detect_backends():
    out = []
    for k, v in BACKENDS.items():
        out.append({"id": k, "label": v["label"], "tool": v["tool"],
                    "lo_mhz": v["lo"], "hi_mhz": v["hi"],
                    "available": bool(shutil.which(v["tool"]))})
    return {"backends": out,
            "wide_bands": {k: {"lo": a, "hi": b, "label": c}
                           for k, (a, b, c) in WIDE_BANDS.items()}}


def backend(device):
    if device not in BACKENDS:
        raise ValueError(f"SDR inconnu : {device}")
    return BACKENDS[device]


def tool_available(device):
    return bool(shutil.which(BACKENDS[device]["tool"])) if device in BACKENDS else False


def build_sweep_cmd(device, lo_mhz, hi_mhz, bin_khz, gain, out_path):
    """Return the command list for a one-shot sweep writing rtl_power-style CSV."""
    b = backend(device)
    tool = b["tool"]
    lo_hz = int(lo_mhz * 1e6); hi_hz = int(hi_mhz * 1e6); bin_hz = int(bin_khz * 1e3)
    if tool == "rtl_power":
        cmd = ["rtl_power", "-f", f"{lo_hz}:{hi_hz}:{bin_hz}", "-i", "1", "-1", out_path]
        if gain and str(gain).lower() != "auto":
            cmd += ["-g", str(gain)]
        return cmd
    if tool == "hackrf_sweep":
        cmd = ["hackrf_sweep", "-f", f"{int(lo_mhz)}:{int(hi_mhz)}",
               "-w", str(bin_hz), "-1", "-r", out_path]
        if gain and str(gain).lower() != "auto":
            cmd += ["-g", str(gain)]
        return cmd
    if tool == "soapy_power":
        cmd = ["soapy_power", "-f", f"{lo_hz}:{hi_hz}", "-b", str(bin_hz),
               "-O", out_path, "-F", "rtl_power", "-T", "1", "-q"]
        if b.get("soapy"):
            cmd += ["-d", b["soapy"]]
        if gain and str(gain).lower() != "auto":
            cmd += ["-g", str(gain)]
        return cmd
    raise ValueError(f"outil de balayage non supporté : {tool}")
