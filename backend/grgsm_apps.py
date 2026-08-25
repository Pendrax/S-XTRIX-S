"""Run gr-gsm apps without the GSMTAP UDP port clash.

`grgsm_livemon`, `grgsm_livemon_headless` and `grgsm_decode` all instantiate a
`blocks.socket_pdu("UDP_SERVER", "127.0.0.1", "4729", …)` whose only purpose is
to swallow their own GSMTAP datagrams (to avoid ICMP port-unreachable). Boost
binds that socket WITHOUT SO_REUSEADDR, so as soon as another process listens
on UDP 4729 — like this backend, which decodes the frames live — the gr-gsm app
dies instantly with "Address already in use".

Since those apps are generated Python scripts, we run a copy whose UDP_SERVER
port is moved elsewhere: the app keeps sending GSMTAP to 4729 (UDP_CLIENT),
our listener keeps receiving it, and nothing clashes.
"""
import os
import shutil

GSMTAP_PORT = 4729
DUMMY_PORT = 4739
CACHE_DIR = "/tmp/sdr_grgsm_apps"

_SYS_PATH = "/usr/local/bin:/usr/bin:/bin"


def _interpreter(text: str) -> str:
    first = text.split("\n", 1)[0]
    if first.startswith("#!"):
        parts = first[2:].strip().split()
        if parts and os.path.basename(parts[0]) == "env" and len(parts) > 1:
            return shutil.which(parts[1], path=_SYS_PATH) or f"/usr/bin/{parts[1]}"
        if parts:
            return parts[0]
    return "/usr/bin/python3"


def prepare(binary: str) -> tuple:
    """Return (argv_prefix, info) for running a gr-gsm app safely."""
    info = {"binary": binary, "patched": False, "udp_server_port": GSMTAP_PORT}
    try:
        with open(binary, "r", errors="ignore") as f:
            text = f.read()
    except OSError as e:
        info["error"] = str(e)
        return [binary], info
    if "socket_pdu" not in text or "UDP_SERVER" not in text:
        return [binary], info

    lines, replaced = [], 0
    for line in text.split("\n"):
        if "socket_pdu" in line and "UDP_SERVER" in line and str(GSMTAP_PORT) in line:
            line = line.replace(str(GSMTAP_PORT), str(DUMMY_PORT))
            replaced += 1
        lines.append(line)
    if not replaced:
        return [binary], info

    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, os.path.basename(binary) + ".nogsmtapsrv")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    os.chmod(path, 0o755)
    interp = _interpreter(text)
    info.update(patched=True, path=path, replaced=replaced,
                interpreter=interp, udp_server_port=DUMMY_PORT)
    return [interp, path], info
