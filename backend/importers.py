"""Parsers for imported passive scan artifacts (gr-gsm / CSV logs)."""
import csv
import io
import re

from enrichment import operator_name

ARFCN_TO_FREQ_GSM900 = lambda a: 935.2 + 0.2 * (a - 1) if 1 <= a <= 124 else 0.0


def _to_freq(arfcn: int) -> float:
    if 1 <= arfcn <= 124:
        return round(935.2 + 0.2 * (arfcn - 1), 3)
    if 512 <= arfcn <= 885:
        return round(1805.2 + 0.2 * (arfcn - 512), 3)
    return 0.0


def parse_csv(content: str) -> list:
    obs = []
    reader = csv.DictReader(io.StringIO(content))
    for row in reader:
        r = {k.strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
        try:
            arfcn = int(float(r.get("arfcn", 0)))
            mcc = int(float(r.get("mcc", 0)))
            mnc = int(float(r.get("mnc", 0)))
            lac = int(float(r.get("lac", 0)))
            cid = int(float(r.get("cell_id", r.get("cid", 0))))
            power = float(r.get("power", r.get("power_dbm", r.get("pwr", -90))))
            freq = float(r.get("frequency", r.get("frequency_mhz", r.get("freq", 0))) or _to_freq(arfcn))
        except (ValueError, TypeError):
            continue
        obs.append({
            "arfcn": arfcn, "mcc": mcc, "mnc": mnc, "lac": lac, "cell_id": cid,
            "power_dbm": power, "frequency_mhz": freq,
            "operator": operator_name(mcc, mnc),
            "band": "DCS1800" if arfcn >= 512 else "GSM900",
            "raw": str(row),
        })
    return obs


GRGSM_RE = re.compile(
    r"ARFCN[:\s]+(\d+).*?(?:CID|Cell)[:\s]+(\d+).*?LAC[:\s]+(\d+).*?MCC[:\s]+(\d+).*?MNC[:\s]+(\d+)",
    re.IGNORECASE,
)
PWR_RE = re.compile(r"(?:Pwr|Power|power_db)[:\s]+(-?\d+(?:\.\d+)?)", re.IGNORECASE)


def parse_grgsm(content: str) -> list:
    obs = []
    for line in content.splitlines():
        m = GRGSM_RE.search(line)
        if not m:
            continue
        arfcn, cid, lac, mcc, mnc = (int(x) for x in m.groups())
        pm = PWR_RE.search(line)
        power = float(pm.group(1)) if pm else -85.0
        obs.append({
            "arfcn": arfcn, "mcc": mcc, "mnc": mnc, "lac": lac, "cell_id": cid,
            "power_dbm": power, "frequency_mhz": _to_freq(arfcn),
            "operator": operator_name(mcc, mnc),
            "band": "DCS1800" if arfcn >= 512 else "GSM900",
            "raw": line.strip(),
        })
    return obs


def parse_content(filename: str, content: str) -> list:
    if filename.lower().endswith(".csv"):
        rows = parse_csv(content)
        if rows:
            return rows
    return parse_grgsm(content) or parse_csv(content)
