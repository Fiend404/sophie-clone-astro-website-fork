"""Wire the generated industry images into all trade JSON data files.

For each /src/data/trades/*.json:
  1. detect the industry from its slug
  2. look at the 7 known image fields (heroSideImg, phoneSectionImg, features[0..4].img)
  3. for any URL that currently points at the Webflow placeholder set, swap it
     to the industry-specific Bunny CDN URL from industry_images.json

Unmapped files (e.g. air-conditioning-hvac) are listed and skipped untouched.

Usage:
  uv run python3 wireup_trade_images.py --dry-run
  uv run python3 wireup_trade_images.py
  uv run python3 wireup_trade_images.py --slug pest-control-business-software --dry-run
"""
import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
DEFAULT_TRADES_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/trades")
DEFAULT_URL_MAP = SCRIPT_DIR / "industry_images.json"

URL_TO_SLOT = {
    "trade-ele-bnr": "trade-banner",
    "ele-sec-image": "sec-image",
    "Content%205": "content-5",
    "Content%203": "content-3",
    "ai-office": "ai-office",
    "ai-msg": "ai-msg",
    "improve%20customer": "improve-customer",
}

INDUSTRY_KEYWORDS = [
    ("appliance-repair", "appliance-repair"),
    ("auto-detailing", "auto-detailing"),
    ("cleaning-services", "cleaning-services"),
    ("cleaners", "cleaning-services"),
    ("pest-control", "pest-control"),
    ("pressure-washing", "pressure-washing"),
    ("solar-installers", "solar-installers"),
    ("solar-installer", "solar-installers"),
    ("junk-removal", "junk-removal"),
    ("lawn-care", "lawn-care"),
    ("landscapers", "landscapers"),
    ("landscaper", "landscapers"),
    ("electricians", "electricians"),
    ("electrician", "electricians"),
    ("plumbers", "plumbers"),
    ("plumber", "plumbers"),
    ("painters", "painters"),
    ("painter", "painters"),
    ("roofers", "roofers"),
    ("roofer", "roofers"),
]


def detect_industry(slug: str) -> str | None:
    for kw, industry in INDUSTRY_KEYWORDS:
        if kw in slug:
            return industry
    return None


def url_to_slot(url: str) -> str | None:
    for key, slot in URL_TO_SLOT.items():
        if key in url:
            return slot
    return None


def rewrite_file(path: Path, url_map: dict, dry_run: bool) -> dict:
    data = json.loads(path.read_text())
    slug = data.get("slug", path.stem)
    industry = detect_industry(slug)
    result = {"file": path.name, "slug": slug, "industry": industry, "changes": [], "skipped": []}

    if industry is None:
        result["skipped"].append("no industry keyword match")
        return result
    industry_urls = url_map.get(industry)
    if not industry_urls:
        result["skipped"].append(f"url map has no entry for '{industry}'")
        return result

    def maybe_swap(old_url, field_label):
        if not isinstance(old_url, str):
            return old_url
        slot = url_to_slot(old_url)
        if slot is None:
            return old_url
        new_url = industry_urls.get(slot)
        if not new_url:
            result["skipped"].append(f"{field_label}: no '{slot}' url for {industry}")
            return old_url
        if old_url == new_url:
            return old_url
        result["changes"].append({"field": field_label, "slot": slot, "old": old_url, "new": new_url})
        return new_url

    if "heroSideImg" in data:
        data["heroSideImg"] = maybe_swap(data["heroSideImg"], "heroSideImg")
    if "phoneSectionImg" in data:
        data["phoneSectionImg"] = maybe_swap(data["phoneSectionImg"], "phoneSectionImg")
    for i, feat in enumerate(data.get("features", []) or []):
        if isinstance(feat, dict) and "img" in feat:
            feat["img"] = maybe_swap(feat["img"], f"features[{i}].img")

    if result["changes"] and not dry_run:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    return result


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--trades-dir", default=str(DEFAULT_TRADES_DIR), help="Directory of trade JSON files")
    parser.add_argument("--url-map", default=str(DEFAULT_URL_MAP), help="Path to industry_images.json")
    parser.add_argument("--dry-run", action="store_true", help="Print planned changes without writing")
    parser.add_argument("--slug", help="Process only this slug (file stem) — useful for debugging")

    args = parser.parse_args()

    trades_dir = Path(args.trades_dir)
    if not trades_dir.is_dir():
        print(f"Error: trades dir not found: {trades_dir}")
        sys.exit(1)

    url_map_path = Path(args.url_map)
    if not url_map_path.exists():
        print(f"Error: url map not found: {url_map_path}")
        sys.exit(1)
    url_map = json.loads(url_map_path.read_text())

    files = sorted(trades_dir.glob("*.json"))
    if args.slug:
        files = [f for f in files if f.stem == args.slug]
        if not files:
            print(f"No file found for slug '{args.slug}'")
            sys.exit(1)

    updated_count = 0
    unchanged_count = 0
    skipped = []
    per_industry: dict[str, int] = {}

    for f in files:
        r = rewrite_file(f, url_map, args.dry_run)
        if r["industry"]:
            per_industry[r["industry"]] = per_industry.get(r["industry"], 0) + 1
        if r["skipped"] and not r["changes"]:
            skipped.append((r["file"], r["skipped"]))
            continue
        if r["changes"]:
            updated_count += 1
            if args.dry_run:
                print(f"[{r['industry']}] {r['file']}")
                for c in r["changes"]:
                    print(f"  {c['field']:22s} ({c['slot']:18s}) -> {c['new']}")
        else:
            unchanged_count += 1

    print()
    print("=" * 60)
    print("SUMMARY" + (" (dry run)" if args.dry_run else ""))
    print("=" * 60)
    print(f"Total files:    {len(files)}")
    print(f"{'Would update' if args.dry_run else 'Updated'}:  {updated_count}")
    print(f"Unchanged:      {unchanged_count}")
    print(f"Skipped:        {len(skipped)}")
    print()
    print("Per industry:")
    for ind, n in sorted(per_industry.items()):
        print(f"  {ind:20s} {n}")

    if skipped:
        print()
        print("Skipped files:")
        for name, reasons in skipped:
            print(f"  {name}: {'; '.join(reasons)}")


if __name__ == "__main__":
    main()
