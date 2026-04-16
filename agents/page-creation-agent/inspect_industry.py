"""Emit the sub-service context for an industry landing page.

Called by the /write-industry-page slash command. Parses every JSON in
/Users/jasper/Desktop/sophie/website/src/data/trades/, groups slugs by
industry via keyword regex, then prints the cluster for the requested
industry as JSON to stdout.

Usage:
    uv run python3 inspect_industry.py --industry plumbing
    uv run python3 inspect_industry.py --list
"""
import argparse
import json
import re
import sys
from pathlib import Path

TRADES_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/trades")

TRADE_PATTERNS = [
    ("plumbing",          r"plumb(er|ing|ers)?"),
    ("electrical",        r"electric(ian|ians|al)?"),
    ("hvac",              r"hvac|air-condition"),
    ("pest-control",      r"pest-control|pest-"),
    ("landscaping",       r"landscap"),
    ("lawn-care",         r"lawn-care|lawn-"),
    ("cleaning",          r"cleaning|carpet-cleaner"),
    ("roofing",           r"roofer|roofing"),
    ("handyman",          r"handyman"),
    ("painting",          r"painter|painting"),
    ("carpentry",         r"carpent"),
    ("concrete-paving",   r"concret|paving"),
    ("flooring",          r"flooring"),
    ("fencing",           r"fenc(e|ing)"),
    ("locksmith",         r"locksmith"),
    ("junk-removal",      r"junk-removal"),
    ("pool-service",      r"pool-"),
    ("pressure-washing",  r"pressure-washing"),
    ("mold-water-damage", r"mold-|water-damage"),
    ("window-cleaning",   r"window-cleaner"),
    ("appliance-repair",  r"appliance-repair"),
    ("solar",             r"solar"),
    ("auto-detailing",    r"auto-detail"),
    ("arborist",          r"arborist|tree-"),
]

INDUSTRY_LABELS = {
    "plumbing": "Plumbing",
    "electrical": "Electrical",
    "hvac": "HVAC",
    "pest-control": "Pest Control",
    "landscaping": "Landscaping",
    "lawn-care": "Lawn Care",
    "cleaning": "Cleaning Services",
    "roofing": "Roofing",
    "handyman": "Handyman",
    "painting": "Painting",
    "carpentry": "Carpentry",
    "concrete-paving": "Concrete & Paving",
    "flooring": "Flooring",
    "fencing": "Fencing",
    "locksmith": "Locksmith",
    "junk-removal": "Junk Removal",
    "pool-service": "Pool Service",
    "pressure-washing": "Pressure Washing",
    "mold-water-damage": "Mold & Water Damage Restoration",
    "window-cleaning": "Window Cleaning",
    "appliance-repair": "Appliance Repair",
    "solar": "Solar",
    "auto-detailing": "Auto Detailing",
    "arborist": "Arborist & Tree Services",
}


def industry_of(slug: str) -> str:
    for label, pat in TRADE_PATTERNS:
        if re.search(pat, slug):
            return label
    return "other"


def build_map() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for path in sorted(TRADES_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        slug = data.get("slug")
        if not slug or "/" in slug:
            continue
        ind = industry_of(slug)
        out.setdefault(ind, []).append({
            "slug": slug,
            "heroTitle": data.get("heroTitle", ""),
            "metaDescription": data.get("metaDescription", "")[:160],
        })
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--industry", help="Industry slug (e.g. plumbing, pest-control)")
    g.add_argument("--list", action="store_true", help="Print all industries + counts")
    args = p.parse_args()

    idx = build_map()

    if args.list:
        rows = [{"slug": k, "label": INDUSTRY_LABELS.get(k, k), "count": len(v)}
                for k, v in idx.items() if k in INDUSTRY_LABELS]
        rows.sort(key=lambda r: -r["count"])
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return

    if args.industry not in INDUSTRY_LABELS:
        print(json.dumps({"error": f"unknown industry '{args.industry}'",
                          "valid": sorted(INDUSTRY_LABELS)}, indent=2))
        sys.exit(1)

    sub_services = idx.get(args.industry, [])
    cluster = {
        "slug": args.industry,
        "industryLabel": INDUSTRY_LABELS[args.industry],
        "sub_service_count": len(sub_services),
        "sub_services": sub_services,
        "allowed_sub_service_slugs": [s["slug"] for s in sub_services],
    }
    print(json.dumps(cluster, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
