"""Advanced PASSIVE GSM broadcast decoder / transcriber.

STRICTLY DEFENSIVE / LEGAL SCOPE: this module only interprets metadata that is
openly broadcast on the GSM control channels (BCCH/CCCH) — System Information
messages carrying network/cell identifiers and cell-selection parameters. It does
NOT and MUST NOT perform any ciphering/deciphering (A5), nor decode any user-plane
traffic (voice, SMS, data) or paging content of specific subscribers.

It provides:
  - GSMTAP header dissection (like Wireshark's gsmtap dissector)
  - GSM 04.08 RR System Information Type 3 byte-level decode (LAI, Cell Identity)
  - Deterministic reconstruction of the broadcast SI parameter set for a cell
    (Control Channel Description, RACH Control, Cell Selection, Cell Options,
     GPRS indicator, BA neighbour ARFCN list) -> a full "transcription" tree.
"""
import struct

from si_decoder import decode_si_body, decode_dcch

# ---- Static reference tables (all public GSM broadcast semantics) ----
GSMTAP_TYPES = {0x01: "UM (Air/Uu)", 0x02: "ABIS", 0x03: "UM_BURST", 0x04: "SIM",
                0x05: "TETRA_I1", 0x07: "WMX_BURST", 0x08: "GB_LLC", 0x09: "GB_SNDCP"}
GSMTAP_CHANNELS = {0x00: "UNKNOWN", 0x01: "BCCH", 0x02: "CCCH", 0x03: "RACH",
                   0x04: "AGCH", 0x05: "PCH", 0x06: "SDCCH", 0x07: "SDCCH/4",
                   0x08: "SDCCH/8", 0x09: "TCH/F", 0x0a: "TCH/H", 0x0b: "PACCH"}
SI_MSG_TYPES = {0x19: "System Information Type 1", 0x1a: "System Information Type 2",
                0x1b: "System Information Type 3", 0x1c: "System Information Type 4",
                0x1d: "System Information Type 5", 0x1e: "System Information Type 6",
                0x02: "System Information Type 2bis", 0x03: "System Information Type 2ter",
                0x21: "Paging Request Type 1", 0x22: "Paging Request Type 2",
                0x24: "Paging Request Type 3"}


_DL_GRIDS = (  # (arfcn_min, arfcn_max, f0_mhz, arfcn_base) — downlink, 3GPP TS 45.005
    (0, 124, 935.0, 0),       # P-GSM900 (+ ARFCN 0 of E-GSM)
    (955, 1023, 935.0, 1024),  # E-GSM / R-GSM extension
    (128, 251, 869.2, 128),    # GSM850
    (512, 885, 1805.2, 512),   # DCS1800
)


def arfcn_from_freq_dl(freq_mhz, tol_khz: float = 100.0):
    """Nearest downlink ARFCN for a frequency, or None if off every GSM grid."""
    try:
        f = float(freq_mhz)
    except (TypeError, ValueError):
        return None
    best = None
    for lo, hi, f0, base in _DL_GRIDS:
        n = int(round((f - f0) / 0.2)) + base
        if not lo <= n <= hi:
            continue
        off = abs(arfcn_freq_dl(n) - f) * 1000.0
        if off <= tol_khz and (best is None or off < best[1]):
            best = (n, off)
    if best is None:
        return None
    return {"arfcn": best[0], "freq_mhz": arfcn_freq_dl(best[0]),
            "band": arfcn_band(best[0]), "offset_khz": round(best[1], 1)}


def arfcn_band(arfcn: int) -> str:
    if 1 <= arfcn <= 124:
        return "P-GSM900"
    if 975 <= arfcn <= 1023 or arfcn == 0:
        return "E-GSM900"
    if 955 <= arfcn <= 974:
        return "R-GSM900"
    if 512 <= arfcn <= 885:
        return "DCS1800"
    if 128 <= arfcn <= 251:
        return "GSM850"
    return "GSM900"


def arfcn_freq_dl(arfcn: int) -> float:
    if 1 <= arfcn <= 124:
        return round(935.0 + 0.2 * arfcn, 4)
    if 512 <= arfcn <= 885:
        return round(1805.2 + 0.2 * (arfcn - 512), 4)
    if 128 <= arfcn <= 251:
        return round(869.2 + 0.2 * (arfcn - 128), 4)
    if 955 <= arfcn <= 1023:  # E-GSM / R-GSM extension band (3GPP TS 45.005)
        return round(935.0 + 0.2 * (arfcn - 1024), 4)
    return round(935.0 + 0.2 * arfcn, 4)


