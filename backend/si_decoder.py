"""GSM 04.08 / TS 44.018 System Information decoding (REAL bits only).

Byte/bit-level decoders for the broadcast Information Elements carried by
System Information 1/2/2bis/2ter/3/4 on BCCH, plus the frequency-list formats
(bit map 0, range 1024/512/256/128, variable bit map) used by the Cell Channel
Description (10.5.2.1b) and Neighbour Cell Description (10.5.2.22).

The frequency-list decoding follows the reference implementation of
`gsm48_decode_freq_list()` (libosmocore, GPL) and the field layouts of
`struct gsm48_range_*` — no heuristics, no invented values: anything that is
not present in the bits stays absent.

STRICTLY PASSIVE / BROADCAST ONLY. No ciphering, no user plane.
"""

MAX_RETRANS = {0: 1, 1: 2, 2: 4, 3: 7}
TX_INTEGER = {0: 3, 1: 4, 2: 5, 3: 6, 4: 7, 5: 8, 6: 9, 7: 10,
              8: 11, 9: 12, 10: 14, 11: 16, 12: 20, 13: 25, 14: 32, 15: 50}
CCCH_CONF = {0: "1 CCCH, non combiné", 1: "1 CCCH, combiné SDCCH",
             2: "2 CCCH", 4: "3 CCCH", 6: "4 CCCH"}
DTX_BCCH = {0: "MS peut utiliser DTX", 1: "MS doit utiliser DTX",
            2: "MS ne doit pas utiliser DTX", 3: "MS peut utiliser DTX"}

# W field widths (1-based) per range format — from struct gsm48_range_* layouts.
_W_WIDTHS = {
    1024: [10, 9, 9, 8, 8, 8, 8, 7, 7, 7, 7, 7, 7, 7, 7, 6],
    512: [9, 8, 8, 7, 7, 7, 7, 6, 6, 6, 6, 6, 6, 6, 6, 5, 5],
    256: [8, 7, 7, 6, 6, 6, 6, 5, 5, 5, 5, 5, 5, 5, 5, 4, 4, 4, 4, 4, 4],
    128: [7, 6, 6, 5, 5, 5, 5, 4, 4, 4, 4, 4, 4, 4, 4] + [3] * 13,
}


def smod(n: int, m: int) -> int:
    return ((n - 1) % m) + 1


class _Bits:
    def __init__(self, data: bytes, offset: int = 0):
        self.data = data
        self.pos = offset

    @property
    def left(self) -> int:
        return len(self.data) * 8 - self.pos

    def read(self, n: int):
        if n > self.left:
            return None
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v


def _range_arfcns(w: list, n: int, base: int) -> list:
    """Reconstruct the ARFCN set of a range-encoded list (TS 44.018 Annex J)."""
    out = []
    for j in range(1, len(w)):
        if not w[j]:
            continue
        node, level, v = j, j.bit_length() - 1, w[j]
        while level > 0:
            k = node - (1 << level)
            half = 1 << (level - 1)
            parent = half + (k % half)
            sub = (n >> level) if k < half else 0
            v = smod(w[parent] - sub + v, (n >> (level - 1)) - 1)
            node, level = parent, level - 1
        out.append(v if n == 1024 else (base + v) % 1024)
    return out


def decode_freq_list(cd: bytes, mask: int = 0xce) -> dict:
    """Decode a Cell/Neighbour Channel Description IE into real ARFCNs."""
    if not cd:
        return {"format": None, "arfcns": [], "error": "IE vide"}
    b0 = cd[0]
    if (b0 & 0xc0 & mask) == 0x00:
        if len(cd) < 16:
            return {"format": "bit map 0", "arfcns": [], "error": "IE tronquée"}
        arfcns = [i for i in range(1, 125) if cd[15 - ((i - 1) >> 3)] & (1 << ((i - 1) & 7))]
        return {"format": "bit map 0", "arfcns": sorted(arfcns)}

    if (b0 & 0xc8 & mask) == 0x80:
        bits = _Bits(cd, 5)
        f0 = bits.read(1)
        w = [0] + [bits.read(n) or 0 for n in _W_WIDTHS[1024]]
        arfcns = ([0] if f0 else []) + _range_arfcns(w, 1024, 0)
        return {"format": "range 1024", "arfcns": sorted(set(arfcns))}

    fmt_map = {0x88: 512, 0x8a: 256, 0x8c: 128}
    key = b0 & 0xce & mask
    if key in fmt_map:
        n = fmt_map[key]
        bits = _Bits(cd, 7)
        orig = bits.read(10) or 0
        w = [orig] + [bits.read(x) or 0 for x in _W_WIDTHS[n]]
        arfcns = [orig] + _range_arfcns(w, n, orig)
        return {"format": f"range {n}", "arfcns": sorted(set(arfcns))}

    if key == 0x8e:
        if len(cd) < 3:
            return {"format": "variable bit map", "arfcns": [], "error": "IE tronquée"}
        orig = ((cd[0] & 0x01) << 9) | (cd[1] << 1) | (cd[2] >> 7)
        arfcns = [orig]
        i = 1
        while 2 + (i >> 3) < len(cd):
            if cd[2 + (i >> 3)] & (0x80 >> (i & 7)):
                arfcns.append((orig + i) % 1024)
            i += 1
        return {"format": "variable bit map", "arfcns": sorted(set(arfcns))}

    return {"format": f"inconnu (0x{b0:02x})", "arfcns": []}


