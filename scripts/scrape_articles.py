"""
Scrape blog articles from www.sophiie.ai and extract them into:
  - JSON metadata: src/data/articles/{slug}.json
  - Body HTML:     src/data/bodies/general/{slug}.html

Usage:
  uv run python3 scripts/scrape_articles.py --slug cost-of-missed-calls
  uv run python3 scripts/scrape_articles.py --slug cost-of-missed-calls what-are-chatbots
  uv run python3 scripts/scrape_articles.py --all
  uv run python3 scripts/scrape_articles.py --list

Dependencies: curl_cffi, beautifulsoup4
"""

import argparse
import json
import os
import re
import sys
import time
import random
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString
from curl_cffi import requests

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ARTICLES_DIR = PROJECT_ROOT / "src" / "data" / "articles"
BODIES_DIR = PROJECT_ROOT / "src" / "data" / "bodies" / "general"
BASE_URL = "https://www.sophiie.ai"

# ---------------------------------------------------------------------------
# All known blog slugs on the Webflow site (discovered from /news listing)
# ---------------------------------------------------------------------------
ALL_BLOG_SLUGS = [
    "ai-assisted-job-assigning-for-electricians",
    "ai-for-aircon-technicians-smoother-schedules-faster-dispatch",
    "ai-for-mobile-mechanics-manage-breakdown-callouts",
    "ai-for-plumbers-the-smarter-way-to-capture-more-emergency-jobs",
    "ai-for-tradies-how-trade-businesses-are-changing-in-2026",
    "ai-invoice-follow-up-for-electricians-key-to-scalable-cash-flow",
    "ai-invoice-sendout-automating-the-billing-workflow-for-modern-plumbing-businesses",
    "ai-job-management-for-plumbing-companies",
    "ai-job-quote-creation-for-faster-hvac-system-replacements",
    "ai-job-quotes-instant-estimates-for-landscaping-pros",
    "ai-phone-answering-vs-real-human-answering-service",
    "ai-phone-receptionist-in-australia",
    "ai-receptionist-helping-tradies-respond-faster",
    "ai-receptionists-vs-virtual-assistants",
    "ai-solutions-for-fire-safety-testing-businesses-in-australia",
    "ai-tools-helping-electricians-stay-fully-booked",
    "answering-service-vs-sophiie-ai",
    "best-ai-receptionist-solutions-for-every-industry",
    "boost-landscaping-profits-with-instant-ai-invoice-sendout",
    "build-trust-with-ai-job-quote-creation-for-electricians",
    "cost-of-missed-calls",
    "get-landscaping-invoices-paid-faster-with-ai-follow-ups",
    "how-ai-assigns-the-nearest-plumber-to-emergency-call-outs",
    "how-ai-can-solve-summer-call-flood-for-hvac-businesses",
    "how-ai-generates-hvac-invoices-from-service-notes",
    "how-ai-helps-landscapers-create-detailed-job-quotes",
    "how-ai-invoice-creation-frees-up-electrical-contractors",
    "how-ai-invoice-creation-simplifies-seasonal-landscaping-workflows",
    "how-ai-invoice-follow-up-keeps-hvac-cash-flow-fluid",
    "how-ai-invoice-follow-ups-recover-unpaid-plumbing-bills",
    "how-ai-invoice-sendout-boosts-electricians-daily-revenue",
    "how-ai-job-management-software-helps-tradies-save-time-and-win-more-jobs",
    "how-ai-job-scheduling-assistant-manages-recurring-landscaping-schedules",
    "how-ai-quote-sending-wins-commercial-electrical-jobs",
    "how-ai-receptionists-help-farmers-market-businesses",
    "how-ai-speeds-up-hvac-quoting-during-the-autumn-rush",
    "how-ai-tools-can-help-building-inspection-businesses-in-australia",
    "how-australian-tradies-are-reclaiming-10-hours-a-week",
    "how-can-an-ai-email-responder-help-businesses-in-different-sectors",
    "how-can-electricians-respond-better-for-urgent-calls",
    "how-florists-can-use-an-ai-receptionist-to-manage-orders",
    "how-plumbers-use-ai-to-quote-on-the-spot",
    "how-smart-tradies-are-using-ai-to-get-paid-faster",
    "how-sophiie-is-changing-the-way-service-businesses-handle-phone-calls-and-admin",
    "how-to-keep-your-hvac-schedule-full-with-an-ai-powered-job-scheduling-assistant",
    "hvac-business-then-vs-now",
    "location-based-ai-job-assigning-for-landscapers",
    "moving-from-pipe-bursts-to-billing-with-instant-ai-invoice-creation",
    "reduce-no-shows-for-residential-plumbing-with-ai-job-scheduling-assistant",
    "send-plumbing-quotes-on-site-instantly-with-ai",
    "smarter-call-handling-with-ai-phone-answering-in-australia",
    "sophiie-ai-office-manager-or-receptionist",
    "the-advantages-of-ai-support-for-hvac-teams-during-peak-season-call-spikes",
    "the-future-of-electrical-service-using-ai-job-scheduling-assistant-to-manage-your-project-calendar",
    "the-future-of-job-management-for-tradies-why-ai-is-a-game-changer",
    "the-future-of-voice-ai",
    "top-10-best-weavy-ai-alternative",
    "top-7-everyday-tasks-tradies-can-automate-with-ai",
    "top-customer-faqs-and-how-ai-receptionists-can-help",
    "tradiespace-sophiie-partnership",
    "unified-inbox-is-here",
    "using-ai-invoice-sendout-to-boost-hvac-cash-flow-instantly",
    "what-are-chatbots",
    "what-is-an-ai-virtual-assistant",
    "why-ai-job-assigning-is-the-secret-to-getting-hvac-techs-to-more-calls-per-day",
    "why-ai-voice-agents-are-the-future-for-aussie-businesses",
    "why-australian-businesses-need-an-ai-receptionist",
    "why-every-tradie-doing-home-service-needs-an-ai-receptionist",
    "why-mobile-mechanics-use-ai-to-prevent-double-bookings",
    "why-more-plumbing-companies-use-ai-for-booking-dispatch",
    "why-speed-to-lead-is-the-number-one-metric-for-cleaning-companies",
]

