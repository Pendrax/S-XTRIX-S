"""Public cell-database enrichment.

No metadata is ever fabricated. Without configuration, enrichment returns only
the real MCC/MNC operator name (found=false). If an OPENCELLID_API_KEY
environment variable is set, the OpenCelliD adapter is queried for real tower
metadata (only reachable on a machine with internet + valid key).
"""
import os
import hashlib
import requests

OPERATORS = {
    (208, 1): {"name": "Orange", "color": "#F97316"},
    (208, 10): {"name": "SFR", "color": "#EF4444"},
    (208, 15): {"name": "Free Mobile", "color": "#6366F1"},
    (208, 20): {"name": "Bouygues Telecom", "color": "#06B6D4"},
}


def operator_name(mcc: int, mnc: int) -> str:
    return OPERATORS.get((mcc, mnc), {}).get("name", f"MCC{mcc}/MNC{mnc}")


def _seeded(cell_key: str) -> int:
    return int(hashlib.md5(cell_key.encode(), usedforsecurity=False).hexdigest(), 16)


def enrich_none(mcc: int, mnc: int, lac: int, cell_id: int) -> dict:
    """No enrichment source configured — return real MCC/MNC operator only,
    never fabricated tower metadata."""
    return {
        "source": "none",
        "operator": operator_name(mcc, mnc),
        "found": False,
        "note": "Aucune source d'enrichissement configurée (définir OPENCELLID_API_KEY)",
    }


def enrich_opencellid(mcc: int, mnc: int, lac: int, cell_id: int) -> dict:
    key = os.environ.get("OPENCELLID_API_KEY")
    try:
        r = requests.get(
            "https://opencellid.org/cell/get",
            params={"key": key, "mcc": mcc, "mnc": mnc, "lac": lac,
                    "cellid": cell_id, "format": "json"},
            timeout=8,
        )
        data = r.json()
        if data.get("lat"):
            return {
                "source": "opencellid",
                "lat": data.get("lat"),
                "lon": data.get("lon"),
                "range_m": data.get("range"),
                "samples": data.get("samples"),
                "radio": data.get("radio"),
                "operator": operator_name(mcc, mnc),
                "found": True,
            }
        return {"source": "opencellid", "found": False, "operator": operator_name(mcc, mnc)}
    except Exception as e:
        return {"source": "opencellid", "found": False, "error": str(e),
                "operator": operator_name(mcc, mnc)}


def enrich_cell(mcc: int, mnc: int, lac: int, cell_id: int) -> dict:
    if os.environ.get("OPENCELLID_API_KEY"):
        return enrich_opencellid(mcc, mnc, lac, cell_id)
    return enrich_none(mcc, mnc, lac, cell_id)
