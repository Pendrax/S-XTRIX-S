"""Radio stack diagnostics.

Runs the REAL local commands (rtl_test, lsusb, grgsm_scanner, gr-gsm python
bindings) and returns their raw output so a failing RTL-SDR / gr-gsm setup can
be pinpointed from the UI. No simulation, no fabricated values.
"""
import asyncio
import glob
import os
import shutil

from scan_engine import DEVICE_HOLDERS, detect_raw
from grgsm_apps import prepare

BINARIES = ["rtl_test", "rtl_sdr", "grgsm_scanner", "grgsm_livemon_headless",
            "grgsm_livemon", "grgsm_decode", "lsusb", "tshark", "wireshark"]

DVB_MODULES = ("dvb_usb_rtl28xxu", "rtl2832", "rtl2830", "dvb_usb_v2")


def _udp_4729_holders() -> list:
    """Sockets bound to UDP 4729, read from /proc/net/udp (hex port 1279)."""
    out = []
    try:
        with open("/proc/net/udp", "r") as f:
            for line in f.readlines()[1:]:
                cols = line.split()
                if len(cols) > 4 and cols[1].split(":")[1].upper() == "1279":
                    out.append(f"{cols[1]} uid={cols[7]} inode={cols[9]}")
    except OSError:
        pass
    return out



