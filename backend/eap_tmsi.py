"""EAP-SIM/AKA pseudonym → IMSI decoder (3GPP S3-020654 / TS 33.234).

Faithful Python port of acom-networks/tmsi_decoder (decoder-new.pl). A pseudonym
(temporary identity issued by the 3GPP-AAA server) hides the permanent IMSI:
custom-Base64 chars → bits → [6-bit tag][4-bit key indicator][128-bit
AES-ECB(IMSI)]. Decoding needs the AAA server's 128-bit key. Pure computation →
works everywhere (no hardware). Nothing simulated.
"""
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def _key_bytes(key, key_format="ascii"):
    key = (key or "").strip()
    if not key:
        raise ValueError("clé de chiffrement requise (celle du serveur 3GPP-AAA)")
    if key_format == "hex":
        try:
            kb = bytes.fromhex(key)
        except ValueError:
            raise ValueError("clé hex invalide")
    else:
        kb = key.encode("utf-8")
    if len(kb) not in (16, 24, 32):
        raise ValueError(f"clé AES invalide : 16/24/32 octets requis (reçu {len(kb)} — "
                         "ASCII 16 caractères ou hex 32 caractères pour de l'AES-128)")
    return kb


def decode(pseudonym, key, key_format="ascii"):
    ps = (pseudonym or "").strip()
    if "@" in ps:                       # strip an NAI realm (user@realm) if present
        ps = ps.split("@", 1)[0]
    if not ps:
        raise ValueError("pseudonyme vide")
    for c in ps:
        if c not in B64:
            raise ValueError(f"caractère hors Base64 dans le pseudonyme : {c!r}")
    bits = "".join(format(B64.index(c), "06b") for c in ps)
    if len(bits) < 128:
        raise ValueError(f"pseudonyme trop court ({len(bits)} bits, ≥128 requis)")
    tag = int(bits[0:6], 2)
    key_indicator = int(bits[6:10], 2) if len(bits) >= 10 else None
    enc = int(bits[-128:], 2).to_bytes(16, "big")     # last 128 bits = AES-ECB(IMSI)
    kb = _key_bytes(key, key_format)
    dec = Cipher(algorithms.AES(kb), modes.ECB()).decryptor()
    out = dec.update(enc) + dec.finalize()
    imsi = out[:8].hex().lstrip("f")                  # first 64 bits carry packed IMSI
    return {"pseudonym": ps, "tag": tag, "key_indicator": key_indicator,
            "imsi": imsi, "imsi_digits": len(imsi), "raw_hex": out.hex(),
            "valid": imsi.isdigit() and 6 <= len(imsi) <= 15}


def encode(imsi, key, key_format="ascii", tag=0, key_indicator=0):
    """Inverse (build a pseudonym) — used for round-trip validation/testing."""
    imsi = (imsi or "").strip()
    if not imsi.isdigit() or not (6 <= len(imsi) <= 15):
        raise ValueError("IMSI invalide (6 à 15 chiffres)")
    nibbles = ("f" * (16 - len(imsi))) + imsi
    plain = bytes.fromhex(nibbles) + b"\x00" * 8
    kb = _key_bytes(key, key_format)
    enc = Cipher(algorithms.AES(kb), modes.ECB()).encryptor()
    ct = enc.update(plain) + enc.finalize()
    bits = format(tag, "06b") + format(key_indicator, "04b") + \
        "".join(format(b, "08b") for b in ct)
    while len(bits) % 6:
        bits += "0"
    return "".join(B64[int(bits[i:i + 6], 2)] for i in range(0, len(bits), 6))
