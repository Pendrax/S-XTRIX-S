"""Run gr-gsm apps without the GSMTAP UDP port clash.

`grgsm_livemon`, `grgsm_livemon_headless` and `grgsm_decode` all instantiate a
`blocks.socket_pdu("UDP_SERVER", "127.0.0.1", <port>, …)` whose only purpose is
to swallow their own GSMTAP datagrams (to avoid ICMP port-unreachable). Boost
binds that socket WITHOUT SO_REUSEADDR, so as soon as another process listens
on UDP 4729 — like this backend, which decodes the frames live — the gr-gsm app
dies instantly with "Address already in use".

Two ways out, tried in order:
  1. recent gr-gsm scripts read that port from a `--serverport` option → we
     simply pass `--serverport 4739` (no copy of the script needed);
  2. older scripts hardcode 4729 → we run a copy of the script with that
     literal moved.
Either way the app keeps sending GSMTAP to 4729 (UDP_CLIENT / --collectorport),
so our listener keeps receiving the frames.
"""
import os
import re
import shutil

GSMTAP_PORT = 4729
DUMMY_PORT = 4739
CACHE_DIR = "/tmp/sdr_grgsm_apps"

_SYS_PATH = "/usr/local/bin:/usr/bin:/bin"
_SRV_RE = re.compile(r"socket_pdu\s*\(\s*['\"]UDP_SERVER['\"]\s*,\s*[^,]+,\s*([^,]+?)\s*,")


def _interpreter(text: str) -> str:
    first = text.split("\n", 1)[0]
    if first.startswith("#!"):
        parts = first[2:].strip().split()
        if parts and os.path.basename(parts[0]) == "env" and len(parts) > 1:
            return shutil.which(parts[1], path=_SYS_PATH) or f"/usr/bin/{parts[1]}"
        if parts:
            return parts[0]
    return "/usr/bin/python3"


def _server_port_exprs(text: str) -> list:
    """The 3rd argument of every UDP_SERVER socket_pdu() found in the script."""
    out = []
    for line in text.split("\n"):
        if "socket_pdu" in line and "UDP_SERVER" in line:
            m = _SRV_RE.search(line)
            if m:
                out.append(m.group(1).strip())
    return out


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

    exprs = _server_port_exprs(text)
    info["udp_server_expr"] = exprs
    hardcoded = [e for e in exprs if str(GSMTAP_PORT) in e]

    # 1) Port taken from the --serverport option → override it on the CLI.
    if exprs and not hardcoded and any("serverport" in e for e in exprs) \
            and "--serverport" in text:
        info.update(patched=True, method="serverport-arg", udp_server_port=DUMMY_PORT,
                    interpreter=None)
        return [binary, "--serverport", str(DUMMY_PORT)], info

    # 2) Port hardcoded (or defaulted) in the script → run a fixed copy.
    lines, replaced = [], 0
    for line in text.split("\n"):
        target = ("socket_pdu" in line and "UDP_SERVER" in line) or "serverport" in line
        if target and str(GSMTAP_PORT) in line:
            line = line.replace(str(GSMTAP_PORT), str(DUMMY_PORT))
            replaced += 1
        lines.append(line)
    if not replaced:
        info["error"] = ("port du bloc UDP_SERVER non localisé "
                         f"(expressions vues : {exprs or 'aucune'})")
        return [binary], info

    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, os.path.basename(binary) + ".nogsmtapsrv")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    os.chmod(path, 0o755)
    interp = _interpreter(text)
    info.update(patched=True, method="script-copy", path=path, replaced=replaced,
                interpreter=interp, udp_server_port=DUMMY_PORT)
    return [interp, path], info
