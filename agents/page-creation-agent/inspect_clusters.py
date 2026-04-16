"""Inspect individual topic clusters by rank.

Usage:
  uv run python3 inspect_clusters.py --row N       # inspect cluster at global rank N (1-indexed)
  uv run python3 inspect_clusters.py --row N-M     # inspect clusters from rank N to M
  uv run python3 inspect_clusters.py --row all     # inspect every cluster

Output: pretty-printed JSON per row, blank-line separated.
Each row includes:
  - Cluster core: industry, subtopic, page_topic, slug, combined_sv, sophie_services
  - Full variants (keyword + sv)
  - Rank info: rank_global, rank_within_industry
"""
import argparse
import json
import sys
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


def compute_rank_within_industry(cluster: dict, flat: list) -> tuple:
    industry = cluster["industry"]
    same_industry = [c for c in flat if c["industry"] == industry]
    same_industry.sort(key=lambda c: c["combined_sv"], reverse=True)
    for i, c in enumerate(same_industry, start=1):
        if c["slug"] == cluster["slug"]:
            return i, len(same_industry)
    return 0, len(same_industry)


def build_row_detail(cluster: dict, rank_global: int, flat: list) -> dict:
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
        detail = build_row_detail(cluster, rank, flat)
        outputs.append(json.dumps(detail, indent=2, ensure_ascii=False))

    print("\n\n".join(outputs))


if __name__ == "__main__":
    main()