async def _run(cmd, timeout=8.0) -> dict:
    """Run a command, return raw merged output (kept even on timeout)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except (FileNotFoundError, PermissionError, OSError) as e:
        return {"cmd": " ".join(cmd), "code": None, "timeout": False,
                "out": f"{cmd[0]}: {e}"}

    buf = bytearray()

    async def _read():
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            buf.extend(chunk)

    task = asyncio.create_task(_read())
    timed_out = False
    code = None
    try:
        await asyncio.wait_for(task, timeout=timeout)
        code = await proc.wait()
    except asyncio.TimeoutError:
        timed_out = True
        try:
            proc.kill()
            await proc.wait()
        except (ProcessLookupError, OSError):
            pass
    return {"cmd": " ".join(cmd), "code": code, "timeout": timed_out,
            "out": bytes(buf).decode(errors="ignore").strip()[-4000:]}


def _loaded_dvb_modules() -> list:
    try:
        with open("/proc/modules", "r") as f:
            mods = f.read()
    except OSError:
        return []
    return [m for m in DVB_MODULES if m in mods]


def _usb_nodes() -> list:
    return sorted(glob.glob("/dev/bus/usb/*/*"))


async def radio_report() -> dict:
    bins = {b: shutil.which(b) for b in BINARIES}
    checks = []
    hints = []

    # 1) Binaries
    missing = [b for b in ("rtl_test", "grgsm_scanner", "grgsm_livemon_headless") if not bins[b]]
    checks.append({
        "key": "binaries", "label": "Binaires radio installés",
        "ok": not missing,
        "summary": "Tous présents" if not missing else f"Manquants : {', '.join(missing)}",
        "raw": "\n".join(f"{k:26s} {v or '— introuvable'}" for k, v in bins.items()),
    })
    if missing:
        hints.append("Binaires manquants dans le conteneur : reconstruisez l'image backend "
                     "(`docker compose build --no-cache backend`) — gr-gsm doit s'installer dans /usr/bin.")

    # 2) USB bus visibility
    nodes = _usb_nodes()
    lsusb = await _run(["lsusb"], timeout=6) if bins["lsusb"] else \
        {"cmd": "lsusb", "code": None, "timeout": False, "out": "lsusb non installé (usbutils)"}
    usb_lines = [l for l in lsusb["out"].splitlines()
                 if any(k in l.lower() for k in ("realtek", "rtl", "dvb", "2838", "2832"))]
    checks.append({
        "key": "usb", "label": "Clé RTL-SDR visible sur le bus USB",
        "ok": bool(usb_lines),
        "summary": (usb_lines[0] if usb_lines else
                    f"Aucun périphérique Realtek/RTL détecté ({len(nodes)} nœuds USB visibles)"),
        "raw": (lsusb["out"] or "(vide)") + f"\n\n/dev/bus/usb ({len(nodes)} nœuds) :\n" + "\n".join(nodes[:40]),
    })
    if not nodes:
        hints.append("/dev/bus/usb est vide dans le conteneur : le montage USB n'est pas actif. "
                     "Vérifiez `privileged: true` + `- /dev/bus/usb:/dev/bus/usb` dans docker-compose.yml, "
                     "et que l'hôte est bien Linux (pas Docker Desktop macOS/Windows).")
    elif not usb_lines:
        hints.append("La clé n'apparaît pas sur le bus USB du conteneur : rebranchez-la puis "
                     "`docker compose restart backend` (un branchement à chaud n'est pas toujours propagé).")

    # 3) Kernel DVB driver hijacking the dongle
    dvb = _loaded_dvb_modules()
    checks.append({
        "key": "dvb", "label": "Pilote TV DVB non chargé",
        "ok": not dvb,
        "summary": "Aucun module DVB chargé" if not dvb else f"Modules DVB chargés : {', '.join(dvb)}",
        "raw": "\n".join(dvb) or "(aucun module dvb_usb_rtl28xxu / rtl2832 chargé)",
    })
    if dvb:
        hints.append("Le pilote TV DVB monopolise la clé. Sur l'HÔTE : "
                     "`sudo tee /etc/modprobe.d/blacklist-rtl.conf` (blacklist dvb_usb_rtl28xxu rtl2832 rtl2830 dvb_usb_v2) "
                     "puis `sudo reboot`.")

    # 4) rtl_test (device open) + gr-gsm sanity, in parallel
    tasks = {}
    busy = sorted(DEVICE_HOLDERS)
    if bins["rtl_test"] and not busy:
        tasks["rtl"] = _run(["rtl_test", "-t"], timeout=7)
    if bins["grgsm_scanner"]:
        tasks["scanner"] = _run(["grgsm_scanner", "--help"], timeout=45)
    py = shutil.which("python3") or "/usr/bin/python3"
    tasks["pygr"] = _run([py, "-c",
                          "import grgsm, gnuradio; "
                          "print('grgsm', grgsm.__file__); "
                          "print('gnuradio', gnuradio.__file__)"], timeout=45)
    results = dict(zip(tasks.keys(), await asyncio.gather(*tasks.values())))

    rtl = results.get("rtl")
    if busy:
        checks.append({
            "key": "rtl_test", "label": "rtl_test — ouverture de la clé",
            "ok": True,
            "summary": f"Test ignoré : clé déjà utilisée par {', '.join(busy)}",
            "raw": "La clé RTL-SDR est actuellement occupée (scan ou grgsm_livemon en cours).\n"
                   "Arrêtez-les puis relancez le diagnostic pour tester l'ouverture du périphérique.\n\n"
                   f"Dernière sortie connue de rtl_test :\n{detect_raw() or '(aucune)'}",
        })
    if rtl:
        out = rtl["out"]
        found = "Found" in out and "No supported devices" not in out
        claimed = ("usb_claim_interface error" in out or "Kernel driver" in out
                   or "Failed to open rtlsdr device" in out)
        checks.append({
            "key": "rtl_test", "label": "rtl_test — ouverture de la clé",
            "ok": found and not claimed,
            "summary": ("Clé ouverte" if found and not claimed else
                        ("Clé détectée mais impossible à ouvrir (pilote/permissions)" if claimed else
                         "Aucun périphérique supporté trouvé")),
            "raw": out or "(aucune sortie)",
        })
        if claimed:
            hints.append("rtl_test voit la clé mais ne peut pas l'ouvrir : pilote DVB encore actif sur l'hôte "
                         "ou clé déjà utilisée par un autre processus (grgsm_livemon déjà lancé ?).")
        elif not found:
            hints.append("rtl_test ne trouve aucun périphérique : blacklist DVB + reboot côté hôte, "
                         "clé branchée AVANT `docker compose up`, puis `docker compose restart backend`.")

    scanner = results.get("scanner")
    if scanner:
        ok = scanner["code"] == 0
        checks.append({
            "key": "grgsm_scanner", "label": "grgsm_scanner exécutable (gr-gsm)",
            "ok": ok,
            "summary": "OK" if ok else f"Échec (code {scanner['code']}, timeout={scanner['timeout']})",
            "raw": scanner["out"] or "(aucune sortie)",
        })
        if not ok:
            hints.append("grgsm_scanner ne démarre pas (voir la sortie brute : souvent un ImportError "
                         "sur les bindings GNU Radio). Reconstruisez le backend : "
                         "`docker compose build --no-cache backend`.")

    pygr = results["pygr"]
    checks.append({
        "key": "grgsm_python", "label": "Bindings Python gr-gsm / GNU Radio",
        "ok": pygr["code"] == 0,
        "summary": "Importables" if pygr["code"] == 0 else "Import impossible",
        "raw": f"{pygr['cmd']}\n\n{pygr['out'] or '(aucune sortie)'}",
    })
    if pygr["code"] != 0:
        hints.append("Le module python `grgsm` n'est pas importable par le python système : "
                     "gr-gsm s'est installé dans un répertoire hors sys.path. "
                     "Reconstruisez l'image backend (le Dockerfile force désormais le bon chemin).")

    # 5) GSMTAP UDP port 4729 — gr-gsm binds it too (and would refuse to start)
    livemon_bin = bins["grgsm_livemon_headless"] or bins["grgsm_livemon"]
    patch = prepare(livemon_bin)[1] if livemon_bin else {}
    holders = _udp_4729_holders()
    checks.append({
        "key": "gsmtap_port", "label": "Port GSMTAP 4729 — cohabitation avec gr-gsm",
        "ok": bool(patch.get("patched")) or not holders,
        "summary": ("script gr-gsm corrigé automatiquement (UDP_SERVER déplacé)"
                    if patch.get("patched") else
                    ("port occupé sans correctif possible" if holders else "port libre")),
        "raw": ("grgsm_livemon/grgsm_decode ouvrent eux aussi un serveur UDP sur 4729 "
                "(sans SO_REUSEADDR) : si un autre processus écoute ce port, ils s'arrêtent "
                "immédiatement sur « Address already in use ». L'application déplace donc ce "
                "port (option --serverport si le script l'expose, sinon copie corrigée).\n\n"
                f"binaire livemon : {livemon_bin or 'introuvable'}\n"
                f"correctif appliqué : {patch.get('patched')} "
                f"(méthode {patch.get('method', '—')}, UDP_SERVER → {patch.get('udp_server_port')})\n"
                f"port lu dans le script : {patch.get('udp_server_expr', '—')}\n"
                f"copie exécutée : {patch.get('path', '—')}\n"
                f"interpréteur : {patch.get('interpreter', '—')}\n"
                f"erreur correctif : {patch.get('error', '—')}\n\n"
                f"sockets UDP liées au port 4729 (/proc/net/udp) : {holders or 'aucune'}"),
    })
    if livemon_bin and not patch.get("patched"):
        hints.append("Le script grgsm_livemon n'a pas pu être corrigé (UDP_SERVER 4729). "
                     "Si le lancement échoue avec « Address already in use », c'est cette "
                     "collision de port : signalez-le.")

    return {
        "container": os.path.exists("/.dockerenv"),
        "binaries": bins,
        "checks": checks,
        "hints": hints,
        "ok": all(c["ok"] for c in checks),
    }