# ---------------- Information Elements ----------------
def ctrl_chan_desc(o: bytes) -> dict:
    conf = o[0] & 0x07
    return {
        "ccch_conf": conf, "ccch_conf_label": CCCH_CONF.get(conf, "réservé"),
        "bs_ag_blks_res": (o[0] >> 3) & 0x07,
        "att_allowed": bool((o[0] >> 6) & 1),
        "bs_pa_mfrms": (o[1] & 0x07) + 2,
        "t3212_s": o[2] * 360,
        "t3212_min": o[2] * 6,
    }


def cell_options_bcch(o: int) -> dict:
    rlt = o & 0x0F
    dtx = (o >> 4) & 0x03
    return {"radio_link_timeout": f"{(rlt + 1) * 4} SACCH", "dtx_code": dtx,
            "dtx": DTX_BCCH.get(dtx, str(dtx)),
            "power_control_indicator": bool((o >> 6) & 1)}


def cell_sel_par(o: bytes) -> dict:
    return {
        "cell_reselect_hysteresis_db": ((o[0] >> 5) & 0x07) * 2,
        "ms_txpwr_max_cch": o[0] & 0x1F,
        "rxlev_access_min_dbm": (o[1] & 0x3F) - 110,
        "neci": bool((o[1] >> 6) & 1),
        "acs": bool((o[1] >> 7) & 1),
    }


def rach_control(o: bytes) -> dict:
    barred = [c for c in range(8) if o[2] & (1 << c)]
    barred += [8 + c for c in range(8) if o[1] & (1 << c)]
    return {
        "max_retrans": MAX_RETRANS[(o[0] >> 6) & 0x03],
        "tx_integer": TX_INTEGER[(o[0] >> 2) & 0x0F],
        "cell_barred": bool((o[0] >> 1) & 1),
        "re_not_allowed": bool(o[0] & 1),
        "emergency_call_allowed": not bool(o[1] & 0x04),
        "access_control_classes_barred": sorted(barred),
    }


def _selection_params(bits: _Bits) -> dict:
    cbq = bits.read(1)
    cro = bits.read(6)
    to = bits.read(3)
    pt = bits.read(5)
    if cro is None or pt is None:
        return {}
    return {
        "cbq": bool(cbq),
        "cell_reselect_offset_db": cro * 2,
        "temporary_offset_db": ("infini" if to == 7 else (to or 0) * 10),
        "penalty_time_s": ("réservé" if pt == 31 else 20 * (pt + 1)),
    }


def si3_rest(rest: bytes) -> dict:
    """SI 3 Rest Octets (10.5.2.34): selection params (CRO), GPRS indicator…"""
    bits = _Bits(rest)
    out = {}
    if bits.read(1) == 1:
        out.update(_selection_params(bits))
    if bits.read(1) == 1:
        po = bits.read(2)
        out["power_offset_db"] = (po or 0) * 2
    out["si2ter_indicator"] = bits.read(1) == 1
    out["early_classmark_sending"] = bits.read(1) == 1
    if bits.read(1) == 1:
        out["scheduling_where"] = bits.read(3)
    if bits.read(1) == 1:
        out["gprs"] = {"supported": True, "ra_colour": bits.read(3),
                       "si13_position": "BCCH Ext" if bits.read(1) else "BCCH Norm"}
    else:
        out["gprs"] = {"supported": False}
    return out


