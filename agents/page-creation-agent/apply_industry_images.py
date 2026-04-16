"""Wire CDN-hosted industry images into src/data/trades/*.json.

Classifies each trade JSON file by slug against 16 new industries and patches:
  heroSideImg        <- {industry}/trade-banner.jpg
  phoneSectionImg    <- {industry}/sec-image.jpg
  features[0].img    <- {industry}/content-5.jpg
  features[1].img    <- {industry}/content-3.jpg
  features[2].img    <- {industry}/ai-office.jpg
  features[3].img    <- {industry}/ai-msg.jpg
  features[4].img    <- {industry}/improve-customer.jpg

Usage:
  uv run python3 apply_industry_images.py --dry-run
  uv run python3 apply_industry_images.py --apply
  uv run python3 apply_industry_images.py --apply --industry hvac
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
URL_MAP_PATH = SCRIPT_DIR / "industry_images.json"
TRADES_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/trades")

SLOT_TO_FIELD = {
    "trade-banner": "heroSideImg",
    "sec-image": "phoneSectionImg",
}
FEATURE_SLOT_ORDER = ["content-5", "content-3", "ai-office", "ai-msg", "improve-customer"]

CLASSIFY_RULES = [
    ("arborists", [r"^arborist", r"arborists", r"software-for-arborists"]),
    ("carpet-cleaners", [r"^carpet-", r"software-for-carpet-cleaners"]),
    ("carpenters", [r"^carpenter", r"^carpentry"]),
    ("concreting", [r"^concret", r"concrete-contractor"]),
    ("fencing", [
        r"^fenc",
        r"^fence-contractor",
        r"^fencing",
        r"ai-marketing-for-fence-contractor",
        r"crm-for-fencing-business",
        r"bid-tracking-software-for-fencing-contractors",
    ]),
    ("flooring", [r"^flooring", r"^ai-flooring", r"^commercial-flooring", r"^retail-flooring"]),
    ("handyman", [r"^handyman", r"^ai-handyman"]),
    ("hvac", [r"^hvac", r"air-conditioning-hvac", r"commercial-hvac"]),
    ("locksmiths", [r"^locksmith", r"after-hours-locksmith"]),
    ("mold-remediation", [r"^mold-remediation"]),
    ("outdoor-lighting", [r"^outdoor-lighting"]),
    ("paving-contractors", [r"^paving", r"software-for-paving-contractors"]),
    ("pool-services", [r"^pool-service", r"marketing-for-pool-service"]),
    ("water-damage-restoration", [r"^water-damage-restoration"]),
    ("window-cleaners", [r"^window-cleaner"]),
    # tradies is last — prefix `tradie` is broad, keep catch-all at the end
    ("tradies", [r"^tradie", r"^tradies", r"invoicing-software-for-tradies"]),
]

COMPILED = [(ind, [re.compile(p) for p in pats]) for ind, pats in CLASSIFY_RULES]


def classify(stem: str) -> str | None:
    for ind, patterns in COMPILED:
        for p in patterns:
            if p.search(stem):
                return ind
    return None


def patch_json(path: Path, images: dict, dry_run: bool) -> tuple[bool, str]:
    data = json.loads(path.read_text())
    changed = False
    notes = []

    for slot, field in SLOT_TO_FIELD.items():
        url = images.get(slot)
        if url and data.get(field) != url:
            data[field] = url
            changed = True

    features = data.get("features") or []
    for i, slot in enumerate(FEATURE_SLOT_ORDER):
        url = images.get(slot)
        if not url:
            continue
        if i >= len(features):
            notes.append(f"features[{i}] missing (len={len(features)})")
            continue
        if not isinstance(features[i], dict):
            notes.append(f"features[{i}] not a dict")
            continue
        if features[i].get("img") != url:
            features[i]["img"] = url
            changed = True

    if changed and not dry_run:
        path.write_text(json.dumps(data, indent=2) + "\n")

    return changed, "; ".join(notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Report only, no writes")
    parser.add_argument("--apply", action="store_true", help="Write changes to disk")
    parser.add_argument("--industry", help="Only process files classified to this industry")
    parser.add_argument("--verbose", action="store_true", help="Print every file")
    args = parser.parse_args()

    if not args.dry_run and not args.apply:
        parser.error("pick --dry-run or --apply")

    url_map = json.loads(URL_MAP_PATH.read_text())
    files = sorted(TRADES_DIR.glob("*.json"))
    print(f"Scanning {len(files)} files against {len(COMPILED)} industry rules")

    by_industry = {}
    unmatched = []
    patched = 0
    notes_all = []

    for f in files:
        ind = classify(f.stem)
        if ind is None:
            unmatched.append(f.stem)
            continue
        if args.industry and ind != args.industry:
            continue
        by_industry.setdefault(ind, []).append(f.stem)
        images = url_map.get(ind)
        if not images:
            notes_all.append(f"{f.name}: industry={ind} but no URLs in map")
            continue
        changed, notes = patch_json(f, images, dry_run=args.dry_run)
        if changed:
            patched += 1
        if notes:
            notes_all.append(f"{f.name}: {notes}")
        if args.verbose:
            mark = "PATCH" if changed else "same "
            print(f"  [{mark}] {ind:25s} {f.name}")

    print("\nClassification counts:")
    for ind in sorted(by_industry):
        print(f"  {ind:25s} {len(by_industry[ind])}")
    print(f"  {'UNMATCHED':25s} {len(unmatched)}")

    if notes_all:
        print("\nNotes:")
        for n in notes_all[:30]:
            print(f"  {n}")
        if len(notes_all) > 30:
            print(f"  ... {len(notes_all) - 30} more")

    if unmatched and args.verbose:
        print("\nUnmatched:")
        for u in unmatched:
            print(f"  {u}")

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"\n{mode}: {patched} file(s) would be/was changed")


if __name__ == "__main__":
    main()