# E-UTRA (LTE) downlink EARFCN table: (earfcn_low, earfcn_high, f_dl_low_mhz, n_offs_dl)
_LTE_DL_BANDS = [
    (0, 599, 2110.0, 0), (600, 1199, 1930.0, 600), (1200, 1949, 1805.0, 1200),
    (1950, 2399, 2110.0, 1950), (2400, 2649, 869.0, 2400), (2650, 2749, 875.0, 2650),
    (2750, 3449, 2620.0, 2750), (3450, 3799, 925.0, 3450), (3800, 4149, 1844.9, 3800),
    (4150, 4749, 2110.0, 4150), (4750, 4999, 1475.9, 4750), (5010, 5179, 729.0, 5010),
    (5180, 5279, 746.0, 5180), (5280, 5379, 758.0, 5280), (5730, 5849, 734.0, 5730),
    (5850, 5999, 860.0, 5850), (6000, 6149, 875.0, 6000), (6150, 6449, 791.0, 6150),
    (6450, 6599, 758.0, 6450), (6600, 7399, 1495.9, 6600), (7500, 7699, 3510.0, 7500),
    (8040, 8689, 1930.0, 8040), (8690, 9039, 859.0, 8690), (9040, 9209, 852.0, 9040),
    (9210, 9659, 758.0, 9210), (9660, 9769, 462.5, 9660), (9770, 9869, 463.0, 9770),
    (36000, 36199, 1900.0, 36000), (37750, 38249, 2570.0, 37750),
    (38250, 38649, 1930.0, 38250), (38650, 39649, 2300.0, 38650),
    (39650, 41589, 2496.0, 39650), (41590, 43589, 3400.0, 41590),
    (43590, 45589, 3600.0, 43590),
]


def earfcn_freq_dl(earfcn: int) -> float:
    """LTE downlink centre frequency (MHz) from an E-UTRA DL EARFCN."""
    for lo, hi, f_low, n_offs in _LTE_DL_BANDS:
        if lo <= earfcn <= hi:
            return round(f_low + 0.1 * (earfcn - n_offs), 4)
    return 0.0


def uarfcn_freq_dl(uarfcn: int) -> float:
    """UMTS/WCDMA downlink frequency (MHz): F = UARFCN / 5."""
    return round(uarfcn / 5.0, 4) if uarfcn else 0.0


def nrarfcn_freq(nrarfcn: int) -> float:
    """5G NR frequency (MHz) from the global NR-ARFCN raster (3GPP TS 38.104)."""
    n = nrarfcn
    if n is None or n < 0:
        return 0.0
    if n <= 599999:
        return round(0.005 * n, 4)                       # 5 kHz step
    if n <= 2016666:
        return round(3000.0 + 0.015 * (n - 600000), 4)   # 15 kHz step
    if n <= 3279165:
        return round(24250.08 + 0.06 * (n - 2016667), 4)  # 60 kHz step
    return 0.0


def freq_for_channel(tech, chan) -> float:
    """Best-effort centre frequency (MHz) for a channel number given the radio tech."""
    if chan is None:
        return 0.0
    t = str(tech or "").upper()
    if "5G" in t or "NR" in t:
        return nrarfcn_freq(chan)
    if "4G" in t or "LTE" in t:
        return earfcn_freq_dl(chan)
    if "3G" in t or "UMTS" in t or "WCDMA" in t or "HSPA" in t:
        return uarfcn_freq_dl(chan)
    return arfcn_freq_dl(chan)  # 2G / GSM default


def arfcn_freq_ul(arfcn: int) -> float:
    dl = arfcn_freq_dl(arfcn)
    band = arfcn_band(arfcn)
    offset = 95.0 if band == "DCS1800" else (45.0 if band == "GSM850" else 45.0)
    return round(dl - offset, 4)


def frame_number_parts(fn: int) -> dict:
    return {"FN": fn, "T1": fn // 1326, "T2": fn % 26, "T3": fn % 51,
            "superframe_hyperframe": f"{fn // 1326}:{fn % 26}:{fn % 51}"}