# CSS class constants matching the Astro article template
P_CLASS = 'text-base text-[#4b5563] leading-7 mb-4'
P_CLASS_LAST = 'text-base text-[#4b5563] leading-7 mb-0'
P_CLASS_FIRST = 'text-base text-[#4b5563] leading-7 mb-8'
H2_CLASS = 'text-[30px] font-bold text-[#101828] leading-[36px] mb-4'
UL_CLASS = 'list-disc pl-6 space-y-2 text-base text-[#4b5563] leading-7 mb-4'
OL_CLASS = 'list-decimal pl-6 space-y-2 text-base text-[#4b5563] leading-7 mb-4'
IMG_CLASS = 'w-full rounded-xl mb-6'

BROWSERS = ["chrome", "chrome110", "chrome116", "chrome120", "chrome124"]


def slugify(text: str) -> str:
    """Convert text to URL-safe slug."""
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'\s+', '-', text)
    text = re.sub(r'-+', '-', text)
    return text.strip('-')


def process_element(el, is_last: bool = False) -> str:
    """Convert a single Webflow richtext element to Astro-styled HTML."""
    if isinstance(el, NavigableString):
        return ""

    if el.name == 'p':
        imgs = el.find_all('img')
        if imgs and len(el.get_text(strip=True)) == 0:
            for img in imgs:
                img['class'] = IMG_CLASS
                img['loading'] = 'lazy'
                for attr in ['height', 'width']:
                    if attr in img.attrs:
                        del img.attrs[attr]
            return str(el)
        cls = P_CLASS_LAST if is_last else P_CLASS
        el['class'] = cls
        for attr in list(el.attrs.keys()):
            if attr not in ('class',):
                del el.attrs[attr]
        return str(el)

    elif el.name == 'ul':
        el['class'] = UL_CLASS
        return str(el)

    elif el.name == 'ol':
        el['class'] = OL_CLASS
        return str(el)

    elif el.name == 'figure':
        img = el.find('img')
        if img:
            img['class'] = IMG_CLASS
            img['loading'] = 'lazy'
            return f'<p class="{P_CLASS}">{img}</p>'
        return ""

    elif el.name == 'img':
        el['class'] = IMG_CLASS
        el['loading'] = 'lazy'
        return str(el)

    elif el.name in ('h3', 'h4', 'h5', 'blockquote', 'table', 'div'):
        return str(el)

    return str(el) if el.name else ""


