"""Stage one core-industry JSON file per mapped industry.

Writes {slug}.json for each of the 22 mapped industries into ./core_industries/,
containing only the CSV-side payload (industry + master_core_data with its
rows). The JSON-side raw-keyword topics stage into ./analysis_topics/ via
stage_topics.py — they are merged into the core industry file later.
"""

import argparse
import json
import sys
from pathlib import Path

from _common import (
    CSV_PATH,
    CSV_TO_JSON,
    build_record,
    load_csv_rows_by_industry,
)

AGENT_ROOT = Path(__file__).resolve().parent.parent
CORE_INDUSTRIES_DIR = AGENT_ROOT / "core_industries"


def main():
    parser = argparse.ArgumentParser(
        description="Stage one CSV-side JSON file per mapped industry into ./core_industries/.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  uv run .stage/stage_industries.py\n"
            f"\nOutput folder: {CORE_INDUSTRIES_DIR}\n"
            f"Industries staged ({len(CSV_TO_JSON)}): one {{slug}}.json per mapped industry"
        ),
    )
    parser.parse_args()

    CORE_INDUSTRIES_DIR.mkdir(exist_ok=True)
    by_industry = load_csv_rows_by_industry(CSV_PATH)

    written = []
    for slug in sorted(CSV_TO_JSON):
        rows = by_industry.get(slug)
        if not rows:
            sys.exit(f"FAIL: no CSV rows for mapped industry '{slug}'")
        record = build_record(slug, rows)
        out_path = CORE_INDUSTRIES_DIR / f"{slug}-existing-topics.json"
        out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False))
        kw_total = sum(len(r["all_keywords"]) for r in record["master_core_data"]["rows"])
        written.append((out_path, len(rows), kw_total))

    print(f"Wrote {len(written)} core-industry files to {CORE_INDUSTRIES_DIR}/")
    print(f"{'file':<40} {'rows':>5} {'csv_kws':>8}")
    for path, nrows, nkws in written:
        print(f"  {path.name:<38} {nrows:>5} {nkws:>8}")


if __name__ == "__main__":
    main()
