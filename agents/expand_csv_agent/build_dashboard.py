"""Build a self-contained dashboard.html for viewing proposed page clusters.

Renders cluster records from all_records.jsonl as a single filterable table in
a static HTML file. Client opens via double-click (no server needed). Filters:
industry, Sophie service, subtopic, search, min SV.

Usage:
  uv run python3 build_dashboard.py
  uv run python3 build_dashboard.py --jsonl {{path}} --output {{path}}
"""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_JSONL = ROOT / "all_records.jsonl"
DEFAULT_OUTPUT = ROOT / "dashboard.html"


def esc(s) -> str:
    return html.escape(str(s))


def fmt(n) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n or "")


def load_records(path: Path) -> list[dict]:
    with path.open() as f:
        return [json.loads(l) for l in f if l.strip()]


CSS = """
:root { --border: #e2e8f0; --muted: #64748b; --accent: #2c5282; --accent-bg: #edf2f7; --hover: #fafcff; --row-open: #f7fafc; }
* { box-sizing: border-box; }
html, body { max-width: 100vw; overflow-x: hidden; }
body { font-family: -apple-system, BlinkMacSystemFont, system-ui, sans-serif; margin: 0; padding: 0; color: #1a1a1a; line-height: 1.5; background: #fff; }
header { padding: 1.25rem 2rem 0.5rem; border-bottom: 1px solid var(--border); }
header h1 { margin: 0 0 0.25rem; font-size: 1.35rem; }
header p { margin: 0; color: var(--muted); font-size: 0.85rem; }
.stats { display: flex; gap: 1.5rem; margin-top: 0.75rem; font-size: 0.85rem; }
.stats span b { color: var(--accent); }
.filters { position: sticky; top: 0; background: #f7fafc; border-bottom: 1px solid var(--border); padding: 0.75rem 2rem; display: flex; gap: 0.75rem; flex-wrap: wrap; z-index: 30; align-items: center; }
.filters label { display: flex; flex-direction: column; font-size: 0.7rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; gap: 0.2rem; }
.filters select, .filters input { font: inherit; font-size: 0.85rem; padding: 0.35rem 0.5rem; border: 1px solid var(--border); border-radius: 4px; background: #fff; min-width: 160px; }
.filters input[type=search] { min-width: 260px; }
.filters input[type=number] { min-width: 100px; }
.filters button { font: inherit; font-size: 0.8rem; padding: 0.45rem 0.85rem; border: 1px solid var(--border); border-radius: 4px; background: #fff; cursor: pointer; color: var(--accent); margin-top: 0.95rem; }
.filters button:hover { background: var(--accent-bg); }
.tabs { display: flex; gap: 0; padding: 0 2rem; background: #fff; border-bottom: 1px solid var(--border); }
.tabs button { font: inherit; font-size: 0.85rem; padding: 0.75rem 1.25rem; background: none; border: none; border-bottom: 2px solid transparent; cursor: pointer; color: var(--muted); }
.tabs button[aria-selected=true] { color: var(--accent); border-bottom-color: var(--accent); font-weight: 600; }
main { padding: 1rem 2rem 3rem; width: 100%; max-width: 100%; }
section[hidden] { display: none !important; }
section { overflow-x: auto; max-width: 100%; width: 100%; border: 1px solid var(--border); border-radius: 4px; background: #fff; }
table { border-collapse: collapse; width: 100%; font-size: 0.85rem; table-layout: auto; }
#cluster-table th:nth-child(n+4), #cluster-table td:nth-child(n+4) { text-align: left !important; }
td, th { overflow-wrap: anywhere; word-break: break-word; }
td .variants-list { max-width: 22rem; }
#cluster-table th:nth-child(1), #cluster-table td:nth-child(1) { min-width: 9rem; }
#cluster-table th:nth-child(2), #cluster-table td:nth-child(2) { min-width: 10rem; }
#cluster-table th:nth-child(3), #cluster-table td:nth-child(3) { min-width: 11rem; max-width: 14rem; }
#cluster-table th:nth-child(4), #cluster-table td:nth-child(4) { min-width: 13rem; }
#cluster-table th:nth-child(5), #cluster-table td:nth-child(5) { min-width: 14rem; }
#cluster-table th:nth-child(6), #cluster-table td:nth-child(6) { min-width: 6rem; }
#cluster-table th:nth-child(7), #cluster-table td:nth-child(7) { min-width: 7rem; }
#cluster-table th.spacer, #cluster-table td.spacer { width: 100%; min-width: 0 !important; max-width: none !important; padding: 0; border-bottom: 1px solid var(--border); background: transparent; }
th, td { text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid var(--border); vertical-align: top; }
th { background: #f7fafc; font-weight: 600; position: sticky; top: 50px; z-index: 10; white-space: nowrap; }
tbody tr:hover { background: var(--hover); }
tbody tr[hidden] { display: none; }
tbody tr:has(details[open]) { background: var(--row-open); }
.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.tag { display: inline-block; background: var(--accent-bg); border-radius: 3px; padding: 0.1rem 0.4rem; margin: 0.1rem 0.1rem 0.1rem 0; font-size: 0.68rem; font-family: ui-monospace, monospace; white-space: nowrap; }
.slug { font-family: ui-monospace, monospace; font-size: 0.75rem; color: #555; }
.industry-cell { font-weight: 600; }
.subtopic-cell { color: #555; }
.page-topic-cell { font-weight: 500; }
.variants-details summary { cursor: pointer; user-select: none; color: var(--accent); font-size: 0.82rem; list-style: none; }
.variants-details summary::-webkit-details-marker { display: none; }
.variants-details summary::before { content: "\\25B6 "; display: inline-block; transition: transform 0.15s; font-size: 0.7rem; }
.variants-details[open] summary::before { transform: rotate(90deg); }
.variants-details[open] summary { font-weight: 600; }
.variants-list { font-size: 0.8rem; color: #444; margin: 0.4rem 0 0 1rem; padding: 0; list-style: none; border-left: 2px solid var(--border); padding-left: 0.75rem; }
.variants-list li { padding: 0.15rem 0; font-family: ui-monospace, monospace; }
.variants-list .sv { color: #888; margin-left: 0.5rem; }
.sweep-existing { background: #fefcbf; color: #744210; }
.sweep-new-pages { background: #c6f6d5; color: #22543d; }
.sweep-tag { display: inline-block; padding: 0.1rem 0.4rem; border-radius: 3px; font-size: 0.7rem; font-family: ui-monospace, monospace; }
.empty { text-align: center; padding: 2rem; color: var(--muted); }
"""