def convert_richtext_to_body(intro_div, body_div, conclusion_div) -> str:
    """Convert Webflow richtext divs into Astro-compatible body HTML.

    The output format wraps each H2 section in:
        <div class="mb-10" id="slugified-heading">
            <h2 class="...">Heading</h2>
            <p>...</p>
        </div>
    """
    output_parts: list[str] = []

    # --- Intro paragraphs (before first H2) ---
    if intro_div:
        children = [c for c in intro_div.children
                    if not isinstance(c, NavigableString) or c.strip()]
        first_p = True
        for child in children:
            if isinstance(child, NavigableString):
                continue
            if child.name == 'p' and first_p:
                child['class'] = P_CLASS_FIRST
                for attr in list(child.attrs.keys()):
                    if attr not in ('class',):
                        del child.attrs[attr]
                output_parts.append(str(child))
                first_p = False
            else:
                output_parts.append(process_element(child))

    # --- Main body sections (split by H2) ---
    if body_div:
        current_id = ""
        current_h2 = ""
        current_parts: list[str] = []

        for child in body_div.children:
            if isinstance(child, NavigableString):
                continue

            if child.name == 'h2':
                # flush previous section
                if current_h2:
                    section = f'<div class="mb-10" id="{current_id}">'
                    section += f'<h2 class="{H2_CLASS}">{current_h2}</h2>'
                    section += ''.join(current_parts)
                    section += '</div>'
                    output_parts.append(section)

                current_h2 = child.get_text(strip=True)
                current_id = slugify(current_h2)
                current_parts = []
            else:
                current_parts.append(process_element(child))

        # flush last section
        if current_h2:
            section = f'<div class="mb-10" id="{current_id}">'
            section += f'<h2 class="{H2_CLASS}">{current_h2}</h2>'
            section += ''.join(current_parts)
            section += '</div>'
            output_parts.append(section)

    # --- Conclusion ---
    if conclusion_div:
        section = '<div class="mb-10" id="conclusion">'
        section += f'<h2 class="{H2_CLASS}">Conclusion</h2>'
        for child in conclusion_div.children:
            if isinstance(child, NavigableString):
                continue
            if child.name == 'h2':
                continue
            section += process_element(child, is_last=True)
        section += '</div>'
        output_parts.append(section)

    return ''.join(output_parts)


def fetch_with_retry(session, url: str, retries: int = 3):
    """GET with retry logic. Returns response or None."""
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=20)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (404, 410):
                print(f"    {resp.status_code} - page not found, skipping")
                return None
            print(f"    Attempt {attempt}/{retries}: {resp.status_code}")
        except Exception as e:
            print(f"    Attempt {attempt}/{retries}: {e}")
        if attempt < retries:
            time.sleep(2 * attempt)
    return None


def extract_article(session, slug: str):
    """Extract article metadata and body from sophiie.ai.

    Returns (article_dict, body_html) or (None, None) on failure.
    """
    url = f"{BASE_URL}/news/{slug}"
    resp = fetch_with_retry(session, url)
    if not resp:
        return None, None

    soup = BeautifulSoup(resp.text, "html.parser")

    # --- Title ---
    h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else ""

    # --- Category ---
    cat_txt = soup.find("div", class_="news-dtls-ctgry-txt")
    category = cat_txt.get_text(strip=True) if cat_txt else ""

    # --- Subtitle ---
    subtitle_p = soup.find("p", class_="news-dtls-bnr-para")
    subtitle = subtitle_p.get_text(strip=True) if subtitle_p else ""

    # --- Author & Date ---
    boxes = soup.find_all("div", class_=re.compile(r"news-dtls-bnr-rgt-box"))
    author = "Jacob Banks"
    date = ""
    for box in boxes:
        label = box.find("div")
        value = box.find("p")
        if label and value:
            label_text = label.get_text(strip=True).lower()
            if "written" in label_text:
                author = value.get_text(strip=True)
            elif "published" in label_text:
                date = value.get_text(strip=True)

    # --- Hero image ---
    hero_img_el = soup.find("img", class_="news-dtls-main-img")
    hero_img = hero_img_el.get("src", "") if hero_img_el else ""

    # --- OG description ---
    og_desc = soup.find("meta", property="og:description")
    description = og_desc["content"] if og_desc else (subtitle[:160] if subtitle else title)

    # --- Richtext sections ---
    intro_div = soup.find("div", class_="tbl-of-contnt-upper-rich")
    body_div = soup.find("div", class_="tbl-of-contnt-richtxt")
    conclusion_div = soup.find("div", class_="conclusion-rich")

    # --- TOC from H2s ---
    toc: list[dict] = []
    if body_div:
        for h2 in body_div.find_all("h2"):
            text = h2.get_text(strip=True)
            toc.append({"text": text, "id": slugify(text)})
    if conclusion_div:
        toc.append({"text": "Conclusion", "id": "conclusion"})

    # --- Tags (from hidden CMS div at page bottom) ---
    tags: list[str] = []
    cms_hide = soup.find("div", class_="new-page-hide-cms")
    if cms_hide:
        tag_items = cms_hide.find_all("div", class_="news-card-ctgry-itm-txt")
        tags = list(dict.fromkeys([t.get_text(strip=True) for t in tag_items]))
    if not tags and category:
        tags = [category]

    # --- Body HTML ---
    body_html = convert_richtext_to_body(intro_div, body_div, conclusion_div)

    article_json = {
        "slug": slug,
        "title": title,
        "category": category,
        "subtitle": subtitle,
        "description": description,
        "author": author,
        "date": date,
        "heroImg": hero_img,
        "toc": toc,
        "tags": tags,
        "relatedSlugs": [],
        "order": 999,
    }

    return article_json, body_html


