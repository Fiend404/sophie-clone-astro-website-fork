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
ARTICLES_JSON = DATA_DIR / "articles.json"
BODIES_DIR = DATA_DIR / "bodies"
INDUSTRIES_JSON = DATA_DIR / "industries.json"
SERVICES_JSON = DATA_DIR / "services.json"
TRADES_JSON = DATA_DIR / "trades.json"
PAGES_DIR = WEBSITE_DIR / "src/pages"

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


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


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

    for a in load_json(ARTICLES_JSON):
        pages.append({"path": f"/news/{a['slug']}", "type": "article", "title": a["title"]})

    for ind in load_json(INDUSTRIES_JSON):
        pages.append({"path": f"/industries/{ind['slug']}", "type": "industry", "title": ind.get("gridTitle", ind["slug"])})

    for s in load_json(SERVICES_JSON):
        pages.append({"path": f"/services/{s['slug']}", "type": "service", "title": s.get("pageTitle", s["slug"])})

    for t in load_json(TRADES_JSON):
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


@app.get("/api/articles")
def list_articles():
    articles = load_json(ARTICLES_JSON)
    for a in articles:
        a["hasBody"] = (BODIES_DIR / f"{a['slug']}.html").exists()
    return {"articles": articles, "categories": CATEGORIES}


@app.get("/api/articles/{slug}")
def get_article(slug: str):
    articles = load_json(ARTICLES_JSON)
    article = next((a for a in articles if a["slug"] == slug), None)
    if not article:
        raise HTTPException(404, "Article not found")
    body_path = BODIES_DIR / f"{slug}.html"
    article["body"] = body_path.read_text() if body_path.exists() else ""
    return article


@app.post("/api/articles")
def create_article(req: ArticleUpdate):
    articles = load_json(ARTICLES_JSON)
    if any(a["slug"] == req.slug for a in articles):
        raise HTTPException(409, "Slug already exists")
    entry = req.model_dump(exclude={"body"})
    if not entry["date"]:
        entry["date"] = datetime.today().strftime("%b %d, %Y").replace(" 0", " ")
    articles.insert(0, entry)
    save_json(ARTICLES_JSON, articles)
    if req.body:
        (BODIES_DIR / f"{req.slug}.html").write_text(req.body)
    return entry


@app.put("/api/articles/{slug}")
def update_article(slug: str, req: ArticleUpdate):
    articles = load_json(ARTICLES_JSON)
    idx = next((i for i, a in enumerate(articles) if a["slug"] == slug), None)
    if idx is None:
        raise HTTPException(404, "Article not found")
    entry = req.model_dump(exclude={"body"})
    articles[idx] = entry
    save_json(ARTICLES_JSON, articles)
    if req.slug != slug:
        old = BODIES_DIR / f"{slug}.html"
        if old.exists():
            old.unlink()
    (BODIES_DIR / f"{req.slug}.html").write_text(req.body)
    return entry


@app.delete("/api/articles/{slug}")
def delete_article(slug: str):
    articles = load_json(ARTICLES_JSON)
    articles = [a for a in articles if a["slug"] != slug]
    save_json(ARTICLES_JSON, articles)
    body = BODIES_DIR / f"{slug}.html"
    if body.exists():
        body.unlink()
    return {"deleted": slug}


# ── Industries ──

@app.get("/api/industries")
def list_industries():
    return {"industries": load_json(INDUSTRIES_JSON)}


@app.get("/api/industries/{slug}")
def get_industry(slug: str):
    industries = load_json(INDUSTRIES_JSON)
    ind = next((i for i in industries if i["slug"] == slug), None)
    if not ind:
        raise HTTPException(404, "Industry not found")
    return ind


@app.put("/api/industries/{slug}")
def update_industry(slug: str, data: dict):
    industries = load_json(INDUSTRIES_JSON)
    idx = next((i for i, x in enumerate(industries) if x["slug"] == slug), None)
    if idx is None:
        raise HTTPException(404, "Industry not found")
    industries[idx] = data
    save_json(INDUSTRIES_JSON, industries)
    return data


# ── Services ──

@app.get("/api/services")
def list_services():
    return {"services": load_json(SERVICES_JSON)}


@app.get("/api/services/{slug}")
def get_service(slug: str):
    services = load_json(SERVICES_JSON)
    svc = next((s for s in services if s["slug"] == slug), None)
    if not svc:
        raise HTTPException(404, "Service not found")
    return svc


@app.put("/api/services/{slug}")
def update_service(slug: str, data: dict):
    services = load_json(SERVICES_JSON)
    idx = next((i for i, s in enumerate(services) if s["slug"] == slug), None)
    if idx is None:
        raise HTTPException(404, "Service not found")
    services[idx] = data
    save_json(SERVICES_JSON, services)
    return data


# ── Trades ──

@app.get("/api/trades")
def list_trades():
    return {"trades": load_json(TRADES_JSON)}


@app.get("/api/trades/{slug}")
def get_trade(slug: str):
    trades = load_json(TRADES_JSON)
    trade = next((t for t in trades if t["slug"] == slug), None)
    if not trade:
        raise HTTPException(404, "Trade not found")
    return trade


@app.put("/api/trades/{slug}")
def update_trade(slug: str, data: dict):
    trades = load_json(TRADES_JSON)
    idx = next((i for i, t in enumerate(trades) if t["slug"] == slug), None)
    if idx is None:
        raise HTTPException(404, "Trade not found")
    trades[idx] = data
    save_json(TRADES_JSON, trades)
    return data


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