# ---------------- GSMTAP header decode ----------------
def decode_gsmtap(data: bytes) -> dict:
    if len(data) < 16:
        raise ValueError("Trame trop courte pour un en-tête GSMTAP (min 16 octets)")
    (ver, hdr_len, gtype, tslot, arfcn_field, signal, snr, fn,
     sub_type, ant, sub_slot, res) = struct.unpack(">BBBBHbbIBBBB", data[:16])
    arfcn = arfcn_field & 0x3FFF
    uplink = bool(arfcn_field & 0x4000)
    pcs = bool(arfcn_field & 0x8000)
    payload = data[16:]
    out = {
        "version": ver,
        "header_len_words": hdr_len,
        "type": GSMTAP_TYPES.get(gtype, f"0x{gtype:02x}"),
        "type_code": gtype,
        "timeslot": tslot,
        "arfcn": arfcn,
        "arfcn_uplink": uplink,
        "arfcn_pcs": pcs,
        "band": arfcn_band(arfcn),
        "freq_dl_mhz": arfcn_freq_dl(arfcn),
        "freq_ul_mhz": arfcn_freq_ul(arfcn),
        "signal_dbm": signal,
        "snr_db": snr,
        "frame_number": frame_number_parts(fn),
        "channel_type": GSMTAP_CHANNELS.get(sub_type, f"0x{sub_type:02x}"),
        "channel_code": sub_type,
        "antenna": ant,
        "sub_slot": sub_slot,
        "payload_hex": payload.hex(),
        "payload_len": len(payload),
    }
    if payload:
        try:
            if (sub_type & 0x7F) in (0x06, 0x07, 0x08):
                out["l3"] = decode_dcch_l3(payload)
            else:
                out["l3"] = decode_si_l3(payload)
        except Exception as e:
            out["l3_error"] = str(e)
    return out


# ---------------- GSM 04.08 RR Layer 3 SI decode ----------------
def _decode_lai(o: bytes) -> dict:
    mcc1, mcc2, mcc3 = o[0] & 0xF, o[0] >> 4, o[1] & 0xF
    mnc3 = o[1] >> 4
    mnc1, mnc2 = o[2] & 0xF, o[2] >> 4
    mcc = mcc1 * 100 + mcc2 * 10 + mcc3
    if mnc3 == 0xF:
        mnc = mnc1 * 10 + mnc2
        mnc_str = f"{mnc:02d}"
    else:
        mnc = mnc1 * 100 + mnc2 * 10 + mnc3
        mnc_str = f"{mnc:03d}"
    lac = (o[3] << 8) | o[4]
    return {"mcc": mcc, "mnc": mnc, "mnc_str": mnc_str, "lac": lac,
            "plmn": f"{mcc:03d}-{mnc_str}"}


def decode_si_l3(payload: bytes) -> dict:
    """Decode the Layer-3 header + the full SI body (real bits only)."""
    if len(payload) < 3:
        raise ValueError("Payload L3 trop court")
    pseudo_len = payload[0] >> 2
    pd = payload[1] & 0x0F
    msg_type = payload[2]
    res = {"pseudo_length": pseudo_len, "protocol_discriminator": pd,
           "protocol": "RR (Radio Resources)" if pd == 0x06 else f"PD 0x{pd:02x}",
           "message_type": SI_MSG_TYPES.get(msg_type, f"0x{msg_type:02x}"),
           "message_type_code": msg_type}
    res.update(decode_si_body(msg_type, payload[3:]))
    return res


def decode_dcch_l3(payload: bytes) -> dict:
    """Dedicated channel (SDCCH/SACCH) RR decode — Cipher Mode Command only."""
    d = decode_dcch(payload)
    d.setdefault("message_type", f"0x{d.get('message_type_code', 0):02x}")
    return d


# ---------------- Observed broadcast parameter set ----------------
def real_broadcast(neighbors=None, ciphering=None, cro=None, si=None) -> dict:
    """Broadcast metadata built ONLY from observed/real values (no synthesis).

    `si` carries the Information Elements actually decoded from real SI 1/2/3/4
    frames. Fields that were not observed stay None / empty so the threat engine
    never fabricates SI data for a real cell.
    """
    si = si or {}
    ba = []
    seen = set()
    for a in (neighbors or []):
        try:
            a = int(a)
        except (TypeError, ValueError):
            continue
        if a in seen:
            continue
        seen.add(a)
        ba.append({"arfcn": a, "band": arfcn_band(a), "freq_dl_mhz": arfcn_freq_dl(a)})

    co = dict(si.get("cell_options_bcch") or {})
    co["ciphering"] = ciphering
    cs = dict(si.get("cell_selection_parameters") or {})
    if cro is not None:
        cs["cell_reselect_offset_db"] = cro
    cs.setdefault("cell_reselect_offset_db", None)

    out = {
        "observed_only": True,
        "cell_options_bcch": co,
        "cell_selection_parameters": cs,
        "ba_list_neighbours": ba,
    }
    if si.get("neighbour_format"):
        out["ba_list_format"] = si["neighbour_format"]
    for k in ("control_channel_description", "rach_control_parameters",
              "gprs_indicator", "si_seen"):
        if si.get(k):
            out[k] = si[k]
    return out


