"""Crawl https://www.sophiie.ai/trade/* pages and extract hero header content.

Uses BFS from a seed URL, following only internal /trade/ links. Each page's
hero block (div.trade-details-bnr) is parsed for h1, h2, paragraph, CTA buttons,
and the right-column image src. Results are saved to a JSON file sorted by URL.

Usage:
    uv run scripts/scrape_live_hero.py
    uv run scripts/scrape_live_hero.py --seed https://www.sophiie.ai/trade/plumber
    uv run scripts/scrape_live_hero.py --out custom.json --concurrency 5
"""

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from curl_cffi import requests

BASE_HOST = "www.sophiie.ai"
BASE_URL = f"https://{BASE_HOST}"


def normalize_trade_url(href: str) -> str | None:
    """Resolve a possibly-relative href to a canonical /trade/* URL, or None."""
    if not href:
        return None
    abs_url = urljoin(BASE_URL, href)
    parsed = urlparse(abs_url)
    if parsed.netloc != BASE_HOST:
        return None
    path = parsed.path.rstrip("/")
    if not path.startswith("/trade/") or path == "/trade":
        return None
    return f"{BASE_URL}{path}"


def discover_trade_links(soup: BeautifulSoup) -> set[str]:
    """Find every /trade/* link on a page."""
    out: set[str] = set()
    for a in soup.find_all("a", href=True):
        n = normalize_trade_url(a["href"])
        if n:
            out.add(n)
    return out


def clean(el) -> str | None:
    """Get whitespace-collapsed text from a BS4 element, or None."""
    if el is None:
        return None
    text = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
    return text or None


def extract_hero(soup: BeautifulSoup, url: str) -> dict:
    """Parse the .trade-details-bnr hero block of a trade page."""
    bnr = soup.select_one("div.trade-details-bnr")
    if bnr is None:
        return {"url": url, "error": "no div.trade-details-bnr wrapper found"}

    rich = bnr.select_one(".bnr-rich-txt")
    if rich is None:
        return {"url": url, "error": "no .bnr-rich-txt block inside hero"}

    primary_btn = bnr.select_one("a.cmn-btn")
    primary = None
    if primary_btn is not None:
        label_div = primary_btn.select_one(".cmn-btn-txt")
        primary = {
            "label": clean(label_div) if label_div is not None else clean(primary_btn),
            "href": primary_btn.get("href"),
        }

    secondary_btn = bnr.select_one("a.text-btn")
    secondary = None
    if secondary_btn is not None:
        secondary = {"label": clean(secondary_btn), "href": secondary_btn.get("href")}

    img_el = (
        bnr.select_one(".trade-details-clm-rt img.img")
        or bnr.select_one(".trade-details-clm-rt img")
    )

    return {
        "url": url,
        "h1": clean(rich.select_one("h1")),
        "h2": clean(rich.select_one("h2")),
        "body": clean(rich.select_one("p")),
        "cta_primary": primary,
        "cta_secondary": secondary,
        "right_image_src": img_el.get("src") if img_el is not None else None,
    }


async def fetch(session, url: str, sem: asyncio.Semaphore) -> tuple[str, str | None, str | None]:
    async with sem:
        try:
            r = await session.get(url, timeout=30)
            if r.status_code != 200:
                return url, None, f"http {r.status_code}"
            return url, r.text, None
        except Exception as e:  # network / timeout / tls
            return url, None, f"{type(e).__name__}: {e}"


async def crawl(seed: str, concurrency: int) -> tuple[list[dict], set[str]]:
    """BFS crawl following /trade/* links, returning extracted records + visited set."""
    sem = asyncio.Semaphore(concurrency)
    visited: set[str] = set()
    queue: set[str] = {normalize_trade_url(seed) or seed}
    records: list[dict] = []

    async with requests.AsyncSession(impersonate="chrome") as session:
        while queue:
            batch = list(queue - visited)
            if not batch:
                break
            visited.update(batch)
            queue.clear()
            print(
                f"[crawl] fetching {len(batch)} url(s), {len(visited)} visited total",
                file=sys.stderr,
            )
            results = await asyncio.gather(*[fetch(session, u, sem) for u in batch])
            for url, html, err in results:
                if err is not None:
                    records.append({"url": url, "error": err})
                    continue
                soup = BeautifulSoup(html, "lxml")
                records.append(extract_hero(soup, url))
                for new_url in discover_trade_links(soup):
                    if new_url not in visited:
                        queue.add(new_url)

    return records, visited


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Crawl sophiie.ai /trade/* pages from a seed URL and extract every "
            "page's hero block (div.trade-details-bnr) to JSON."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--seed",
        default="https://www.sophiie.ai/trade/electricians",
        help="Seed URL to start the BFS crawl from.",
    )
    parser.add_argument(
        "--out",
        default="scripts/live_hero.json",
        help="Path to write the JSON output (pretty-printed, sorted by url).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Max concurrent in-flight HTTP fetches.",
    )
    args = parser.parse_args()

    records, visited = asyncio.run(crawl(args.seed, args.concurrency))
    records.sort(key=lambda r: r["url"])

    ok = [r for r in records if "error" not in r and r.get("h1") and r.get("h2") and r.get("body")]
    errors = [r for r in records if "error" in r]
    missing = [
        r for r in records
        if "error" not in r and (not r.get("h1") or not r.get("h2") or not r.get("body"))
    ]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n")

    print(f"[done] discovered: {len(visited)}  succeeded: {len(ok)}  errors: {len(errors)}  missing-fields: {len(missing)}")
    print(f"[done] wrote {len(records)} record(s) to {out_path}")
    for e in errors:
        print(f"  ERR  {e['url']}: {e.get('error')}")
    for m in missing:
        print(
            f"  MISS {m['url']}: "
            f"h1={bool(m.get('h1'))} h2={bool(m.get('h2'))} body={bool(m.get('body'))}"
        )

    return 1 if errors or missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
