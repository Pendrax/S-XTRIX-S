"""Signed field report (PDF / CSV) for a session — state-grade evidence export.

Builds a timestamped report of the cells, ciphering, downgrades (A5/0), threats
and GPS points really observed during a session, plus a chain-of-custody block:
a SHA-256 over the canonical evidence records and an HMAC-SHA256 signature keyed
by the server secret. Re-deriving the records and re-hashing proves the report
was not altered. Nothing is fabricated — only stored observations are exported.
"""
import csv
import hashlib
import hmac
import io
import json
import os
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle, Paragraph,
                                Spacer)

from db import db

INK = colors.HexColor("#0f172a")
ACCENT = colors.HexColor("#0369a1")
ALERT = colors.HexColor("#b91c1c")
GREY = colors.HexColor("#64748b")
LIGHT = colors.HexColor("#e2e8f0")


def _now_utc():
    return datetime.now(timezone.utc)


def _signing_key() -> bytes:
    return (os.environ.get("REPORT_SIGNING_KEY") or os.environ.get("JWT_SECRET", "")).encode()


# --------------------------------------------------------------- data
async def gather(session_id: str) -> dict:
    s = await db.sessions.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise ValueError("Session introuvable")
    cells = await db.cells.find({"session_ids": session_id},
                                {"_id": 0, "point_stats": 0}).sort("last_seen", -1).to_list(6000)
    events = await db.events.find({"session_id": session_id},
                                  {"_id": 0}).sort("timestamp", -1).to_list(6000)
    ciphers = await db.cipher_events.find({"session_id": session_id},
                                          {"_id": 0}).sort("ts", 1).to_list(10000)
    points = await db.measurement_points.find({"session_id": session_id},
                                               {"_id": 0}).to_list(1000)
    cur, seq, downgraded = {}, {}, set()
    for ev in ciphers:
        cur[ev["key"]] = ev["ciphering"]
        seq.setdefault(ev["key"], [])
        if not seq[ev["key"]] or seq[ev["key"]][-1] != ev["ciphering"]:
            seq[ev["key"]].append(ev["ciphering"])
        if ev.get("downgrade"):
            downgraded.add(ev["key"])
    for c in cells:
        c["ciphering"] = cur.get(c["cell_key"])
        c["downgraded"] = c["cell_key"] in downgraded
    return {"session": s, "cells": cells, "events": events, "points": points,
            "cur_cipher": cur, "seq": seq, "downgraded": downgraded}


def summary(data: dict) -> dict:
    cells = data["cells"]
    return {
        "cells": len(cells),
        "encrypted": sum(1 for c in cells if c.get("ciphering") and c["ciphering"] != "A5/0"),
        "a50": sum(1 for c in cells if c.get("ciphering") == "A5/0"),
        "downgraded": len(data["downgraded"]),
        "events": len(data["events"]),
        "critical": sum(1 for e in data["events"] if e.get("severity") == "critical"),
        "points": len(data["points"]),
    }


