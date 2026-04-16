"""Stage filtered raw-keyword JSON per industry slug for later merge.

Reads every *_pages.json from seo-keyword-research/, applies the filter rule
(drop keywords where sv == '0', drop empty subtopics), and writes the result
to ./analysis_topics/{slug}.json.

Filename scheme mirrors core_industries/{slug}.json so the later merge step
can join on slug alone.
"""

import argparse
import json
import sys
from pathlib import Path

from _common import CSV_TO_JSON, JSON_DIR

AGENT_ROOT = Path(__file__).resolve().parent.parent
ANALYSIS_TOPICS_DIR = AGENT_ROOT / "analysis_topics"
FILTER_RULE = "sv != '0'"


def is_zero(sv: str) -> bool:
    return sv.strip() == "0"


def filter_payload(data: dict) -> list[dict]:
    filtered = []
    for sub in data["subtopics"]:
        kept = [k for k in sub["keywords"] if not is_zero(k["sv"])]
        if kept:
            filtered.append({
                "subtopic":      sub["subtopic"],
                "total_sv":      sub["total_sv"],
                "keyword_count": len(kept),
                "keywords":      kept,
            })
    return filtered


def build_record(slug: str, source_path: Path, data: dict) -> dict:
    filtered = filter_payload(data)
    return {
        "industry_slug":  slug,
        "industry":       data["industry"],
        "source_file":    str(source_path),
        "filter_rule":    FILTER_RULE,
        "total_keywords": sum(s["keyword_count"] for s in filtered),
        "subtopics":      filtered,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Stage filtered raw-keyword JSON (one per industry slug) into ./analysis_topics/.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  uv run .stage/stage_topics.py\n"
            f"\nSource folder : {JSON_DIR}\n"
            f"Output folder : {ANALYSIS_TOPICS_DIR}\n"
            f"Filter rule   : {FILTER_RULE} + drop empty subtopics\n"
            f"Industries    : {len(CSV_TO_JSON)} (one {{slug}}.json per mapped industry)"
        ),
    )
    parser.parse_args()

    if not JSON_DIR.is_dir():
        sys.exit(f"FAIL: source folder not found: {JSON_DIR}")
    ANALYSIS_TOPICS_DIR.mkdir(exist_ok=True)

    written = []
    for slug, stem in sorted(CSV_TO_JSON.items()):
        src = JSON_DIR / f"{stem}_pages.json"
        if not src.is_file():
            sys.exit(f"FAIL: source JSON missing for '{slug}': {src}")
        data = json.loads(src.read_text())
        record = build_record(slug, src, data)
        dst = ANALYSIS_TOPICS_DIR / f"{slug}-new-topics.json"
        dst.write_text(json.dumps(record, indent=2, ensure_ascii=False))
        before = sum(len(s["keywords"]) for s in data["subtopics"])
        after  = record["total_keywords"]
        written.append((dst, before, after))

    print(f"Wrote {len(written)} filtered topic files to {ANALYSIS_TOPICS_DIR}/")
    print(f"{'file':<38} {'before':>7} {'after':>6} {'dropped':>8}")
    for dst, before, after in written:
        print(f"  {dst.name:<36} {before:>7} {after:>6} {before - after:>8}")


if __name__ == "__main__":
    main()
