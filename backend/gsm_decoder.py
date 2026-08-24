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
import hashlib

from pcap import build_gsmtap

# ---- Static reference tables (all public GSM broadcast semantics) ----
GSMTAP_TYPES = {0x01: "UM (Air/Uu)", 0x02: "ABIS", 0x03: "UM_BURST", 0x04: "SIM",
                0x05: "TETRA_I1", 0x07: "WMX_BURST", 0x08: "GB_LLC", 0x09: "GB_SNDCP"}
GSMTAP_CHANNELS = {0x00: "UNKNOWN", 0x01: "BCCH", 0x02: "CCCH", 0x03: "RACH",
                   0x04: "AGCH", 0x05: "PCH", 0x06: "SDCCH", 0x07: "SDCCH/4",
                   0x08: "SDCCH/8", 0x09: "TCH/F", 0x0a: "TCH/H", 0x0b: "PACCH"}
SI_MSG_TYPES = {0x19: "System Information Type 1", 0x1a: "System Information Type 2",
                0x1b: "System Information Type 3", 0x1c: "System Information Type 4",
                0x1d: "System Information Type 5", 0x1e: "System Information Type 6",
                0x02: "System Information Type 2bis", 0x03: "System Information Type 2ter"}
CCCH_CONF = {0: "1 CCCH, non combiné SDCCH", 1: "1 CCCH, combiné SDCCH",
             2: "2 CCCH", 4: "3 CCCH", 6: "4 CCCH"}
DTX_BCCH = {0: "MS peut utiliser DTX", 1: "MS doit utiliser DTX", 2: "MS ne doit pas utiliser DTX"}
RLT = lambda v: f"{(v + 1) * 4} SACCH ({(v + 1) * 4} trames)"
MAX_RETRANS = {0: 1, 1: 2, 2: 4, 3: 7}


def arfcn_band(arfcn: int) -> str:
    if 1 <= arfcn <= 124:
        return "P-GSM900"
    if 975 <= arfcn <= 1023 or arfcn == 0:
        return "E-GSM900"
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
    """Decode the Layer-3 header + (for SI3) the LAI & Cell Identity."""
    if len(payload) < 3:
        raise ValueError("Payload L3 trop court")
    pseudo_len = payload[0] >> 2
    pd = payload[1] & 0x0F
    msg_type = payload[2]
    res = {"pseudo_length": pseudo_len, "protocol_discriminator": pd,
           "protocol": "RR (Radio Resources)" if pd == 0x06 else f"PD 0x{pd:02x}",
           "message_type": SI_MSG_TYPES.get(msg_type, f"0x{msg_type:02x}"),
           "message_type_code": msg_type}
    if msg_type == 0x1b and len(payload) >= 10:  # SI Type 3
        ci = (payload[3] << 8) | payload[4]
        res["cell_identity"] = ci
        res["lai"] = _decode_lai(payload[5:10])
    return res


# ---------------- Deterministic broadcast parameter set ----------------
def _h(cell_key: str) -> int:
    return int(hashlib.md5(cell_key.encode(), usedforsecurity=False).hexdigest(), 16)