def _canonical(data: dict) -> bytes:
    recs = {
        "session_id": data["session"]["id"],
        "cells": sorted([[c.get("cell_key"), c.get("operator"), c.get("mcc"), c.get("mnc"),
                          c.get("lac"), c.get("cell_id"), c.get("arfcn"),
                          round(c.get("frequency_mhz") or 0, 4), c.get("ciphering"),
                          bool(c.get("downgraded")), c.get("est_lat"), c.get("est_lon")]
                         for c in data["cells"]], key=lambda r: str(r[0])),
        "events": sorted([[e.get("timestamp"), e.get("type"), e.get("severity"),
                           e.get("cell_key"), e.get("message")] for e in data["events"]]),
    }
    return json.dumps(recs, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sign(data: dict):
    payload = _canonical(data)
    sha = hashlib.sha256(payload).hexdigest()
    sig = hmac.new(_signing_key(), payload, hashlib.sha256).hexdigest()
    return sha, sig


def _stamp():
    return _now_utc().strftime("%Y%m%d_%H%M%S")


# --------------------------------------------------------------- CSV
def build_csv(data: dict, actor: dict):
    sha, sig = sign(data)
    s = data["session"]
    buf = io.StringIO()
    gen = _now_utc().isoformat()
    for line in [
        f"# S XTRIX S PASSIF — Rapport de surveillance passive",
        f"# Session: {s.get('name')} ({s.get('id')})",
        f"# Bandes: {', '.join(s.get('bands') or [])} | Créée: {s.get('created_at')}",
        f"# Généré: {gen} | Par: {actor.get('email') or 'inconnu'} ({actor.get('role') or '-'})",
        f"# SHA-256: {sha}",
        f"# HMAC-SHA256: {sig}",
        f"# Confidentiel — usage autorisé uniquement",
    ]:
        buf.write(line + "\n")
    w = csv.writer(buf)
    w.writerow(["operator", "mcc", "mnc", "lac", "cell_id", "arfcn", "frequency_mhz",
                "band", "ciphering", "downgraded_A5/0", "threat", "est_lat", "est_lon",
                "obs_count", "avg_power_dbm", "first_seen", "last_seen"])
    for c in data["cells"]:
        w.writerow([c.get("operator"), c.get("mcc"), c.get("mnc"), c.get("lac"),
                    c.get("cell_id"), c.get("arfcn"), c.get("frequency_mhz"), c.get("band"),
                    c.get("ciphering") or "", "oui" if c.get("downgraded") else "",
                    ("A5/0" if c.get("ciphering") == "A5/0" else ""),
                    c.get("est_lat") or "", c.get("est_lon") or "",
                    c.get("observation_count"), c.get("avg_power"),
                    c.get("first_seen"), c.get("last_seen")])
    buf.write("\n# MENACES\n")
    w.writerow(["timestamp", "type", "severity", "cell_key", "message"])
    for e in data["events"]:
        w.writerow([e.get("timestamp"), e.get("type"), e.get("severity"),
                    e.get("cell_key"), e.get("message")])
    fn = f"rapport_sxtrix_{(s.get('name') or 'session')[:20].replace(' ', '_')}_{_stamp()}.csv"
    return buf.getvalue().encode("utf-8"), fn, sha, sig


# --------------------------------------------------------------- PDF
def _footer(sha):
    short = sha[:16]

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GREY)
        canvas.drawString(15 * mm, 8 * mm, "CONFIDENTIEL — usage autorisé uniquement")
        canvas.drawCentredString(doc.pagesize[0] / 2, 8 * mm, f"SHA-256:{short}…")
        canvas.drawRightString(doc.pagesize[0] - 15 * mm, 8 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()
    return draw


def _table(headers, rows, col_widths, small=6.5):
    styles = [
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), small),
        ("FONTSIZE", (0, 0), (-1, 0), small + 0.5),
        ("GRID", (0, 0), (-1, -1), 0.25, LIGHT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
    ]
    t = Table([headers] + rows, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle(styles))
    return t


