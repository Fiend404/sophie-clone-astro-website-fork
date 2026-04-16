"""Inspect individual topic clusters by rank.

Usage:
  uv run python3 inspect.py --row N           # inspect cluster at global rank N (1-indexed)
  uv run python3 inspect.py --row N-M         # inspect clusters from rank N to M
  uv run python3 inspect.py --row all         # inspect every cluster

Output: pretty-printed JSON per row, blank-line separated.
Each row includes:
  - Cluster core: industry, subtopic, page_topic, slug, combined_sv, sophie_services
  - Full variants (keyword + sv)
  - Rank info: rank_global, rank_within_industry, industries_ranked
  - Related master_core_data rows (existing Sophie pages that already cover any
    of this cluster's keywords)
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def load_industries(in_dir: Path) -> list:
    industries = []
    for path in sorted(in_dir.glob("*-existing-topics.json")):
        with open(path) as f:
            data = json.load(f)
        industries.append({"path": str(path), "data": data})
    return industries


def build_flat_clusters(industries: list) -> list:
    flat = []
    for entry in industries:
        data = entry["data"]
        industry = data.get("industry", "")
        tc = data.get("topic_clusters")
        if not tc:
            continue
        for sub in tc.get("subtopics", []):
            for cluster in sub.get("clusters", []):
                flat.append({
                    "industry": industry,
                    "subtopic": sub.get("subtopic", ""),
                    "sophie_services": sub.get("sophie_services", []),
                    "page_topic": cluster.get("page_topic", ""),
                    "slug": cluster.get("slug", ""),
                    "combined_sv": cluster.get("combined_sv", 0),
                    "variants": cluster.get("variants", []),
                })
    flat.sort(key=lambda c: c["combined_sv"], reverse=True)
    return flat


def build_master_keyword_index(industries: list) -> dict:
    """Map (industry, keyword_lower) -> list of matching master_core_data row summaries."""
    index = defaultdict(list)
    for entry in industries:
        data = entry["data"]
        industry = data.get("industry", "")
        rows = data.get("master_core_data", {}).get("rows", [])
        for row in rows:
            winner = (row.get("winner_keyword") or "").strip().lower()
            row_summary = {
                "sweep": row.get("sweep"),
                "service": row.get("service"),
                "winner_keyword": row.get("winner_keyword"),
                "winner_volume": row.get("winner_volume"),
                "reason": row.get("reason"),
            }
            all_kws = {winner} if winner else set()
            for kw in row.get("all_keywords", []):
                k = (kw.get("keyword") or "").strip().lower()
                if k:
                    all_kws.add(k)
            for k in all_kws:
                index[(industry, k)].append(row_summary)
    return index


def find_related_master(cluster: dict, master_index: dict) -> list:
    industry = cluster["industry"]
    targets = {cluster["page_topic"].strip().lower()}
    for v in cluster["variants"]:
        kw = (v.get("keyword") or "").strip().lower()
        if kw:
            targets.add(kw)

    seen = set()
    matches = []
    for kw in targets:
        for row in master_index.get((industry, kw), []):
            key = (row["sweep"], row["service"], row["winner_keyword"])
            if key in seen:
                continue
            seen.add(key)
            matches.append({**row, "matched_keyword": kw})
    matches.sort(key=lambda r: (r["service"] or "", r["sweep"] or ""))
    return matches


def compute_rank_within_industry(cluster: dict, flat: list) -> tuple:
    industry = cluster["industry"]
    same_industry = [c for c in flat if c["industry"] == industry]
    same_industry.sort(key=lambda c: c["combined_sv"], reverse=True)
    for i, c in enumerate(same_industry, start=1):
        if c["slug"] == cluster["slug"]:
            return i, len(same_industry)
    return 0, len(same_industry)


def build_row_detail(cluster: dict, rank_global: int, flat: list, master_index: dict) -> dict:
    rank_ind, total_ind = compute_rank_within_industry(cluster, flat)
    return {
        "rank_global": rank_global,
        "rank_within_industry": f"{rank_ind}/{total_ind}",
        "industry": cluster["industry"],
        "subtopic": cluster["subtopic"],
        "sophie_services": cluster["sophie_services"],
        "page_topic": cluster["page_topic"],
        "slug": cluster["slug"],
        "combined_sv": cluster["combined_sv"],
        "variant_count": len(cluster["variants"]),
        "variants": cluster["variants"],
        "related_master_rows": find_related_master(cluster, master_index),
    }


def parse_row_arg(arg: str, total: int) -> list:
    arg = arg.strip().lower()
    if arg == "all":
        return list(range(1, total + 1))
    if "-" in arg:
        a, b = arg.split("-", 1)
        start = int(a)
        end = int(b)
        if start < 1 or end > total or start > end:
            raise ValueError(f"range {arg} out of bounds (1..{total})")
        return list(range(start, end + 1))
    n = int(arg)
    if n < 1 or n > total:
        raise ValueError(f"row {n} out of bounds (1..{total})")
    return [n]


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--input-dir",
        default="/Users/jasper/Desktop/sophie/agents/expand_csv_agent/core_industries",
        help="Directory containing *-existing-topics.json files",
    )
    parser.add_argument(
        "--row",
        help="Row selector: integer N, range N-M, or 'all' (1-indexed, sorted by combined_sv desc)",
    )
    if len(sys.argv) == 1:
        parser.print_help()
        return

    args = parser.parse_args()
    if not args.row:
        parser.print_help()
        return

    industries = load_industries(Path(args.input_dir))
    flat = build_flat_clusters(industries)
    master_index = build_master_keyword_index(industries)

    if not flat:
        print(json.dumps({"error": "No clusters found"}, indent=2))
        sys.exit(1)

    try:
        rows = parse_row_arg(args.row, len(flat))
    except ValueError as e:
        print(json.dumps({"error": str(e), "available_rows": f"1..{len(flat)}"}, indent=2), file=sys.stderr)
        sys.exit(1)

    outputs = []
    for rank in rows:
        cluster = flat[rank - 1]
        detail = build_row_detail(cluster, rank, flat, master_index)
        outputs.append(json.dumps(detail, indent=2, ensure_ascii=False))

    print("\n\n".join(outputs))


if __name__ == "__main__":
    main()