def transcribe_cell(cell: dict) -> dict:
    """Return a Wireshark-like decode tree for one cell's OBSERVED broadcast set.

    Only real values are shown: parameters that were never captured appear as
    "non observé". No synthetic GSMTAP frame is generated, so no frame number,
    timeslot or signal level is ever invented.
    """
    ck = cell["cell_key"]
    bp = cell.get("broadcast") or {}
    arfcn = cell.get("arfcn") or 0
    cc = bp.get("control_channel_description") or {}
    co = bp.get("cell_options_bcch") or {}
    cs = bp.get("cell_selection_parameters") or {}
    rc = bp.get("rach_control_parameters") or {}
    gp = bp.get("gprs_indicator") or {}
    si_seen = bp.get("si_seen") or []
    NA = "non observé"

    def f(d, k, fmt=None):
        if k not in d or d[k] is None:
            return NA
        return fmt(d[k]) if fmt else d[k]

    def dbm(v):
        return f"{v} dBm" if v is not None else NA

    yn = lambda x: "Oui" if x else "Non"

    si3_fields = [
        ["Protocole", "RR (Radio Resources)"],
        ["SI réellement capturées", ", ".join(si_seen) if si_seen else NA],
        ["Source des paramètres",
         "Trames SI décodées en direct (GSMTAP)" if si_seen
         else "Aucune trame SI capturée pour cette cellule (scan grgsm_scanner / S XTRIX S)"],
    ]

    sections = [
        {"title": "Mesures radio observées", "badge": arfcn_band(arfcn), "fields": [
            ["ARFCN", f"{arfcn} ({arfcn_band(arfcn)})"],
            ["Fréquence DL", f"{cell.get('frequency_mhz') or arfcn_freq_dl(arfcn)} MHz"],
            ["Fréquence UL", f"{arfcn_freq_ul(arfcn)} MHz"],
            ["Niveau moyen mesuré", dbm(cell.get("avg_power"))],
            ["Niveau max mesuré", dbm(cell.get("max_power"))],
            ["Niveau min mesuré", dbm(cell.get("min_power"))],
            ["Observations", cell.get("observation_count", 0)],
            ["Première détection", cell.get("first_seen", NA)],
            ["Dernière détection", cell.get("last_seen", NA)],
        ]},
        {"title": "GSM RR — System Information", "badge": "BCCH", "fields": si3_fields},
        {"title": "Cell Identity (CI)", "badge": None, "fields": [
            ["Cell ID", cell["cell_id"]],
        ]},
        {"title": "Location Area Identification (LAI)", "badge": cell.get("operator", ""), "fields": [
            ["MCC", cell["mcc"]],
            ["MNC", cell["mnc"]],
            ["PLMN", f"{cell['mcc']}-{cell['mnc']}"],
            ["LAC", cell["lac"]],
            ["Opérateur", cell.get("operator", "—")],
        ]},
        {"title": "Control Channel Description", "badge": cc.get("ccch_conf_label", NA), "fields": [
            ["ATT (attach)", f(cc, "att_allowed", yn)],
            ["BS_AG_BLKS_RES", f(cc, "bs_ag_blks_res")],
            ["CCCH_CONF", f"{cc['ccch_conf']} — {cc['ccch_conf_label']}" if "ccch_conf" in cc else NA],
            ["BS_PA_MFRMS", f(cc, "bs_pa_mfrms")],
            ["T3212 (périodic. LU)", (f"{cc['t3212_min']} min" if cc.get("t3212_min") else ("désactivé" if "t3212_min" in cc else NA))],
        ]},
        {"title": "Cell Options (BCCH)", "badge": co.get("ciphering") or NA, "fields": [
            ["Power Control", f(co, "power_control_indicator", yn)],
            ["DTX", f(co, "dtx")],
            ["Radio Link Timeout", f(co, "radio_link_timeout")],
            ["Chiffrement annoncé", co.get("ciphering") or NA],
        ]},
        {"title": "Cell Selection Parameters", "badge": None, "fields": [
            ["Cell Reselect Hysteresis", f(cs, "cell_reselect_hysteresis_db", lambda x: f"{x} dB")],
            ["Cell Reselect Offset (CRO)", (f"{cs['cell_reselect_offset_db']} dB" if cs.get("cell_reselect_offset_db") is not None else NA)],
            ["MS_TXPWR_MAX_CCH", (f"{cs['ms_txpwr_max_cch_dbm']} dBm" if cs.get("ms_txpwr_max_cch_dbm") is not None
                                  else f(cs, "ms_txpwr_max_cch", lambda x: f"niveau {x}"))],
            ["RXLEV_ACCESS_MIN", f(cs, "rxlev_access_min_dbm", lambda x: f"{x} dBm")],
            ["ACS", f(cs, "acs", yn)],
            ["NECI", f(cs, "neci", yn)],
        ]},
        {"title": "RACH Control Parameters", "badge": (yn(rc.get("cell_barred")) if "cell_barred" in rc else NA), "fields": [
            ["Max Retrans", f(rc, "max_retrans")],
            ["TX-integer", f(rc, "tx_integer")],
            ["Cell Barred", f(rc, "cell_barred", yn)],
            ["Appels d'urgence", f(rc, "emergency_call_allowed", lambda x: "Autorisés" if x else "Interdits")],
            ["Classes d'accès barrées", (rc["access_control_classes_barred"] or "aucune") if "access_control_classes_barred" in rc else NA],
        ]},
        {"title": "GPRS Indicator", "badge": ("GPRS" if gp.get("supported") else "—"), "fields": [
            ["Supporté", f(gp, "supported", yn)],
            ["RA Colour", f(gp, "ra_colour")],
            ["SI13 Position", f(gp, "si13_position")],
        ]},
        {"title": f"Voisinage — BA list ({len(bp.get('ba_list_neighbours', []))} ARFCN)", "badge": None,
         "fields": [[f"ARFCN {n['arfcn']}", f"{n['freq_dl_mhz']} MHz · {n['band']}"]
                    for n in bp.get("ba_list_neighbours", [])]},
    ]
    return {"cell_key": ck, "gsmtap_hex": None, "sections": sections,
            "si_seen": si_seen}