def build_pdf(data: dict, actor: dict):
    sha, sig = sign(data)
    s = data["session"]
    sm = summary(data)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title="Rapport S XTRIX S PASSIF")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=INK, fontSize=18, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=ss["Normal"], textColor=GREY, fontSize=9)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=ACCENT, fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=8.5, textColor=INK)
    mono = ParagraphStyle("mono", parent=ss["Normal"], fontName="Courier", fontSize=7, textColor=INK)

    gen = _now_utc().isoformat()
    el = []
    el.append(Paragraph("S XTRIX S PASSIF — Rapport de surveillance passive", h1))
    el.append(Paragraph("Analyse passive autorisée de cellules radio · document horodaté et signé", sub))
    el.append(Spacer(1, 6))

    meta = [
        ["Session", str(s.get("name")), "Identifiant", str(s.get("id"))],
        ["Bandes", ", ".join(s.get("bands") or []) or "—", "Statut", str(s.get("status"))],
        ["Créée le", str(s.get("created_at")), "Matériel", str(s.get("hardware"))],
        ["Généré le", gen, "Généré par", f"{actor.get('email') or 'inconnu'} ({actor.get('role') or '-'})"],
    ]
    mt = Table(meta, colWidths=[28 * mm, 95 * mm, 28 * mm, 95 * mm])
    mt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TEXTCOLOR", (0, 0), (0, -1), GREY), ("TEXTCOLOR", (2, 0), (2, -1), GREY),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, LIGHT),
    ]))
    el.append(mt)

    # Summary
    el.append(Paragraph("Synthèse", h2))
    cards = [["Cellules", "Chiffrées", "A5/0 (clair)", "Bascules A5/0", "Menaces", "dont critiques", "Points GPS"],
             [str(sm["cells"]), str(sm["encrypted"]), str(sm["a50"]), str(sm["downgraded"]),
              str(sm["events"]), str(sm["critical"]), str(sm["points"])]]
    ct = Table(cards, colWidths=[35 * mm] * 7)
    ct.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, 0), 7), ("TEXTCOLOR", (0, 0), (-1, 0), GREY),
        ("FONTSIZE", (0, 1), (-1, 1), 15), ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TEXTCOLOR", (2, 1), (3, 1), ALERT), ("TEXTCOLOR", (5, 1), (5, 1), ALERT),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("BOX", (0, 0), (-1, -1), 0.25, LIGHT), ("INNERGRID", (0, 0), (-1, -1), 0.25, LIGHT),
    ]))
    el.append(ct)

    # Cells
    el.append(Paragraph(f"Cellules détectées ({sm['cells']})", h2))
    if data["cells"]:
        rows = []
        for c in data["cells"][:400]:
            gps = (f"{c['est_lat']:.5f},{c['est_lon']:.5f}"
                   if c.get("est_lat") is not None and c.get("est_lon") is not None else "—")
            rows.append([c.get("operator") or "—", f"{c.get('mcc')}-{c.get('mnc')}",
                         str(c.get("lac")), str(c.get("cell_id")), str(c.get("arfcn")),
                         f"{c.get('frequency_mhz')}", c.get("ciphering") or "—",
                         "OUI" if c.get("downgraded") else "", gps,
                         str(c.get("observation_count") or 0), str(c.get("last_seen") or "")[:19]])
        el.append(_table(
            ["Opérateur", "PLMN", "LAC", "CID", "ARFCN", "Fréq MHz", "Chiffr.", "Bascule", "GPS estimé", "Obs", "Vu (UTC)"],
            rows, [34 * mm, 18 * mm, 16 * mm, 18 * mm, 16 * mm, 20 * mm, 16 * mm, 16 * mm, 40 * mm, 12 * mm, 34 * mm]))
        if len(data["cells"]) > 400:
            el.append(Paragraph(f"… {len(data['cells']) - 400} cellules supplémentaires dans l'export CSV.", sub))
    else:
        el.append(Paragraph("Aucune cellule enregistrée pour cette session.", body))

    # Threats
    crit = [e for e in data["events"] if e.get("severity") in ("critical", "warning")]
    el.append(Paragraph(f"Menaces & anomalies ({len(crit)})", h2))
    if crit:
        rows = [[str(e.get("timestamp") or "")[:19], e.get("type") or "", e.get("severity") or "",
                 e.get("cell_key") or "—", (e.get("message") or "")[:110]] for e in crit[:200]]
        el.append(_table(["Horodatage (UTC)", "Type", "Sévérité", "Cellule", "Message"],
                         rows, [34 * mm, 34 * mm, 20 * mm, 46 * mm, 133 * mm]))
    else:
        el.append(Paragraph("Aucune menace ni anomalie enregistrée.", body))

    # Downgrades detail
    if data["downgraded"]:
        el.append(Paragraph(f"Bascules de chiffrement vers A5/0 — signature IMSI-catcher ({len(data['downgraded'])})", h2))
        rows = [[k, " → ".join(data["seq"].get(k, []))] for k in sorted(data["downgraded"])]
        el.append(_table(["Cellule (clé)", "Séquence de chiffrement observée"],
                         rows, [80 * mm, 187 * mm]))

    # Chain of custody
    el.append(Paragraph("Chaîne de custody / intégrité", h2))
    el.append(Paragraph("Empreinte SHA-256 des enregistrements de preuve (canoniques) :", body))
    el.append(Paragraph(sha, mono))
    el.append(Paragraph("Signature HMAC-SHA256 (clé serveur) :", body))
    el.append(Paragraph(sig, mono))
    el.append(Spacer(1, 4))
    el.append(Paragraph("Vérification : re-générer le rapport de la même session reproduit une empreinte "
                        "identique tant que les données n'ont pas changé. Toute altération invalide la signature.", sub))

    doc.build(el, onFirstPage=_footer(sha), onLaterPages=_footer(sha))
    fn = f"rapport_sxtrix_{(s.get('name') or 'session')[:20].replace(' ', '_')}_{_stamp()}.pdf"
    return buf.getvalue(), fn, sha, sig
