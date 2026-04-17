import html as html_module
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

app = FastAPI(title="Sophiie CMS")

WEBSITE_DIR = Path(__file__).parent.parent
DATA_DIR = WEBSITE_DIR / "src/data"
ARTICLES_DIR = DATA_DIR / "articles"
AUTHORS_DIR = DATA_DIR / "authors"
BODIES_DIR = DATA_DIR / "bodies"
INDUSTRIES_DIR = DATA_DIR / "industries"
SERVICES_DIR = DATA_DIR / "services"
TRADES_DIR = DATA_DIR / "trades"
PAGES_DIR = WEBSITE_DIR / "src/pages"
DIST_DIR = WEBSITE_DIR / "dist"
LINK_GRAPH_CACHE = Path(__file__).parent / "link-graph-cache.json"
CLUSTERS_FILE = WEBSITE_DIR.parent / "agents/expand_csv_agent/clusters.jsonl"

CATEGORIES = [
    "AI News & Breakthroughs",
    "Behind the Scenes",
    "Customer Stories",
    "Help & Support",
    "Smart Business",
    "Sophiie Updates",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4321", "http://localhost:4322", "http://localhost:3000", "http://cms.localhost:4321"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


# ── Helpers ──

def load_json(path: Path) -> list | dict:
    return json.loads(path.read_text()) if path.exists() else []


def save_json(path: Path, data):
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n")


def load_dir(dir_path: Path, sort_key: str | None = None) -> list:
    if not dir_path.exists():
        return []
    items = [json.loads(f.read_text()) for f in sorted(dir_path.glob("*.json"))]
    if sort_key:
        items.sort(key=lambda x: x.get(sort_key, 0))
    return items


def save_entry(dir_path: Path, slug: str, data: dict) -> None:
    dir_path.mkdir(parents=True, exist_ok=True)
    (dir_path / f"{slug}.json").write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n")


def delete_entry(dir_path: Path, slug: str) -> None:
    f = dir_path / f"{slug}.json"
    if f.exists():
        f.unlink()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def load_clusters_by_slug() -> dict[str, dict]:
    if not CLUSTERS_FILE.exists():
        return {}
    out = {}
    for line in CLUSTERS_FILE.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        out[rec["slug"]] = rec
    return out


# ── Pages ──

@app.get("/api/pages")
def list_pages():
    pages = []
    for f in sorted(PAGES_DIR.rglob("*.astro")):
        rel = f.relative_to(PAGES_DIR)
        if "[slug]" in str(rel) or "_archive" in str(rel):
            continue
        route = "/" + str(rel.with_suffix("")).replace("index", "").strip("/")
        if not route or route == "/":
            route = "/"
        pages.append({"path": route, "type": "static", "title": route})

    for a in load_dir(ARTICLES_DIR, sort_key="order"):
        pages.append({"path": f"/news/{a['slug']}", "type": "article", "title": a["title"]})

    for ind in load_dir(INDUSTRIES_DIR):
        pages.append({"path": f"/industries/{ind['slug']}", "type": "industry", "title": ind.get("gridTitle", ind["slug"])})

    for s in load_dir(SERVICES_DIR):
        pages.append({"path": f"/services/{s['slug']}", "type": "service", "title": s.get("pageTitle", s["slug"])})

    for t in load_dir(TRADES_DIR):
        pages.append({"path": f"/trade/{t['slug']}", "type": "trade", "title": t.get("pageTitle", t["slug"])})

    return {"pages": pages, "count": len(pages)}


# ── Articles ──

class ArticleUpdate(BaseModel):
    slug: str
    title: str
    category: str = ""
    subtitle: str = ""
    description: str = ""
    author: str = "Sophiie Bankeher"
    date: str = ""
    heroImg: str = ""
    toc: list = []
    relatedSlugs: list = []
    body: str = ""


def _find_body(slug: str) -> Path | None:
    for p in BODIES_DIR.rglob(f"{slug}.html"):
        return p
    return None


@app.get("/api/articles")
def list_articles():
    articles = load_dir(ARTICLES_DIR, sort_key="order")
    for a in articles:
        a["hasBody"] = _find_body(a["slug"]) is not None
    return {"articles": articles, "categories": CATEGORIES}


@app.get("/api/articles/{slug}")
def get_article(slug: str):
    path = ARTICLES_DIR / f"{slug}.json"
    if not path.exists():
        raise HTTPException(404, "Article not found")
    article = json.loads(path.read_text())
    body_path = _find_body(slug)
    article["body"] = body_path.read_text() if body_path else ""
    return article


@app.post("/api/articles")
def create_article(req: ArticleUpdate):
    if (ARTICLES_DIR / f"{req.slug}.json").exists():
        raise HTTPException(409, "Slug already exists")
    entry = req.model_dump(exclude={"body"})
    if not entry["date"]:
        entry["date"] = datetime.today().strftime("%b %d, %Y").replace(" 0", " ")
    existing = load_dir(ARTICLES_DIR, sort_key="order")
    min_order = min((a.get("order", 0) for a in existing), default=0)
    entry["order"] = min_order - 1
    save_entry(ARTICLES_DIR, req.slug, entry)
    if req.body:
        (BODIES_DIR / "general").mkdir(parents=True, exist_ok=True)
        (BODIES_DIR / "general" / f"{req.slug}.html").write_text(req.body)
    return entry


@app.put("/api/articles/{slug}")
def update_article(slug: str, req: ArticleUpdate):
    path = ARTICLES_DIR / f"{slug}.json"
    if not path.exists():
        raise HTTPException(404, "Article not found")
    prev = json.loads(path.read_text())
    entry = req.model_dump(exclude={"body"})
    entry["order"] = prev.get("order", 0)
    if req.slug != slug:
        delete_entry(ARTICLES_DIR, slug)
    save_entry(ARTICLES_DIR, req.slug, entry)
    old_body = _find_body(slug)
    if old_body and req.slug != slug:
        old_body.unlink()
    target_body = _find_body(req.slug) or (BODIES_DIR / "general" / f"{req.slug}.html")
    target_body.parent.mkdir(parents=True, exist_ok=True)
    target_body.write_text(req.body)
    return entry


@app.delete("/api/articles/{slug}")
def delete_article(slug: str):
    delete_entry(ARTICLES_DIR, slug)
    body = _find_body(slug)
    if body:
        body.unlink()
    return {"deleted": slug}


# ── Industries ──

def _crud_get_list(dir_path: Path, key: str):
    return {key: load_dir(dir_path)}


def _crud_get_one(dir_path: Path, slug: str, label: str):
    path = dir_path / f"{slug}.json"
    if not path.exists():
        raise HTTPException(404, f"{label} not found")
    return json.loads(path.read_text())


def _crud_put(dir_path: Path, slug: str, data: dict, label: str):
    path = dir_path / f"{slug}.json"
    if not path.exists():
        raise HTTPException(404, f"{label} not found")
    save_entry(dir_path, slug, data)
    return data


@app.get("/api/industries")
def list_industries():
    return _crud_get_list(INDUSTRIES_DIR, "industries")


@app.get("/api/industries/{slug}")
def get_industry(slug: str):
    return _crud_get_one(INDUSTRIES_DIR, slug, "Industry")


@app.put("/api/industries/{slug}")
def update_industry(slug: str, data: dict):
    return _crud_put(INDUSTRIES_DIR, slug, data, "Industry")


# ── Services ──

@app.get("/api/services")
def list_services():
    return _crud_get_list(SERVICES_DIR, "services")


@app.get("/api/services/{slug}")
def get_service(slug: str):
    return _crud_get_one(SERVICES_DIR, slug, "Service")


@app.put("/api/services/{slug}")
def update_service(slug: str, data: dict):
    return _crud_put(SERVICES_DIR, slug, data, "Service")


# ── Trades ──

@app.get("/api/trades")
def list_trades():
    return _crud_get_list(TRADES_DIR, "trades")


@app.get("/api/trades/{slug}")
def get_trade(slug: str):
    trade = _crud_get_one(TRADES_DIR, slug, "Trade")
    cluster = load_clusters_by_slug().get(slug)
    if cluster:
        trade["_cluster"] = cluster
    return trade


@app.put("/api/trades/{slug}")
def update_trade(slug: str, data: dict):
    data.pop("_cluster", None)
    return _crud_put(TRADES_DIR, slug, data, "Trade")


# ── Clusters (read-only keyword-research data from expand_csv_agent) ──

@app.get("/api/clusters")
def list_clusters():
    clusters_by_slug = load_clusters_by_slug()
    clusters = list(clusters_by_slug.values())
    clusters.sort(key=lambda c: c.get("combined_sv", 0), reverse=True)

    trade_slugs = {f.stem for f in TRADES_DIR.glob("*.json")}
    orphan_trade_slugs = sorted(trade_slugs - clusters_by_slug.keys())
    uncovered_slugs = sorted(clusters_by_slug.keys() - trade_slugs)

    industries: dict[str, int] = {}
    for c in clusters:
        industries[c["industry"]] = industries.get(c["industry"], 0) + 1

    return {
        "clusters": clusters,
        "orphan_trade_slugs": orphan_trade_slugs,
        "uncovered_cluster_slugs": uncovered_slugs,
        "industries": dict(sorted(industries.items(), key=lambda kv: -kv[1])),
        "stats": {
            "total_clusters": len(clusters),
            "total_trades": len(trade_slugs),
            "matched": len(clusters_by_slug.keys() & trade_slugs),
            "orphans": len(orphan_trade_slugs),
        },
    }


@app.get("/api/clusters/{slug}")
def get_cluster(slug: str):
    cluster = load_clusters_by_slug().get(slug)
    if not cluster:
        raise HTTPException(404, "Cluster not found")
    return cluster


# ── Link Graph ──

def crawl_link_graph() -> dict:
    pages = []
    links = []

    for html_file in sorted(DIST_DIR.rglob("index.html")):
        rel = html_file.relative_to(DIST_DIR)
        url = "/" + str(rel.parent).replace(".", "").strip("/")
        if url == "/":
            url = "/"

        raw = html_file.read_text(encoding="utf-8")

        if "<header" not in raw:
            continue

        title_m = re.search(r"<title>(.*?)</title>", raw)
        title = html_module.unescape(title_m.group(1)) if title_m else url

        if url.startswith("/news/") and url != "/news":
            ptype = "article"
        elif url.startswith("/trade/"):
            ptype = "trade"
        elif url.startswith("/services/"):
            ptype = "service"
        elif url.startswith("/industries-why-sophiies/"):
            ptype = "industry-why"
        elif url.startswith("/industries/") and url != "/industries":
            ptype = "industry"
        else:
            ptype = "static"

        pages.append({"url": url, "title": title, "type": ptype})

        header_end = raw.find("</header>")
        footer_start = raw.find("<footer")

        seen = set()
        for m in re.finditer(r'href="(/[^"]*?)"', raw):
            target = m.group(1)
            pos = m.start()

            if target.startswith("/assets") or target == url:
                continue
            target = target.rstrip("/") or "/"

            if header_end > 0 and pos < header_end:
                context = "header"
            elif footer_start > 0 and pos > footer_start:
                context = "footer"
            else:
                context = "content"

            dedup_key = (url, target, context)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            text_m = re.search(r'href="' + re.escape(m.group(1)) + r'"[^>]*>([^<]{1,100})', raw[pos:pos + 500])
            text = text_m.group(1).strip() if text_m else ""

            links.append({"source": url, "target": target, "text": text, "context": context})

    content_links = sum(1 for l in links if l["context"] == "content")
    header_links = sum(1 for l in links if l["context"] == "header")
    footer_links = sum(1 for l in links if l["context"] == "footer")

    return {
        "generated": datetime.now().isoformat(),
        "pages": pages,
        "links": links,
        "stats": {
            "total_pages": len(pages),
            "total_links": len(links),
            "content_links": content_links,
            "header_links": header_links,
            "footer_links": footer_links,
        },
    }


@app.post("/api/link-graph/crawl")
def crawl_links():
    if not DIST_DIR.exists():
        raise HTTPException(400, "No dist/ directory. Build the site first.")
    data = crawl_link_graph()
    save_json(LINK_GRAPH_CACHE, data)
    return data


@app.get("/api/link-graph")
def get_link_graph():
    if not LINK_GRAPH_CACHE.exists():
        raise HTTPException(404, "No link graph data. Click Process Links to generate.")
    return load_json(LINK_GRAPH_CACHE)


# ── Build / Deploy ──

class BuildResult(BaseModel):
    stdout: str
    stderr: str
    returncode: int


@app.post("/api/build")
def build_site():
    r = subprocess.run(["npm", "run", "build"], cwd=str(WEBSITE_DIR), capture_output=True, text=True, timeout=300)
    return {"stdout": r.stdout[-3000:], "stderr": r.stderr[-3000:], "returncode": r.returncode}


@app.post("/api/deploy")
def deploy_site():
    r = subprocess.run(["npm", "run", "deploy"], cwd=str(WEBSITE_DIR), capture_output=True, text=True, timeout=300)
    return {"stdout": r.stdout[-3000:], "stderr": r.stderr[-3000:], "returncode": r.returncode}


# ── Serve frontend ──

FRONTEND = Path(__file__).parent / "index.html"


@app.get("/", response_class=HTMLResponse)
def serve_frontend():
    if FRONTEND.exists():
        return FRONTEND.read_text()
    return "<h1>CMS Frontend not found</h1>"