JS = """
const filters = {
  industry: document.getElementById('f-industry'),
  service: document.getElementById('f-service'),
  subtopic: document.getElementById('f-subtopic'),
  search: document.getElementById('f-search'),
  minsv: document.getElementById('f-minsv'),
};
const counts = {
  clusterVisible: document.getElementById('count-cluster'),
  svTotal: document.getElementById('count-sv'),
};

function applyFilters() {
  const ind = filters.industry.value;
  const svc = filters.service.value;
  const sub = filters.subtopic.value;
  const q = filters.search.value.trim().toLowerCase();
  const minsv = parseInt(filters.minsv.value, 10) || 0;

  let visible = 0, svSum = 0;
  for (const tr of document.querySelectorAll('#cluster-table tbody tr')) {
    const d = tr.dataset;
    const services = d.services.split('|');
    const sv = parseInt(d.sv, 10) || 0;
    const show =
      (!ind || d.industry === ind) &&
      (!svc || services.includes(svc)) &&
      (!sub || d.subtopic === sub) &&
      (!q || d.search.includes(q)) &&
      sv >= minsv;
    tr.hidden = !show;
    if (show) { visible++; svSum += sv; }
  }
  counts.clusterVisible.textContent = visible.toLocaleString();
  counts.svTotal.textContent = svSum.toLocaleString();
}

for (const el of Object.values(filters)) {
  el.addEventListener('input', applyFilters);
  el.addEventListener('change', applyFilters);
}

document.getElementById('reset').addEventListener('click', () => {
  for (const el of Object.values(filters)) el.value = '';
  applyFilters();
});

applyFilters();
"""


def render_variants(variants: list[dict]) -> str:
    n = len(variants)
    label = "keyword" if n == 1 else "keywords"
    items = "".join(
        f'<li>{esc(v.get("keyword", ""))}<span class="sv">{fmt(v.get("sv", 0))}</span></li>'
        for v in variants
    )
    return (
        f'<details class="variants-details">'
        f'<summary>{n} {label}</summary>'
        f'<ul class="variants-list">{items}</ul>'
        f'</details>'
    )