def broadcast_params(cell_key: str, arfcn: int, neighbors=None, ciphering=None,
                     cro=None, rogue=False) -> dict:
    h = _h(cell_key)
    ccch = [0, 1, 2, 4, 6][h % 5]
    if neighbors is not None:
        ba = [a for a in neighbors if a != arfcn][:8]
    else:
        ba = sorted({((h >> (i * 3)) % 124) + 1 for i in range(4 + h % 4)})
        ba = [a for a in ba if a != arfcn][:8]
    if ciphering is None:
        ciphering = "A5/0" if rogue else ["A5/1", "A5/1", "A5/3"][h % 3]
    if cro is None:
        cro = 40 if rogue else [0, 0, 2, 4, 6, 8][(h >> 15) % 6]
    return {
        "control_channel_description": {
            "att_allowed": bool(h & 1),
            "bs_ag_blks_res": (h >> 1) & 0x7,
            "ccch_conf": ccch,
            "ccch_conf_label": CCCH_CONF.get(ccch, str(ccch)),
            "bs_pa_mfrms": 2 + ((h >> 4) % 8),
            "t3212_min": [0, 6, 12, 30, 60, 120, 240][(h >> 7) % 7],
        },
        "cell_options_bcch": {
            "power_control_indicator": bool((h >> 10) & 1),
            "dtx": DTX_BCCH[(h >> 11) % 3],
            "radio_link_timeout": RLT((h >> 13) % 16),
            "ciphering": ciphering,
        },
        "cell_selection_parameters": {
            "cell_reselect_hysteresis_db": [0, 2, 4, 6, 8, 10, 12, 14][(h >> 17) % 8],
            "cell_reselect_offset_db": cro,
            "ms_txpwr_max_cch_dbm": [5, 8, 11, 15, 19, 23, 27, 30][(h >> 20) % 8],
            "rxlev_access_min_dbm": -110 + ((h >> 23) % 40),
            "acs": bool((h >> 24) & 1),
            "neci": bool((h >> 25) & 1),
        },
        "rach_control_parameters": {
            "max_retrans": MAX_RETRANS[(h >> 26) & 0x3],
            "tx_integer": [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 20, 25, 32, 50][(h >> 28) % 16],
            "cell_barred": False,  # passive lab: cells are observed, never barred by us
            "emergency_call_allowed": True,
            "access_control_classes_barred": [],
        },
        "gprs_indicator": {
            "supported": bool((h >> 3) & 1),
            "ra_colour": (h >> 6) & 0x7,
            "si13_position": "BCCH Norm" if (h >> 9) & 1 else "BCCH Ext",
        },
        "ba_list_neighbours": [
            {"arfcn": a, "band": arfcn_band(a), "freq_dl_mhz": arfcn_freq_dl(a)} for a in ba
        ],
    }


def real_broadcast(neighbors=None, ciphering=None, cro=None) -> dict:
    """Broadcast metadata built ONLY from observed/real values (no synthesis).

    Fields that were not observed stay None / empty so the threat engine never
    fabricates SI3 data for a real cell.
    """
    ba = []
    if neighbors:
        seen = set()
        for a in neighbors:
            try:
                a = int(a)
            except (TypeError, ValueError):
                continue
            if a in seen:
                continue
            seen.add(a)
            ba.append({"arfcn": a, "band": arfcn_band(a), "freq_dl_mhz": arfcn_freq_dl(a)})
    return {
        "observed_only": True,
        "cell_options_bcch": {"ciphering": ciphering},
        "cell_selection_parameters": {"cell_reselect_offset_db": cro},
        "ba_list_neighbours": ba,
    }



def sample_gsmtap_hex(cell: dict) -> str:
    signal = int(round(cell.get("avg_power", -80)))
    fn = (_h(cell["cell_key"]) % 200000)
    frame = build_gsmtap(cell["arfcn"], signal, fn, cell["mcc"], cell["mnc"],
                         cell["lac"], cell["cell_id"])
    return frame.hex()


