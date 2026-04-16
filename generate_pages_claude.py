"""Generate trade sub-service SEO page JSONs using Claude API.

Replaces Jasper's Moonshot/Kimi pipeline with Claude + proper Sophiie context.
Reads topic clusters from seo-research/sophie-topics.csv, generates JSON for each
product page, validates with Pydantic, saves to src/data/trades/.

Prerequisites:
  pip install anthropic pydantic

Usage:
  # Set your API key
  export ANTHROPIC_API_KEY=sk-ant-...

  # Generate a single page (row 1 = first product page)
  python3 generate_pages_claude.py --row 1

  # Generate a range
  python3 generate_pages_claude.py --rows 1-50

  # Generate all 414 product pages
  python3 generate_pages_claude.py --all

  # Dry run (print prompt, don't call API)
  python3 generate_pages_claude.py --row 1 --dry-run
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from anthropic import Anthropic
from pydantic import BaseModel, Field, ValidationError, field_validator

# ── Paths ──
PROJECT_ROOT = Path(__file__).parent
TOPICS_CSV = PROJECT_ROOT / "seo-research" / "sophie-topics.csv"
TRADES_DIR = PROJECT_ROOT / "src" / "data" / "trades"
SYSTEM_PROMPT_FILE = PROJECT_ROOT / "SOPHIIE_SEO_SYSTEM_PROMPT.md"

MAX_RETRIES = 2
MAX_WORKERS = 5  # Claude rate limits are tighter than Kimi

CLIENT = Anthropic()

# ── Pydantic schema ──

class Feature(BaseModel):
    title: str
    desc: str
    img: str


class Step(BaseModel):
    num: str = Field(..., pattern=r"^\d{2}$", description="Zero-padded step number")
    title: str
    desc: str
    lottie: str


class Faq(BaseModel):
    q: str
    a: str


class TradePage(BaseModel):
    slug: str
    pageTitle: str
    metaDescription: str
    heroTitle: str
    heroSubtitle: str
    featuresHeading: str
    heroSideImg: str
    phoneSectionImg: str
    features: List[Feature] = Field(..., min_length=5, max_length=5)
    steps: List[Step] = Field(..., min_length=4, max_length=4)
    faqs: List[Faq] = Field(..., min_length=4, max_length=4)
    otherTrades: list = Field(default_factory=list)

    @field_validator("slug")
    @classmethod
    def slug_no_slash(cls, v: str) -> str:
        if "/" in v:
            raise ValueError("slug must not contain '/'")
        return v

    @field_validator("otherTrades")
    @classmethod
    def other_trades_must_be_empty(cls, v: list) -> list:
        if v:
            raise ValueError("otherTrades must be [] — populated by internal linking script")
        return v

    @field_validator("metaDescription")
    @classmethod
    def meta_length(cls, v: str) -> str:
        if len(v) < 100:
            raise ValueError(f"metaDescription too short ({len(v)} chars, need 100+)")
        if len(v) > 180:
            raise ValueError(f"metaDescription too long ({len(v)} chars, max 180)")
        return v


# ── Feature mapping ──

FEATURE_MAP = {
    "AI Phone Answering": {
        "sophiie_feature": "ai-phone-answering",
        "core_function": "Answers inbound calls 24/7 with a natural AI voice. Greets callers, captures lead details (name, number, job type, urgency), books appointments into the calendar, and sends the business owner a real-time summary. Handles after-hours calls, overflow during busy periods, and screens spam.",
        "NOT_about": ["scheduling", "quoting", "invoicing", "CRM", "email", "SMS", "chatbot"],
    },
    "Jobs Manager": {
        "sophiie_feature": "jobs-manager",
        "core_function": "Centralised job tracking from first enquiry to final invoice. Each job has a timeline with notes, photos, status updates, and task assignments. Teams can hand over jobs cleanly. Tracks job stages: quoted → accepted → scheduled → in progress → complete → invoiced.",
        "NOT_about": ["call answering", "quoting", "invoicing", "email", "chatbot"],
    },
    "Customer CRM": {
        "sophiie_feature": "customer-crm",
        "core_function": "AI-powered contact management. Every call, email, text, and job is linked to the customer record. Lead scoring, follow-up reminders, and automated nurture sequences. Tracks customer lifetime value and flags at-risk accounts.",
        "NOT_about": ["call answering", "scheduling", "quoting", "invoicing"],
    },
    "AI Quotes": {
        "sophiie_feature": "ai-quotes",
        "core_function": "Generates and sends professional quotes based on job details captured during calls or enquiries. Automated follow-ups on unanswered quotes. Tracks quote-to-job conversion rates. Customisable templates per service type.",
        "NOT_about": ["call answering", "scheduling", "invoicing", "CRM"],
    },
    "Invoicing": {
        "sophiie_feature": "invoicing",
        "core_function": "Creates and sends invoices tied to completed jobs. Automated payment reminders and follow-ups on overdue invoices. Integrates with accounting software (Xero, MYOB, QuickBooks). Tracks cash flow by job, customer, or time period.",
        "NOT_about": ["call answering", "scheduling", "quoting", "CRM"],
    },
    "Smart Scheduling": {
        "sophiie_feature": "smart-scheduling",
        "core_function": "AI-powered calendar and job scheduling. Drag-and-drop rescheduling, automated SMS reminders to customers (reduces no-shows ~32%), team calendar management, and availability-based booking. Optimises travel time between jobs.",
        "NOT_about": ["call answering", "quoting", "invoicing", "CRM"],
    },
    "AI Email Responder": {
        "sophiie_feature": "ai-email-responder",
        "core_function": "Automatically replies to customer emails using the business's knowledge base and tone of voice. Handles enquiries, confirms bookings, answers FAQs, and routes complex queries to the right person. Includes attachment library for common documents.",
        "NOT_about": ["call answering", "scheduling", "quoting", "invoicing"],
    },
    "AI Text Messaging": {
        "sophiie_feature": "ai-text-messaging",
        "core_function": "Unified SMS/messaging inbox. Sends automated appointment confirmations, on-the-way alerts, quote follow-ups, and review requests. All messages thread back to the customer record and job timeline. Supports templates and AI-suggested replies.",
        "NOT_about": ["call answering", "scheduling", "quoting", "invoicing"],
    },
    "AI Chatbot": {
        "sophiie_feature": "ai-chatbot",
        "core_function": "Website widget that answers visitor questions, captures enquiries, books jobs, and collects lead details 24/7. Powered by the business's knowledge base. Hands off to a human when needed.",
        "NOT_about": ["call answering", "scheduling", "quoting", "invoicing"],
    },
}

# ── CDN assets ──

FEATURE_IMAGES = [
    "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/6924686165348e3fa581ff84_247.jpg",
    "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/692691c2e328fa672a591b0a_Content%203%20(1).jpg",
    "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/69246999464dc56185cee6c2_easy-manage.jpg",
    "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/692691fb7d11d9657c92f7c3_Content%204.jpg",
    "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/69246a55f69740b71a34a978_set-ai.jpg",
]

LOTTIE_URLS = [
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68e51c514df0de8c143052ae_anim1.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68e75d0951338cca4e47b9c5_anim2.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68e75d29f19bd6969811e4a8_anim20.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68e75d09863753a2feb426a2_anim3.json",
]

HERO_IMG = "https://cdn.prod.website-files.com/68d51ee2af6bb683f056e8cd/692406e9bfecfe0a7c621479_trade-ele-bnr.jpg"
PHONE_IMG = "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68e51feb87670d73d9f71e47_phone.webp"


# ── Load topics ──

def load_product_topics() -> list[dict]:
    with open(TOPICS_CSV, "r") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if r["theme"] == "Sophiie Product Pages"]


def make_slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


# ── Prompt builder ──

def build_user_prompt(topic_row: dict) -> str:
    category = topic_row["category"]
    topic = topic_row["topic"]
    fm = FEATURE_MAP.get(category, {})

    # Extract industry from topic
    industry = topic.split(" for ", 1)[1] if " for " in topic else "trades"

    context = {
        "topic": topic,
        "category": category,
        "industry": industry,
        "slug": make_slug(topic),
        "total_sv": topic_row["total_sv"],
        "avg_kd": topic_row["avg_kd"],
        "top_keywords": topic_row["top_keywords"],
        "sophiie_feature": fm.get("sophiie_feature", ""),
        "core_function": fm.get("core_function", ""),
        "NOT_about": fm.get("NOT_about", []),
    }

    return f"""Generate a JSON object for this Sophiie.ai SEO page:

