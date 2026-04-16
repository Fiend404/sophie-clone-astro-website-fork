"""Regenerate report.html from current core_industries/*-existing-topics.json files.

Produces three sections matching the previous report layout:
  1. Industry Summary      - master rows, subtopics, clusters, total SV per industry
  2. Sophie Service Coverage - clusters mapped and total SV per Sophie service
  3. All Clusters          - sorted by combined SV desc with expandable keyword variants

Usage:
  uv run python3 build_report.py
  uv run python3 build_report.py --input-dir {{dir}} --output {{path}}
  uv run python3 build_report.py --jsonl clusters.jsonl   # also export flat JSONL
"""
import argparse
import html
import json
from collections import defaultdict
from pathlib import Path

DEFAULT_INPUT = Path(__file__).resolve().parent / "core_industries"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "report.html"


def esc(s) -> str:
    return html.escape(str(s))


def fmt(n: int) -> str:
    return f"{n:,}"


def load_industries(in_dir: Path) -> list[dict]:
    industries = []
    for path in sorted(in_dir.glob("*-existing-topics.json")):
        with open(path) as f:
            industries.append(json.load(f))
    return industries


def industry_summary_row(data: dict) -> tuple[str, int, int, int, int]:
    master = data.get("master_core_data", {})
    master_rows = master.get("row_count") or len(master.get("rows", []))
    subs = (data.get("topic_clusters") or {}).get("subtopics", []) or []
    clusters = sum(len(s.get("clusters", [])) for s in subs)
    total_sv = sum(c.get("combined_sv", 0) for s in subs for c in s.get("clusters", []))
    return data.get("industry", ""), master_rows, len(subs), clusters, total_sv


def flatten_clusters(industries: list[dict]) -> list[dict]:
    flat = []
    for d in industries:
        ind = d.get("industry", "")
        for s in (d.get("topic_clusters") or {}).get("subtopics", []) or []:
            subtopic = s.get("subtopic", "")
            services = s.get("sophie_services", []) or []
            for c in s.get("clusters", []) or []:
                flat.append({
                    "industry": ind,
                    "subtopic": subtopic,
                    "services": services,
                    "page_topic": c.get("page_topic", ""),
                    "slug": c.get("slug", ""),
                    "combined_sv": c.get("combined_sv", 0),
                    "variants": c.get("variants", []) or [],
                })
    flat.sort(key=lambda x: x["combined_sv"], reverse=True)
    return flat


def service_coverage(flat: list[dict]) -> list[tuple[str, dict]]:
    counts: dict[str, dict] = defaultdict(lambda: {"clusters": 0, "sv": 0})
    for c in flat:
        for svc in c["services"]:
            counts[svc]["clusters"] += 1
            counts[svc]["sv"] += c["combined_sv"]
    return sorted(counts.items(), key=lambda x: (-x[1]["clusters"], -x[1]["sv"]))