def render_cluster_table(clusters: list[dict]) -> str:
    rows = []
    clusters_sorted = sorted(clusters, key=lambda r: -r.get("combined_sv", 0))
    for c in clusters_sorted:
        services = c.get("sophie_services", []) or []
        variants = c.get("variants", []) or []
        tags = "".join(f'<span class="tag">{esc(s)}</span>' for s in services)
        search_hay = " ".join([
            c.get("industry", ""),
            c.get("subtopic", ""),
            c.get("page_topic", ""),
            c.get("slug", ""),
            " ".join(services),
            " ".join(v.get("keyword", "") for v in variants),
        ]).lower()
        rows.append(
            f"<tr "
            f"data-industry='{esc(c.get('industry',''))}' "
            f"data-subtopic='{esc(c.get('subtopic',''))}' "
            f"data-services='{esc('|'.join(services))}' "
            f"data-sv='{c.get('combined_sv', 0)}' "
            f"data-search='{esc(search_hay)}'>"
            f"<td class='industry-cell'>{esc(c.get('industry',''))}</td>"
            f"<td class='subtopic-cell'>{esc(c.get('subtopic',''))}</td>"
            f"<td>{tags}</td>"
            f"<td class='page-topic-cell'>{esc(c.get('page_topic',''))}</td>"
            f"<td class='slug'>{esc(c.get('slug',''))}</td>"
            f"<td class='num'>{fmt(c.get('combined_sv', 0))}</td>"
            f"<td>{render_variants(variants)}</td>"
            f"<td class='spacer'></td>"
            f"</tr>"
        )
    return (
        "<table id='cluster-table'><thead><tr>"
        "<th>Industry</th><th>Subtopic</th><th>Sophie services</th>"
        "<th>Page topic</th><th>Slug</th><th class='num'>Combined SV</th><th>Keywords</th>"
        "<th class='spacer'></th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def build_html(records: list[dict]) -> str:
    clusters = [r for r in records if r["record_type"] == "cluster"]

    industries = sorted({r["industry"] for r in clusters if r.get("industry")})
    subtopics = sorted({r.get("subtopic", "") for r in clusters if r.get("subtopic")})
    services_set: set[str] = set()
    for r in clusters:
        services_set.update(r.get("sophie_services", []) or [])
    services = sorted(services_set)

    def opts(values: list[str]) -> str:
        return "".join(f"<option value='{esc(v)}'>{esc(v)}</option>" for v in values)

    total_cluster_sv = sum(r.get("combined_sv", 0) for r in clusters)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Sophie Pages Dashboard</title>
<style>{CSS}</style>
</head>
<body>
<header>
  <h1>Sophie Pages Dashboard</h1>
  <p>{len(clusters)} proposed pages across {len(industries)} industries.</p>
  <div class="stats">
    <span>Pages shown: <b id="count-cluster">{len(clusters)}</b></span>
    <span>Visible SV: <b id="count-sv">{fmt(total_cluster_sv)}</b></span>
  </div>
</header>
<div class="filters">
  <label>Industry<select id="f-industry"><option value="">All</option>{opts(industries)}</select></label>
  <label>Sophie service<select id="f-service"><option value="">All</option>{opts(services)}</select></label>
  <label>Subtopic<select id="f-subtopic"><option value="">All</option>{opts(subtopics)}</select></label>
  <label>Search<input id="f-search" type="search" placeholder="keyword, slug, industry..."></label>
  <label>Min SV<input id="f-minsv" type="number" min="0" step="50" placeholder="0"></label>
  <button id="reset">Reset filters</button>
</div>
<main>
  <section id="cluster-section">
    {render_cluster_table(clusters)}
  </section>
</main>
<script>{JS}</script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--jsonl", type=Path, default=DEFAULT_JSONL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    records = load_records(args.jsonl)
    args.output.write_text(build_html(records), encoding="utf-8")
    size_kb = args.output.stat().st_size / 1024
    print(f"Wrote {args.output} ({size_kb:.1f} KB, {len(records)} records)")


if __name__ == "__main__":
    main()
