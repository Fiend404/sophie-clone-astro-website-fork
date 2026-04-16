"""Build core_industries/{industry}-existing-topics.json via Kimi-k2.5 (OpenRouter) for one or many industries.

Usage:
  uv run --with openai python3 run_kimi_build_core.py --industry locksmiths
  uv run --with openai python3 run_kimi_build_core.py --industries locksmiths,plumbers
  uv run --with openai python3 run_kimi_build_core.py --all
"""
import argparse
import json
import time
from pathlib import Path

from openai import OpenAI

INDUSTRIES = [
    "appliance-repair", "arborists", "auto-detailing", "carpet-cleaners",
    "cleaning-services", "electricians", "junk-removal", "landscapers",
    "lawn-care", "locksmiths", "mold-remediation", "outdoor-lighting",
    "painters", "paving-contractors", "pest-control", "plumbers",
    "pool-services", "pressure-washing", "roofers", "solar-installers",
    "tradies", "water-damage-restoration", "window-cleaners",
]

CSV_PATH = Path("/Users/jasper/Desktop/sophie/website/15th-april/page-opportunities-final.csv")
OUT_DIR = Path("/Users/jasper/Desktop/sophie/agents/expand_csv_agent/page-opportunities-final/core_industries")

API_KEY = "sk-RtzofKhGiDo865NFOTSkSFg4xW4iETNBdhKEReVZURCLZmB2"
BASE_URL = "https://api.moonshot.ai/v1"
MODEL = "kimi-k2.5"

SCHEMA_TEMPLATE = {
    "industry": "<kebab-case slug>",
    "master_core_data": {
        "path": str(CSV_PATH),
        "row_count": "<int>",
        "rows": [
            {
                "sweep": "existing | new-pages",
                "service": "<kebab-case service slug>",
                "industry": "<kebab-case slug>",
                "winner_keyword": "<string>",
                "winner_volume": "<int>",
                "winner_cpc": "<number | null>",
                "winner_difficulty": "<int | null>",
                "winner_traffic_potential": "<int | null>",
                "winner_source": "<string | null>",
                "nonzero_count": "<int>",
                "total_volume": "<int>",
                "reason": "<string>",
                "all_keywords": [
                    {"keyword": "<phrase>", "sv": "<numeric string>", "source": "<ahrefs|dfs|empty>"}
                ],
            }
        ],
    },
}

PROMPT_TEMPLATE = """You are a strict CSV-to-JSON transformer. No commentary, no markdown fences.

INPUT CSV (page-opportunities-final.csv):
```csv
{csv_content}
```

TASK: Produce ONE JSON object for industry slug "{industry}" matching this schema EXACTLY:
```json
{schema}
```

Rules:
- Filter rows where the industry column equals "{industry}". Include BOTH sweep values (existing AND new-pages).
- master_core_data.path = "{csv_path}"
- master_core_data.row_count = number of matching rows
- For each matching CSV row build one object inside master_core_data.rows[].
- Parse the all_keywords cell ("kw1:vol1(source1); kw2:vol2(source2); ...") into a list of {{keyword, sv, source}} objects. sv stays as a numeric string. If a chunk lacks a (source) suffix, use "" for source.
- Numeric fields (winner_volume, winner_cpc, winner_difficulty, winner_traffic_potential, nonzero_count, total_volume) become JSON numbers; empty CSV cells become null.
- winner_source becomes null if empty. reason stays a string ("" if empty).
- Output ONLY the raw JSON object — no ```json fence, no prose."""


def call_kimi(client: OpenAI, prompt: str) -> str:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        max_tokens=64000,
    )
    return response.choices[0].message.content


def strip_fence(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.rsplit("```", 1)[0]
    return raw.strip()


def build_industry(client: OpenAI, csv_content: str, industry: str) -> dict:
    prompt = PROMPT_TEMPLATE.format(
        csv_content=csv_content,
        industry=industry,
        schema=json.dumps(SCHEMA_TEMPLATE, indent=2),
        csv_path=str(CSV_PATH),
    )
    raw = call_kimi(client, prompt)
    cleaned = strip_fence(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        debug_path = OUT_DIR / f"_debug_{industry}_raw.txt"
        debug_path.write_text(raw)
        raise


def parse_industries(args: argparse.Namespace) -> list[str]:
    if args.all:
        return list(INDUSTRIES)
    if args.industry:
        return [args.industry]
    if args.industries:
        return [s.strip() for s in args.industries.split(",") if s.strip()]
    raise SystemExit("Must pass --industry, --industries A,B,C, or --all")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--industry", choices=INDUSTRIES, help="Single industry slug")
    g.add_argument("--industries", help="Comma-separated industry slugs")
    g.add_argument("--all", action="store_true", help=f"All {len(INDUSTRIES)} industries")
    parser.add_argument("--dry-run", action="store_true", help="Print JSON to stdout, do not write")
    args = parser.parse_args()

    if not (args.industry or args.industries or args.all):
        parser.print_help()
        return

    industries = parse_industries(args)
    csv_content = CSV_PATH.read_text()
    client = OpenAI(base_url=BASE_URL, api_key=API_KEY)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    errors = 0
    for i, industry in enumerate(industries, 1):
        start = time.time()
        print(f"\n[{i}/{len(industries)}] industry {industry} ->", flush=True)
        try:
            data = build_industry(client, csv_content, industry)
        except Exception as e:
            print(f"  EXCEPTION: {e}", flush=True)
            errors += 1
            continue

        rows = data.get("master_core_data", {}).get("rows", [])
        duration = round(time.time() - start, 1)

        if args.dry_run:
            print(json.dumps(data, indent=2))
        else:
            out_path = OUT_DIR / f"{industry}-existing-topics.json"
            out_path.write_text(json.dumps(data, indent=2))
            print(f"  OK | rows={len(rows)} | {duration}s | wrote {out_path.name}", flush=True)

    print("\n-- summary --")
    print(f"industries: {len(industries)}")
    print(f"errors:     {errors}")


if __name__ == "__main__":
    main()
