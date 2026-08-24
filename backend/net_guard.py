"""SSRF / egress guards.

Resolve a host and reject non-public destinations (private / loopback /
link-local / metadata / reserved) so user-supplied URLs (S XTRIX connector) or
UDP stream targets cannot be abused to reach internal services.
"""
import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_HOSTNAMES = {"metadata.google.internal", "metadata"}


def _resolve(host: str):
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ValueError(f"résolution DNS impossible pour « {host} »") from e
    return {info[4][0] for info in infos}


def _is_internal(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (addr.is_private or addr.is_loopback or addr.is_link_local
            or addr.is_multicast or addr.is_reserved or addr.is_unspecified)


def assert_public_url(url: str) -> str:
    """Allow only http/https to a PUBLIC host. Blocks SSRF to internal ranges."""
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ValueError("schéma non autorisé (http/https requis)")
    host = (p.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTNAMES:
        raise ValueError("hôte non autorisé")
    for ip in _resolve(host):
        if _is_internal(ip):
            raise ValueError(f"cible non autorisée (réseau interne/privé) : {host} → {ip}")
    return url


def assert_local_host(host: str) -> str:
    """For the GSMTAP live UDP stream: only loopback / private LAN destinations."""
    if not host:
        raise ValueError("hôte manquant")
    for ip in _resolve(host):
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            raise ValueError(f"adresse invalide : {host}")
        if addr.is_link_local or addr.is_multicast or addr.is_reserved:
            raise ValueError(f"hôte non autorisé : {host} → {ip}")
        if not (addr.is_loopback or addr.is_private):
            raise ValueError(f"destination publique interdite pour le flux live : {host} → {ip}")
    return host