CSS = """body { font-family: -apple-system, BlinkMacSystemFont, system-ui, sans-serif; max-width: 1600px; margin: 0 auto; padding: 2rem; color: #1a1a1a; line-height: 1.5; }
h1 { border-bottom: 2px solid #1a1a1a; padding-bottom: 0.5rem; }
h2 { margin-top: 2.5rem; color: #2c5282; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0; font-size: 0.875rem; table-layout: auto; }
th, td { text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
th { background: #f7fafc; font-weight: 600; position: sticky; top: 0; z-index: 10; }
tbody tr:hover { background: #fafcff; }
.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.tag { display: inline-block; background: #edf2f7; border-radius: 3px; padding: 0.1rem 0.4rem; margin: 0.1rem 0.1rem 0.1rem 0; font-size: 0.7rem; font-family: ui-monospace, monospace; white-space: nowrap; }
.slug { font-family: ui-monospace, monospace; font-size: 0.78rem; color: #555; white-space: nowrap; }
.variants-details summary { cursor: pointer; user-select: none; color: #2c5282; font-size: 0.82rem; list-style: none; }
.variants-details summary::-webkit-details-marker { display: none; }
.variants-details summary::before { content: "\u25B6 "; display: inline-block; transition: transform 0.15s; font-size: 0.7rem; }
.variants-details[open] summary::before { transform: rotate(90deg); }
.variants-details[open] summary { font-weight: 600; }
.variants-list { font-size: 0.8rem; color: #444; margin: 0.4rem 0 0 1rem; padding: 0; list-style: none; border-left: 2px solid #e2e8f0; padding-left: 0.75rem; }
.variants-list li { padding: 0.15rem 0; font-family: ui-monospace, monospace; }
.variants-list .sv { color: #888; margin-left: 0.5rem; }
nav { background: #f7fafc; padding: 0.75rem 1rem; border-radius: 4px; margin: 1rem 0 2rem; position: sticky; top: 0; z-index: 20; }
nav a { margin-right: 1.5rem; color: #2c5282; text-decoration: none; font-weight: 500; }
nav a:hover { text-decoration: underline; }
tbody tr:has(details[open]) { background: #f7fafc; }
.industry-cell { font-weight: 600; white-space: nowrap; }
.subtopic-cell { color: #555; white-space: nowrap; }
.page-topic-cell { font-weight: 500; }"""


def render_industry_summary(rows: list[tuple[str, int, int, int, int]], skipped: list[str]) -> str:
    body = []
    for ind, master, subs, clusters, sv in rows:
        body.append(
            f"<tr>"
            f"<td class='industry-cell'>{esc(ind)}</td>"
            f"<td class='num'>{fmt(master)}</td>"
            f"<td class='num'>{fmt(subs)}</td>"
            f"<td class='num'>{fmt(clusters)}</td>"
            f"<td class='num'>{fmt(sv)}</td>"
            f"</tr>"
        )
    totals = (
        sum(r[1] for r in rows),
        sum(r[2] for r in rows),
        sum(r[3] for r in rows),
        sum(r[4] for r in rows),
    )
    body.append(
        f"<tr><td><strong>Total</strong></td>"
        f"<td class='num'><strong>{fmt(totals[0])}</strong></td>"
        f"<td class='num'><strong>{fmt(totals[1])}</strong></td>"
        f"<td class='num'><strong>{fmt(totals[2])}</strong></td>"
        f"<td class='num'><strong>{fmt(totals[3])}</strong></td></tr>"
    )
    skipped_html = (
        f"<p><em>Skipped (master already comprehensive): {esc(', '.join(skipped))}</em></p>"
        if skipped else ""
    )
    return (
        "<h2 id='summary'>Industry Summary</h2>"
        "<table><thead><tr>"
        "<th>Industry</th>"
        "<th class='num'>Master rows</th>"
        "<th class='num'>Subtopics</th>"
        "<th class='num'>Clusters</th>"
        "<th class='num'>Total SV</th>"
        "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>"
        + skipped_html
    )