def si4_rest(rest: bytes) -> dict:
    bits = _Bits(rest)
    out = {}
    if bits.read(1) == 1:
        out.update(_selection_params(bits))
    if bits.read(1) == 1:
        po = bits.read(3)
        out["power_offset_db"] = (po or 0) * 2
    if bits.read(1) == 1:
        out["gprs"] = {"supported": True, "ra_colour": bits.read(3),
                       "si13_position": "BCCH Ext" if bits.read(1) else "BCCH Norm"}
    return out


def decode_lai(o: bytes) -> dict:
    mcc = (o[0] & 0xF) * 100 + (o[0] >> 4) * 10 + (o[1] & 0xF)
    mnc3 = o[1] >> 4
    if mnc3 == 0xF:
        mnc, mnc_str = (o[2] & 0xF) * 10 + (o[2] >> 4), None
        mnc_str = f"{mnc:02d}"
    else:
        mnc = (o[2] & 0xF) * 100 + (o[2] >> 4) * 10 + mnc3
        mnc_str = f"{mnc:03d}"
    return {"mcc": mcc, "mnc": mnc, "mnc_str": mnc_str,
            "lac": (o[3] << 8) | o[4], "plmn": f"{mcc:03d}-{mnc_str}"}


# ---------------- System Information bodies ----------------
def _mobile_identity(ie: bytes):
    """Decode a Mobile Identity IE value (TS 24.008 §10.5.1.4). Real bits only."""
    if not ie:
        return None
    typ = ie[0] & 0x07
    if typ == 4:                                    # TMSI / P-TMSI
        if len(ie) < 5:
            return None
        return {"type": "tmsi", "value": ie[1:5].hex().upper()}
    if typ in (1, 2, 3):                            # IMSI / IMEI / IMEISV (BCD)
        digits = [ie[0] >> 4]
        for b in ie[1:]:
            digits.append(b & 0x0F)
            digits.append(b >> 4)
        s = "".join(str(d) for d in digits if d <= 9)
        if 5 <= len(s) <= 16:
            return {"type": {1: "imsi", 2: "imei", 3: "imeisv"}[typ], "value": s}
    return None


def _valid_tmsi(hexv: str) -> bool:
    return hexv not in ("00000000", "FFFFFFFF")


def decode_paging(msg_type: int, body: bytes) -> list:
    """Extract Mobile Identities (IMSI/TMSI) from a Paging Request 1/2/3.

    Native, Wireshark-free equivalent of the CCCH parsing behind
    TheEyeOfCyber/95M730c, done on real decoded bits. Only the identities the
    network actually paged are returned — nothing is fabricated.
    """
    ids = []
    if not body:
        return ids
    if msg_type == 0x21:                            # Paging Request Type 1
        if len(body) < 2:
            return ids
        l1 = body[1]
        m1 = _mobile_identity(body[2:2 + l1])
        if m1:
            ids.append(m1)
        rest = body[2 + l1:]
        if len(rest) >= 2 and rest[0] == 0x17:      # Mobile Identity 2 (TLV)
            l2 = rest[1]
            m2 = _mobile_identity(rest[2:2 + l2])
            if m2:
                ids.append(m2)
    elif msg_type == 0x22:                          # Paging Request Type 2
        if len(body) >= 9:
            ids.append({"type": "tmsi", "value": body[1:5].hex().upper()})
            ids.append({"type": "tmsi", "value": body[5:9].hex().upper()})
        rest = body[9:]
        if len(rest) >= 2 and rest[0] == 0x17:      # Mobile Identity 3 (TLV)
            l3 = rest[1]
            m3 = _mobile_identity(rest[2:2 + l3])
            if m3:
                ids.append(m3)
    elif msg_type == 0x24:                          # Paging Request Type 3
        for off in (1, 5, 9, 13):
            if len(body) >= off + 4:
                ids.append({"type": "tmsi", "value": body[off:off + 4].hex().upper()})
    return [i for i in ids if i["type"] != "tmsi" or _valid_tmsi(i["value"])]