TOPIC: {context['topic']}
CATEGORY (Sophiie feature): {context['category']}
INDUSTRY: {context['industry']}
SLUG: {context['slug']}
SEARCH VOLUME: {context['total_sv']}
KEYWORD DIFFICULTY: {context['avg_kd']}
TOP KEYWORDS: {context['top_keywords']}

FEATURE DESCRIPTION: {context['core_function']}

THIS PAGE IS NOT ABOUT: {', '.join(context['NOT_about'])}

IMPORTANT:
- Every feature title and description must be about {context['category']} for {context['industry']}
- Do NOT write about {', '.join(context['NOT_about'][:3])} — those are separate Sophiie features with their own pages
- Use the top_keywords naturally in your content
- Australian English spelling (organise, specialise, colour)
- Industry-specific scenarios and pain points for {context['industry']}
- Do NOT offer the trade service itself — this is about SOFTWARE for {context['industry']} businesses

Use these exact image URLs for the 5 features (in order):
{json.dumps(FEATURE_IMAGES, indent=2)}

Use these exact lottie URLs for the 4 steps (in order):
{json.dumps(LOTTIE_URLS, indent=2)}

heroSideImg: "{HERO_IMG}"
phoneSectionImg: "{PHONE_IMG}"

Return ONLY the JSON object matching the TradePage schema. No markdown fences, no commentary."""


def load_system_prompt() -> str:
    if SYSTEM_PROMPT_FILE.exists():
        return SYSTEM_PROMPT_FILE.read_text()
    # Fallback inline system prompt
    return """You are generating SEO page content for Sophiie.ai, an AI-powered office manager for Australian trades businesses (~$300/mo). Each page targets a specific feature × industry combination. Content must match the target feature exactly — do not drift to other features. Australian English only."""


# ── Skip-if-valid ──

def existing_valid_file(slug: str) -> Path | None:
    path = TRADES_DIR / f"{slug}.json"
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text())
        TradePage.model_validate(raw)
    except (json.JSONDecodeError, ValidationError):
        return None
    return path


# ── Generation ──

def generate_page(topic_row: dict, dry_run: bool = False) -> dict:
    start = time.time()
    slug = make_slug(topic_row["topic"])

    existing = existing_valid_file(slug)
    if existing:
        return {
            "slug": slug, "path": str(existing),
            "duration_s": round(time.time() - start, 1),
            "attempts": 0, "skipped": True,
            "input_tokens": 0, "output_tokens": 0,
        }

    system = load_system_prompt()
    user_prompt = build_user_prompt(topic_row)

    if dry_run:
        print(f"\n{'='*60}")
        print(f"DRY RUN: {slug}")
        print(f"{'='*60}")
        print(f"System prompt: {len(system)} chars")
        print(f"User prompt:\n{user_prompt[:1000]}...")
        return {"slug": slug, "skipped": False, "dry_run": True, "duration_s": 0, "attempts": 0, "input_tokens": 0, "output_tokens": 0}

    TRADES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = TRADES_DIR / f"{slug}.json"
    totals = {"input_tokens": 0, "output_tokens": 0}
    attempts = 0
    last_error = ""
    messages = [{"role": "user", "content": user_prompt}]

    while attempts <= MAX_RETRIES:
        attempts += 1
        try:
            resp = CLIENT.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                system=system,
                messages=messages,
            )
        except Exception as e:
            last_error = f"API error: {e}"
            if attempts > MAX_RETRIES:
                break
            time.sleep(2 ** attempts)
            continue

        content = resp.content[0].text
        totals["input_tokens"] += resp.usage.input_tokens
        totals["output_tokens"] += resp.usage.output_tokens

        # Strip markdown fences if present
        content = re.sub(r"^```json\s*", "", content.strip())
        content = re.sub(r"\s*```$", "", content.strip())

        try:
            raw = json.loads(content)
        except json.JSONDecodeError as e:
            last_error = f"JSON parse error: {e}"
        else:
            try:
                page = TradePage.model_validate(raw)
                out_path.write_text(
                    json.dumps(page.model_dump(), indent=2, ensure_ascii=False) + "\n"
                )
                return {
                    "slug": slug, "path": str(out_path),
                    "duration_s": round(time.time() - start, 1),
                    "attempts": attempts, "skipped": False, **totals,
                }
            except ValidationError as e:
                last_error = f"Pydantic validation:\n{e}"

        if attempts > MAX_RETRIES:
            break
        print(f"  retry {attempts}/{MAX_RETRIES} for {slug}: {last_error.splitlines()[0]}", flush=True)
        messages.append({"role": "assistant", "content": content})
        messages.append({
            "role": "user",
            "content": (
                f"Your JSON failed validation:\n\n{last_error}\n\n"
                "Fix the issues and return ONLY the corrected JSON. No fences, no commentary."
            ),
        })

    raise RuntimeError(f"Failed after {MAX_RETRIES + 1} attempts for {slug}: {last_error}")


# ── CLI ──

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--row", type=int, help="Single row (1-indexed into product pages)")
    g.add_argument("--rows", type=str, help="Row range, e.g. '1-50'")
    g.add_argument("--all", action="store_true", help="All product pages")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts without calling API")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help=f"Parallel workers (default {MAX_WORKERS})")
    args = parser.parse_args()

    if not (args.row or args.rows or args.all):
        parser.print_help()
        return

    topics = load_product_topics()
    print(f"Loaded {len(topics)} product page topics")

    if args.row:
        indices = [args.row - 1]
    elif args.rows:
        a, b = args.rows.split("-", 1)
        indices = list(range(int(a) - 1, int(b)))
    else:
        indices = list(range(len(topics)))

    selected = [topics[i] for i in indices if i < len(topics)]
    print(f"Generating {len(selected)} pages (workers={args.workers})")

    total_in = total_out = errors = skipped = 0
    done = 0

    if args.dry_run:
        for t in selected[:3]:  # Only show first 3 in dry run
            generate_page(t, dry_run=True)
        print(f"\n(Showing 3 of {len(selected)} — remove --dry-run to generate)")
        return

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(generate_page, t): t for t in selected}
        for fut in as_completed(futures):
            t = futures[fut]
            done += 1
            try:
                r = fut.result()
            except Exception as e:
                print(f"[{done}/{len(selected)}] {t['topic']} → ERROR: {e}", flush=True)
                errors += 1
                continue

            total_in += r["input_tokens"]
            total_out += r["output_tokens"]

            if r["skipped"]:
                skipped += 1
                print(f"[{done}/{len(selected)}] SKIP (valid) | {r['slug']}", flush=True)
            else:
                print(
                    f"[{done}/{len(selected)}] OK | {r['duration_s']}s | "
                    f"attempts={r['attempts']} | {r['slug']}",
                    flush=True,
                )

    est_cost = (total_in / 1_000_000 * 3.0) + (total_out / 1_000_000 * 15.0)
    print(f"\n{'='*60}")
    print(f"DONE")
    print(f"{'='*60}")
    print(f"Generated:  {done - errors - skipped}")
    print(f"Skipped:    {skipped}")
    print(f"Errors:     {errors}")
    print(f"Input tok:  {total_in:,}")
    print(f"Output tok: {total_out:,}")
    print(f"Est cost:   ~${est_cost:.2f} USD (Sonnet pricing)")


if __name__ == "__main__":
    main()