def render_service_coverage(coverage: list[tuple[str, dict]]) -> str:
    rows = []
    for svc, v in coverage:
        rows.append(
            f"<tr>"
            f"<td><span class='tag'>{esc(svc)}</span></td>"
            f"<td class='num'>{fmt(v['clusters'])}</td>"
            f"<td class='num'>{fmt(v['sv'])}</td>"
            f"</tr>"
        )
    return (
        "<h2 id='coverage'>Sophie Service Coverage</h2>"
        "<table><thead><tr>"
        "<th>Sophie service</th>"
        "<th class='num'>Clusters mapped</th>"
        "<th class='num'>Total SV</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def render_variants(variants: list[dict]) -> str:
    n = len(variants)
    label = "keyword" if n == 1 else "keywords"
    items = "".join(
        f'<li>{esc(v.get("keyword", ""))}<span class="sv">{v.get("sv", 0)}</span></li>'
        for v in variants
    )
    return (
        f'<details class="variants-details">'
        f'<summary>{n} {label}</summary>'
        f'<ul class="variants-list">{items}</ul>'
        f'</details>'
    )


def render_clusters_table(flat: list[dict]) -> str:
    rows = []
    for c in flat:
        tags = "".join(f'<span class="tag">{esc(s)}</span>' for s in c["services"])
        rows.append(
            f"<tr>"
            f"<td class='industry-cell'>{esc(c['industry'])}</td>"
            f"<td class='subtopic-cell'>{esc(c['subtopic'])}</td>"
            f"<td>{tags}</td>"
            f"<td class='page-topic-cell'>{esc(c['page_topic'])}</td>"
            f"<td class='slug'>{esc(c['slug'])}</td>"
            f"<td class='num'>{fmt(c['combined_sv'])}</td>"
            f"<td>{render_variants(c['variants'])}</td>"
            f"</tr>"
        )
    return (
        "<h2 id='clusters'>All Clusters (sorted by combined SV desc)</h2>"
        "<table><thead><tr>"
        "<th>Industry</th>"
        "<th>Subtopic</th>"
        "<th>Sophie services</th>"
        "<th>Page topic</th>"
        "<th>Slug</th>"
        "<th class='num'>Combined SV</th>"
        "<th>Keywords</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def build_html(industries: list[dict]) -> str:
    stats = [industry_summary_row(d) for d in industries]
    stats.sort(key=lambda r: r[4], reverse=True)
    expanded = [r for r in stats if r[2] > 0]
    skipped = [r[0] for r in stats if r[2] == 0]

    flat = flatten_clusters(industries)
    coverage = service_coverage(flat)

    header = (
        f"<p>{len(expanded)} industries expanded \u2022 "
        f"{sum(r[2] for r in expanded)} subtopics \u2022 "
        f"{sum(r[3] for r in expanded)} canonical clusters \u2022 "
        f"{fmt(sum(r[4] for r in expanded))} total combined SV</p>"
    )

    nav = (
        "<nav>"
        "<a href='#summary'>Industry Summary</a>"
        "<a href='#coverage'>Service Coverage</a>"
        "<a href='#clusters'>All Clusters</a>"
        "</nav>"
    )

    return (
        "<!DOCTYPE html><html><head>"
        "<meta charset='utf-8'>"
        "<title>Sophie Topic Clusters Report</title>"
        f"<style>\n{CSS}\n</style>"
        "</head><body>"
        "<h1>Sophie Topic Clusters Report</h1>"
        + header
        + nav
        + render_industry_summary(expanded, skipped)
        + render_service_coverage(coverage)
        + render_clusters_table(flat)
        + "</body></html>"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--jsonl",
        type=Path,
        default=Path(__file__).resolve().parent / "clusters.jsonl",
        help="Path to JSONL export (one cluster per line). Default: clusters.jsonl alongside report.html",
    )
    parser.add_argument("--no-jsonl", action="store_true", help="Skip JSONL export")
    args = parser.parse_args()

    industries = load_industries(args.input_dir)
    if not industries:
        raise SystemExit(f"No *-existing-topics.json files found in {args.input_dir}")

    html_out = build_html(industries)
    args.output.write_text(html_out, encoding="utf-8")

    stats = [industry_summary_row(d) for d in industries]
    expanded = [r for r in stats if r[2] > 0]
    print(f"Wrote {args.output}")
    print(
        f"  {len(expanded)} industries, "
        f"{sum(r[2] for r in expanded)} subtopics, "
        f"{sum(r[3] for r in expanded)} clusters, "
        f"{fmt(sum(r[4] for r in expanded))} total SV"
    )

    if not args.no_jsonl:
        flat = flatten_clusters(industries)
        with args.jsonl.open("w", encoding="utf-8") as f:
            for c in flat:
                f.write(json.dumps({
                    "industry": c["industry"],
                    "subtopic": c["subtopic"],
                    "sophie_services": c["services"],
                    "page_topic": c["page_topic"],
                    "slug": c["slug"],
                    "combined_sv": c["combined_sv"],
                    "variants": c["variants"],
                }, ensure_ascii=False) + "\n")
        print(f"Wrote {args.jsonl} ({len(flat)} clusters)")


if __name__ == "__main__":
    main()