def decode_si_body(msg_type: int, body: bytes) -> dict:
    """Decode the body (after pseudo-length/PD/message-type) of an SI message."""
    out = {}
    if msg_type == 0x19 and len(body) >= 19:            # SI 1
        out["cell_channel_description"] = decode_freq_list(body[0:16], 0xce)
        out["rach_control_parameters"] = rach_control(body[16:19])
    elif msg_type == 0x1a and len(body) >= 20:          # SI 2
        out["neighbour_cell_description"] = decode_freq_list(body[0:16], 0xce)
        out["ext_ind"] = bool((body[0] >> 5) & 1)
        out["ba_ind"] = (body[0] >> 4) & 1
        out["ncc_permitted"] = f"0x{body[16]:02x}"
        out["rach_control_parameters"] = rach_control(body[17:20])
    elif msg_type == 0x02 and len(body) >= 19:          # SI 2bis
        out["neighbour_cell_description"] = decode_freq_list(body[0:16], 0xce)
        out["rach_control_parameters"] = rach_control(body[16:19])
    elif msg_type == 0x03 and len(body) >= 16:          # SI 2ter
        out["neighbour_cell_description"] = decode_freq_list(body[0:16], 0x8e)
    elif msg_type == 0x1b and len(body) >= 16:          # SI 3
        out["cell_identity"] = (body[0] << 8) | body[1]
        out["lai"] = decode_lai(body[2:7])
        out["control_channel_description"] = ctrl_chan_desc(body[7:10])
        out["cell_options_bcch"] = cell_options_bcch(body[10])
        out["cell_selection_parameters"] = cell_sel_par(body[11:13])
        out["rach_control_parameters"] = rach_control(body[13:16])
        if len(body) >= 20:
            rest = si3_rest(body[16:20])
            out["cell_selection_parameters"].update(
                {k: v for k, v in rest.items() if k != "gprs"})
            out["gprs_indicator"] = rest.get("gprs", {"supported": False})
    elif msg_type == 0x1c and len(body) >= 10:          # SI 4
        out["lai"] = decode_lai(body[0:5])
        out["cell_selection_parameters"] = cell_sel_par(body[5:7])
        out["rach_control_parameters"] = rach_control(body[7:10])
        tail = body[10:]
        if tail and tail[0] == 0x64:                    # CBCH Channel Description
            tail = tail[4:]
        if tail and tail[0] == 0x72:                    # CBCH Mobile Allocation
            tail = tail[2 + tail[1]:] if len(tail) > 1 else b""
        if tail:
            rest = si4_rest(tail)
            out["cell_selection_parameters"].update(
                {k: v for k, v in rest.items() if k != "gprs"})
            if "gprs" in rest:
                out["gprs_indicator"] = rest["gprs"]
    elif msg_type in (0x21, 0x22, 0x24):                # Paging Request 1/2/3
        mids = decode_paging(msg_type, body)
        if mids:
            out["mobile_identities"] = mids
    return out


# ---------------- Ciphering (DCCH, only when such a frame is captured) ----------------
CIPHER_ALGO = {0: "A5/1", 1: "A5/2", 2: "A5/3", 3: "A5/4",
               4: "A5/5", 5: "A5/6", 6: "A5/7"}


def decode_dcch(payload: bytes) -> dict:
    """Minimal RR decode for DCCH frames: Cipher Mode Command / Complete.

    This is the ONLY place where the A5 algorithm is actually observable
    (it is never broadcast on BCCH). Requires an SDCCH/SACCH capture.
    gr-gsm prepends the LAPDm header on dedicated channels, so both offsets
    (0 = raw L3, 3 = after LAPDm address/control/length) are tried.
    """
    for off in (0, 3):
        if len(payload) < off + 2:
            continue
        pd = payload[off] & 0x0F
        mt = payload[off + 1] & 0x3F
        if pd != 0x06:
            continue
        out = {"protocol_discriminator": pd, "message_type_code": mt,
               "lapdm_offset": off}
        if mt == 0x35 and len(payload) >= off + 3:      # Cipher Mode Command
            o = payload[off + 2]
            sc = o & 1
            algo = (o >> 1) & 0x07
            out["message_type"] = "Cipher Mode Command"
            out["ciphering"] = "A5/0" if not sc else CIPHER_ALGO.get(algo, f"A5/?{algo}")
            out["cipher_response"] = bool((o >> 4) & 1)
            return out
        if mt == 0x32:
            out["message_type"] = "Cipher Mode Complete"
            return out
        out["message_type"] = f"RR 0x{mt:02x}"
        return out
    return {}
