"""LEGAL crypto & integrity toolkit.

SHA-256 is a one-way hash and CANNOT be reversed/"decoded". This module provides
lawful, defensive functionality only: fingerprinting of captured artifacts and
sessions for chain-of-custody / tamper-evidence, hash computation of user-provided
input, integrity verification, and hash-type identification.

It does NOT (and cannot) reverse hashes or crack cipher keys (e.g. A5/1 "Kraken")
to decrypt anyone's communications — that would be unlawful interception.
"""
import hashlib

ALGOS = ["md5", "sha1", "sha256", "sha512"]

HASH_LENGTHS = {
    32: ["MD5", "MD4", "NTLM"],
    40: ["SHA-1", "RIPEMD-160"],
    56: ["SHA-224"],
    64: ["SHA-256", "SHA3-256", "BLAKE2s"],
    96: ["SHA-384"],
    128: ["SHA-512", "SHA3-512", "BLAKE2b", "Whirlpool"],
}


def hash_all(data: bytes) -> dict:
    return {
        "length_bytes": len(data),
        "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
        "sha1": hashlib.sha1(data, usedforsecurity=False).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha512": hashlib.sha512(data).hexdigest(),
    }


def identify_hash(value: str) -> dict:
    v = (value or "").strip()
    is_hex = len(v) > 0 and all(c in "0123456789abcdefABCDEF" for c in v)
    candidates = HASH_LENGTHS.get(len(v), []) if is_hex else []
    return {
        "value": v,
        "length": len(v),
        "is_hex": is_hex,
        "candidates": candidates,
        "note": ("Hash à sens unique — non réversible. L'identification se base sur la "
                 "longueur/charset ; elle n'est qu'indicative."),
    }


def file_hashes(path: str) -> dict:
    h256 = hashlib.sha256()
    h512 = hashlib.sha512()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            size += len(chunk)
            h256.update(chunk)
            h512.update(chunk)
    return {"size": size, "sha256": h256.hexdigest(), "sha512": h512.hexdigest()}
