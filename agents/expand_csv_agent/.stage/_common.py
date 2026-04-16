"""Shared constants + helpers for the stage_* producer scripts."""

import csv
from pathlib import Path

CSV_PATH = Path("/Users/jasper/Desktop/sophie/website/page-opportunities-final.csv")
JSON_DIR = Path("/Users/jasper/Desktop/seo-keyword-research")

CSV_DROPPED = {"tradies"}

CSV_TO_JSON = {
    "pool-services":              "Pool_Services",
    "pest-control":               "Pest_Control",
    "lawn-care":                  "Lawn_Care",
    "locksmiths":                 "Locksmiths",
    "plumbers":                   "Plumbers",
    "electricians":               "Electricians",
    "cleaning-services":          "Cleaning_Services",
    "roofers":                    "Roofers",
    "junk-removal":               "Junk_Removal",
    "water-damage-restoration":   "Water_Damage_Restoration",
    "painters":                   "Painters",
    "landscapers":                "Landscapers",
    "pressure-washing":           "Pressure_Washing",
    "carpet-cleaners":            "Carpet_Cleaners",
    "paving-contractors":         "Paving_Contractors",
    "appliance-repair":           "Appliance_Repair",
    "arborists":                  "Arborists",
    "window-cleaners":            "Window_Cleaners",
    "mold-remediation":           "Mold_Remediation",
    "auto-detailing":             "Auto_Detailing",
    "solar-installers":           "Solar_Installers",
    "outdoor-lighting":           "Outdoor_Lighting",
}


def parse_kw(blob: str):
    out = []
    for part in (s.strip() for s in blob.split(";")):
        if not part:
            continue
        kw, _, rest = part.rpartition(":")
        src = None
        sv_raw = rest
        if "(" in rest and rest.endswith(")"):
            sv_raw, src = rest.split("(", 1)
            src = src.rstrip(")")
        out.append((kw.strip(), sv_raw.strip(), src))
    return out


def load_csv_rows_by_industry(csv_path: Path):
    by_ind: dict[str, list[dict]] = {}
    with csv_path.open() as f:
        for row in csv.DictReader(f):
            by_ind.setdefault(row["industry"], []).append(row)
    return by_ind


def _num(v):
    if v in (None, ""):
        return None
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def build_record(slug: str, rows: list[dict]) -> dict:
    """Build a CSV-side per-industry record. JSON-side topics live separately."""
    master_rows = []
    for r in rows:
        master_rows.append({
            "sweep":                    r["sweep"],
            "service":                  r["service"],
            "industry":                 r["industry"],
            "winner_keyword":           r["winner_keyword"],
            "winner_volume":            _num(r["winner_volume"]),
            "winner_cpc":               _num(r["winner_cpc"]),
            "winner_difficulty":        _num(r["winner_difficulty"]),
            "winner_traffic_potential": _num(r["winner_traffic_potential"]),
            "winner_source":            r["winner_source"] or None,
            "nonzero_count":            _num(r["nonzero_count"]),
            "total_volume":             _num(r["total_volume"]),
            "reason":                   r["reason"],
            "all_keywords": [
                {"keyword": kw, "sv": sv, "source": src}
                for (kw, sv, src) in parse_kw(r["all_keywords"])
            ],
        })

    return {
        "industry": slug,
        "master_core_data": {
            "path":      str(CSV_PATH),
            "row_count": len(master_rows),
            "rows":      master_rows,
        },
    }