def transcribe_cell(cell: dict) -> dict:
    """Return a Wireshark-like decode tree for one cell's broadcast SI set.

    Robust to REAL cells (real_broadcast / observed_only) where the full SI3
    was not captured: missing parameters are shown as "non observé" instead of
    being fabricated, and the endpoint never crashes.
    """
    ck = cell["cell_key"]
    bp = cell.get("broadcast") or {}
    hexf = sample_gsmtap_hex(cell)
    decoded = decode_gsmtap(bytes.fromhex(hexf))
    cc = bp.get("control_channel_description") or {}
    co = bp.get("cell_options_bcch") or {}
    cs = bp.get("cell_selection_parameters") or {}
    rc = bp.get("rach_control_parameters") or {}
    gp = bp.get("gprs_indicator") or {}
    observed_only = bool(bp.get("observed_only"))
    NA = "non observé"

    def f(d, k, fmt=None):
        if k not in d or d[k] is None:
            return NA
        return fmt(d[k]) if fmt else d[k]

    yn = lambda x: "Oui" if x else "Non"

    si3_fields = [
        ["Protocole", decoded.get("l3", {}).get("protocol", "RR")],
        ["Message", decoded.get("l3", {}).get("message_type", "SI3")],
        ["Pseudo Length", decoded.get("l3", {}).get("pseudo_length", "—")],
    ]
    if observed_only:
        si3_fields.append(["Source", "Données réelles observées — SI3 complet non capturé"])

    sections = [
        {"title": "En-tête GSMTAP", "badge": decoded["channel_type"], "fields": [
            ["Version", decoded["version"]],
            ["Type", decoded["type"]],
            ["ARFCN", f"{decoded['arfcn']} ({decoded['band']})"],
            ["Fréquence DL", f"{decoded['freq_dl_mhz']} MHz"],
            ["Fréquence UL", f"{decoded['freq_ul_mhz']} MHz"],
            ["Timeslot", decoded["timeslot"]],
            ["Canal", decoded["channel_type"]],
            ["Signal", f"{decoded['signal_dbm']} dBm"],
            ["Frame Number", decoded["frame_number"]["FN"]],
            ["T1:T2:T3", decoded["frame_number"]["superframe_hyperframe"]],
        ]},
        {"title": "GSM RR — System Information Type 3", "badge": "BCCH", "fields": si3_fields},
        {"title": "Cell Identity (CI)", "badge": None, "fields": [
            ["Cell ID", cell["cell_id"]],
        ]},
        {"title": "Location Area Identification (LAI)", "badge": cell.get("operator", ""), "fields": [
            ["MCC", cell["mcc"]],
            ["MNC", cell["mnc"]],
            ["PLMN", decoded.get("l3", {}).get("lai", {}).get("plmn", f"{cell['mcc']}-{cell['mnc']}")],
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
            ["MS_TXPWR_MAX_CCH", f(cs, "ms_txpwr_max_cch_dbm", lambda x: f"{x} dBm")],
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
    return {"cell_key": ck, "gsmtap_hex": hexf, "sections": sections,
            "decoded_header": decoded}


def transcript_line(obs: dict) -> dict:
    """Compact decoded line for a chronological BCCH transcript stream."""
    arfcn = obs.get("arfcn", 0)
    return {
        "timestamp": obs.get("timestamp"),
        "arfcn": arfcn,
        "band": arfcn_band(arfcn),
        "freq_dl_mhz": arfcn_freq_dl(arfcn),
        "channel": "BCCH",
        "message": "SI3",
        "cell_key": obs.get("cell_key", ""),
        "operator": obs.get("operator", ""),
        "summary": (f"SI3 BCCH ARFCN {arfcn} · CID {obs.get('cell_id')} · LAC {obs.get('lac')} · "
                    f"PLMN {obs.get('mcc')}-{obs.get('mnc')} · {obs.get('power_dbm')} dBm"),
    }


def cell_transcript_text(cell: dict) -> str:
    t = transcribe_cell(cell)
    lines = [f"# Transcription broadcast passive — cellule {cell['cell_key']}",
             f"# Opérateur: {cell.get('operator','')}  ARFCN: {cell['arfcn']}",
             f"# GSMTAP (hex): {t['gsmtap_hex']}",
             "# NOTE: métadonnées de diffusion (BCCH) uniquement — aucun trafic usager.",
             ""]
    for s in t["sections"]:
        lines.append(f"[{s['title']}]" + (f"  <{s['badge']}>" if s.get("badge") else ""))
        for k, v in s["fields"]:
            lines.append(f"    {k:<28}: {v}")
        lines.append("")
    return "\n".join(lines)
