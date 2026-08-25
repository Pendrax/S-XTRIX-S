"""Generate Wireshark-readable PCAP files with GSMTAP packets over UDP/4729.

GSMTAP is the standard link type used by gr-gsm / grgsm_livemon to feed GSM
signalling into Wireshark. We build Ethernet + IPv4 + UDP + GSMTAP + a plausible
System Information Type 3 (SI3) payload carrying the observed LAI / Cell Identity.
"""
import struct
import socket

GSMTAP_PORT = 4729
GSMTAP_TYPE_UM = 0x01
GSMTAP_CHANNEL_BCCH = 0x01


def _bcd_lai(mcc: int, mnc: int, lac: int) -> bytes:
    """Encode Location Area Identification IE value (5 octets)."""
    mcc_s = f"{mcc:03d}"
    mnc_s = f"{mnc:02d}" if mnc < 100 else f"{mnc:03d}"
    d = [int(c) for c in mcc_s]  # mcc1 mcc2 mcc3
    m = [int(c) for c in mnc_s]  # mnc1 mnc2 (mnc3)
    mnc3 = m[2] if len(m) == 3 else 0xF
    o1 = (d[1] << 4) | d[0]
    o2 = (mnc3 << 4) | d[2]
    o3 = (m[1] << 4) | m[0]
    return bytes([o1, o2, o3, (lac >> 8) & 0xFF, lac & 0xFF])


def build_si3_payload(mcc: int, mnc: int, lac: int, cell_id: int) -> bytes:
    """A structurally plausible SI3 (RR) L2 frame patched with real identifiers."""
    lai = _bcd_lai(mcc, mnc, lac)
    ci = struct.pack(">H", cell_id & 0xFFFF)
    header = bytes([0x49, 0x06, 0x1B])  # pseudo-len, PD(RR), msg type SI3
    # control channel desc + rach control + rest octets filler (13 bytes -> 23 total)
    rest = bytes([0x00, 0x02, 0x87, 0x01, 0x59, 0xC0, 0x00, 0x00, 0x00, 0x2B, 0x2B, 0x2B, 0x2B])
    payload = header + ci + lai + rest
    return payload


def build_gsmtap(arfcn: int, signal_dbm: int, frame_number: int,
                 mcc: int, mnc: int, lac: int, cell_id: int) -> bytes:
    payload = build_si3_payload(mcc, mnc, lac, cell_id)
    gsmtap = struct.pack(
        ">BBBBHbbIBBBB",
        2,                    # version
        4,                    # hdr_len (32-bit words)
        GSMTAP_TYPE_UM,       # type
        0,                    # timeslot
        arfcn & 0xFFFF,       # arfcn
        int(signal_dbm),      # signal dbm (signed)
        0,                    # snr
        frame_number & 0xFFFFFFFF,
        GSMTAP_CHANNEL_BCCH,  # sub_type
        0, 0, 0,              # antenna, sub_slot, res
    )
    return gsmtap + payload


def _ip_checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    s = sum(struct.unpack(f">{len(data)//2}H", data))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return (~s) & 0xFFFF


def _wrap_udp_ip_eth(gsmtap: bytes, src_port: int = 40000) -> bytes:
    udp_len = 8 + len(gsmtap)
    udp = struct.pack(">HHHH", src_port, GSMTAP_PORT, udp_len, 0) + gsmtap

    total_len = 20 + udp_len
    ip_no_csum = struct.pack(
        ">BBHHHBBH4s4s",
        0x45, 0x00, total_len, 0x0000, 0x0000, 64, 17, 0,
        socket.inet_aton("127.0.0.1"), socket.inet_aton("127.0.0.1"),
    )
    csum = _ip_checksum(ip_no_csum)
    ip = ip_no_csum[:10] + struct.pack(">H", csum) + ip_no_csum[12:]

    eth = b"\x00\x00\x00\x00\x00\x00" + b"\x00\x00\x00\x00\x00\x00" + b"\x08\x00"
    return eth + ip + udp


def write_pcap(path: str, packets: list) -> int:
    """packets: list of dicts with arfcn, power_dbm, frame_number, mcc, mnc, lac, cell_id, ts.
    Returns number of packets written."""
    with open(path, "wb") as f:
        # global header, LINKTYPE_ETHERNET = 1
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for i, p in enumerate(packets):
            gsmtap = build_gsmtap(
                # GSMTAP convention: signal 0 = level not reported (never faked).
                int(p.get("arfcn", 0)), int(round(p.get("power_dbm") or 0)),
                p.get("frame_number", i * 51),
                int(p.get("mcc", 0)), int(p.get("mnc", 0)),
                int(p.get("lac", 0)), int(p.get("cell_id", 0)),
            )
            frame = _wrap_udp_ip_eth(gsmtap, src_port=40000 + (i % 1000))
            ts = float(p.get("ts", i))
            ts_sec = int(ts)
            ts_usec = int((ts - ts_sec) * 1_000_000)
            f.write(struct.pack("<IIII", ts_sec, ts_usec, len(frame), len(frame)))
            f.write(frame)
    return len(packets)
