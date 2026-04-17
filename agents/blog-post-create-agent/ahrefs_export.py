"""
Ahrefs Keyword Export via browser-mcp WebSocket API.

Navigates to Ahrefs Search Suggestions, waits for data to load,
fetches the export CSV via the Ahrefs API (inside the browser session),
and saves it to ~/Downloads.

Usage:
    uv run --with websockets python3 ahrefs_export.py "ai receptionist"
    uv run --with websockets python3 ahrefs_export.py "free invoice templates for contractors"
"""

import argparse
import asyncio
import json
import os
import re
import urllib.parse
from datetime import datetime

import websockets


WS_URL = "ws://127.0.0.1:7331/api"
DOWNLOADS = os.path.expanduser("~/Downloads")


async def exec_js(ws, code: str, url: str = "", timeout: float = 30.0) -> dict:
    """Send JS to browser-mcp and return the result."""
    msg = {"code": code, "timeout": timeout}
    if url:
        msg["url"] = url
    await ws.send(json.dumps(msg))
    raw = await asyncio.wait_for(ws.recv(), timeout=timeout + 5)
    return json.loads(raw)


async def exec_js_val(ws, code: str, **kwargs) -> str:
    """Execute JS and return the result value as string."""
    resp = await exec_js(ws, code, **kwargs)
    if "error" in resp:
        raise RuntimeError(resp["error"])
    return resp.get("result", "")


async def wait_for_keywords(ws, max_attempts: int = 30, interval: float = 1.0) -> str:
    """Poll until '[number] keywords' text appears on page."""
    code = r"""
    (function() {
        var text = document.body.innerText;
        var match = text.match(/[\d,]+\s+keywords/i);
        return match ? match[0] : '';
    })();
    """
    for i in range(max_attempts):
        result = await exec_js_val(ws, code)
        if result:
            return result
        await asyncio.sleep(interval)
    raise TimeoutError("Keywords did not load after %d checks" % max_attempts)


def build_export_body(keyword: str, limit: int) -> str:
    """Build the JSON body for the Ahrefs keIdeasExport API."""
    body = {
        "country": "us",
        "sort": {"by": ["Volume"], "order": ["Desc"]},
        "filters": [
            {"id": "Trending", "filter": ["Trending", None]},
            {"id": "Attrs", "filter": ["Attrs", None]},
            {"id": "Difficulty", "filter": ["Range", None]},
            {"id": "Volume", "filter": ["Range", None]},
            {"id": "GlobalVolume", "filter": ["Range", None]},
            {"id": "GrowthRate", "filter": ["GrowthRate", None]},
            {"id": "GlobalGrowthRate", "filter": ["GrowthRate", None]},
            {"id": "GrowthRatePredicted", "filter": ["Range", None]},
            {"id": "SerpDomainRating", "filter": ["SerpDomainRating", None]},
            {"id": "TrafficPotential", "filter": ["Range", None]},
            {"id": "Languages", "filter": ["Languages", None]},
            {"id": "ParentTopicTextFilter", "filter": ["ParentTopicTextFilter", None]},
            {"id": "GlobalTrafficPotential", "filter": ["Range", None]},
            {"id": "Target", "filter": ["Target", None]},
            {"id": "Terms", "filter": ["Terms", None]},
            {"id": "ParentTopic", "filter": ["ParentTopic", None]},
            {"id": "WordCount", "filter": ["Range", None]},
            {"id": "Serp", "filter": ["SerpFeatures", None]},
            {"id": "Include", "filter": ["IncludeWords", None]},
            {"id": "Exclude", "filter": ["ExcludeWords", None]},
            {"id": "FirstSeen", "filter": ["FirstSeen", None]},
            {"id": "CPS", "filter": ["Range", None]},
            {"id": "CPC", "filter": ["UsdRange", None]},
            {"id": "ExcludeKeywords", "filter": ["ExcludeKeywords", None]},
            {"id": "Categories", "filter": ["Categories", None]},
            {"id": "ContentCategory", "filter": ["ContentCategory", None]},
            {"id": "Location", "filter": ["Location", None]},
        ],
        "offset": 0,
        "limit": limit,
        "seed": ["Keywords", [keyword]],
        "ideasType": ["SearchSuggestions"],
        "searchEngine": ["Google"],
        "withPosition": False,
        "growthPeriod": None,
    }
    return json.dumps(body)


async def main(keyword: str):
    encoded = urllib.parse.quote(keyword)
    url = f"https://app.ahrefs.com/keywords-explorer/google/us/ideas/searchSuggestions?keyword={encoded}"

    async with websockets.connect(WS_URL) as ws:
        # 1. Navigate to search suggestions page
        print(f"[1/4] Navigating to Ahrefs Search Suggestions for: {keyword}")
        await exec_js_val(ws, f"window.location.href = '{url}';")

        # 2. Wait for keywords to load
        print("[2/4] Waiting for keywords to load...")
        await asyncio.sleep(3)
        loaded = await wait_for_keywords(ws)
        print(f"       Data loaded: {loaded}")

        # Parse keyword count from loaded text (e.g. "27 keywords" -> 27)
        count_match = re.search(r'([\d,]+)', loaded)
        limit = int(count_match.group(1).replace(',', '')) if count_match else 1000

        # 3. Fetch CSV via Ahrefs API inside the browser (uses session cookies)
        print(f"[3/4] Fetching CSV export via API ({limit} keywords)...")
        export_body = build_export_body(keyword, limit)
        # Escape backticks and backslashes for JS template literal
        escaped_body = export_body.replace('\\', '\\\\').replace('`', '\\`').replace('${', '\\${')

        csv_content = await exec_js_val(ws, f"""
            (async function() {{
                var resp = await fetch('/v4/keIdeasExport?mode=csv-utf8', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json; charset=utf-8'}},
                    credentials: 'include',
                    body: `{escaped_body}`
                }});
                if (!resp.ok) return 'ERROR:' + resp.status + ' ' + resp.statusText;
                var text = await resp.text();
                return text;
            }})();
        """, timeout=60.0)

        if isinstance(csv_content, str) and csv_content.startswith('ERROR:'):
            print(f"       API error: {csv_content}")
            return

        # 4. Save CSV to Downloads
        print("[4/4] Saving CSV...")
        slug = re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-')[:20]
        timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        filename = f"google_us_{slug}_search-suggestions_{timestamp}.csv"
        filepath = os.path.join(DOWNLOADS, filename)

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(csv_content)

        size = os.path.getsize(filepath)
        print(f"\n       Saved: {filepath}")
        print(f"       Size: {size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Ahrefs Search Suggestions keywords to CSV")
    parser.add_argument("keyword", help="Keyword to search (e.g. 'ai receptionist')")
    args = parser.parse_args()
    asyncio.run(main(args.keyword))