def get_missing_slugs() -> list[str]:
    """Return blog slugs that don't yet have both a JSON and body file."""
    missing = []
    for slug in ALL_BLOG_SLUGS:
        json_exists = (ARTICLES_DIR / f"{slug}.json").exists()
        body_exists = (BODIES_DIR / f"{slug}.html").exists()
        if not json_exists or not body_exists:
            missing.append(slug)
    return missing


def main():
    parser = argparse.ArgumentParser(
        description="Scrape blog articles from sophiie.ai into JSON + HTML files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run python3 scripts/scrape_articles.py --slug cost-of-missed-calls
  uv run python3 scripts/scrape_articles.py --slug cost-of-missed-calls what-are-chatbots
  uv run python3 scripts/scrape_articles.py --all
  uv run python3 scripts/scrape_articles.py --list
  uv run python3 scripts/scrape_articles.py --all --force
""",
    )
    parser.add_argument(
        "--slug", nargs="+", metavar="SLUG",
        help="One or more article slugs to scrape",
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Scrape all missing articles (skips already-saved ones unless --force)",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Re-scrape even if files already exist",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="List missing slugs and exit",
    )

    args = parser.parse_args()

    # Show help if no arguments
    if not args.slug and not args.all and not args.list:
        parser.print_help()
        sys.exit(0)

    # --list mode
    if args.list:
        missing = get_missing_slugs()
        print(f"Missing articles ({len(missing)}/{len(ALL_BLOG_SLUGS)}):\n")
        for slug in missing:
            print(f"  {slug}")
        print(f"\nRun with --all to scrape them all.")
        sys.exit(0)

    # Determine slugs to process
    if args.all:
        if args.force:
            slugs = list(ALL_BLOG_SLUGS)
        else:
            slugs = get_missing_slugs()
        if not slugs:
            print("All articles already scraped. Use --force to re-scrape.")
            sys.exit(0)
        print(f"Scraping {len(slugs)} articles...")
    else:
        slugs = args.slug

    # Ensure output directories exist
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)
    BODIES_DIR.mkdir(parents=True, exist_ok=True)

    # Session with browser impersonation
    session = requests.Session(impersonate=random.choice(BROWSERS))

    succeeded = 0
    failed = 0
    skipped = 0

    for i, slug in enumerate(slugs, 1):
        # Skip if already exists (unless --force)
        json_path = ARTICLES_DIR / f"{slug}.json"
        html_path = BODIES_DIR / f"{slug}.html"
        if not args.force and json_path.exists() and html_path.exists():
            print(f"[{i}/{len(slugs)}] {slug} -- already exists, skipping")
            skipped += 1
            continue

        print(f"[{i}/{len(slugs)}] {slug}...", end=" ", flush=True)

        article_json, body_html = extract_article(session, slug)

        if not article_json or not body_html:
            print("FAILED (no data extracted)")
            failed += 1
            continue

        # Validate essentials
        if not article_json["title"]:
            print("FAILED (no title found)")
            failed += 1
            continue

        # Save JSON
        with open(json_path, "w") as f:
            json.dump(article_json, f, indent=4)

        # Save body HTML
        with open(html_path, "w") as f:
            f.write(body_html)

        print(f"OK ({len(body_html)} chars, {len(article_json['toc'])} TOC)")
        succeeded += 1

        # Rotate session every 30 requests
        if i % 30 == 0:
            session = requests.Session(impersonate=random.choice(BROWSERS))

        # Brief pause between requests
        if i < len(slugs):
            time.sleep(0.5)

    # Summary
    print(f"\n{'='*50}")
    print(f"DONE: {succeeded} saved, {failed} failed, {skipped} skipped")
    print(f"{'='*50}")

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