def transcript_line(obs: dict) -> dict:
    """Compact decoded line for a chronological transcript stream (real fields only)."""
    arfcn = obs.get("arfcn", 0)
    raw = obs.get("raw") or ""
    channel, message = None, None
    if raw.startswith("GSMTAP "):
        parts = [p.strip() for p in raw[7:].split("·")]
        channel = parts[0] if parts else None
        message = parts[1] if len(parts) > 1 else None
    elif raw.startswith("XTRIX"):
        channel, message = "S XTRIX S", "cellule signalée"
    pw = obs.get("power_dbm")
    return {
        "timestamp": obs.get("timestamp"),
        "arfcn": arfcn,
        "band": arfcn_band(arfcn),
        "freq_dl_mhz": arfcn_freq_dl(arfcn),
        "channel": channel or "—",
        "message": message or "—",
        "cell_key": obs.get("cell_key", ""),
        "operator": obs.get("operator", ""),
        "summary": (f"{message or 'observation'} {channel or ''} ARFCN {arfcn} · "
                    f"CID {obs.get('cell_id')} · LAC {obs.get('lac')} · "
                    f"PLMN {obs.get('mcc')}-{obs.get('mnc')} · "
                    f"{f'{pw} dBm' if pw is not None else 'niveau non observé'}").replace("  ", " "),
    }


def cell_transcript_text(cell: dict) -> str:
    t = transcribe_cell(cell)
    lines = [f"# Transcription broadcast passive — cellule {cell['cell_key']}",
             f"# Opérateur: {cell.get('operator','')}  ARFCN: {cell['arfcn']}",
             "# NOTE: métadonnées de diffusion (BCCH) réellement observées uniquement —",
             "#       aucun trafic usager, aucune valeur reconstituée.",
             ""]
    for s in t["sections"]:
        lines.append(f"[{s['title']}]" + (f"  <{s['badge']}>" if s.get("badge") else ""))
        for k, v in s["fields"]:
            lines.append(f"    {k:<28}: {v}")
        lines.append("")
    return "\n".join(lines)
