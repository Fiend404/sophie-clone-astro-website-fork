"""Generate 216 industry×feature matrix SEO pages using Claude Sonnet 4.5 via OpenRouter.

Reads the 24×9 matrix from industry-feature-matrix.json, checks existing
src/data/trades/ JSONs for semantic duplicates (same industry+feature combo
regardless of slug format), and generates missing pages.

Prerequisites:
  uv add openai pydantic

Usage:
  # Generate a single page (1-indexed)
  uv run python3 generate_industry-feature-matrix_pages_claude.py --row 1

  # Generate a range
  uv run python3 generate_industry-feature-matrix_pages_claude.py --rows 1-50

  # Generate all 216 matrix pages
  uv run python3 generate_industry-feature-matrix_pages_claude.py --all

  # Dry run (print prompt, don't call API)
  uv run python3 generate_industry-feature-matrix_pages_claude.py --row 1 --dry-run

  # List what would be generated vs skipped
  uv run python3 generate_industry-feature-matrix_pages_claude.py --all --dry-run
"""
from __future__ import annotations
import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator

# ── Paths ──
PROJECT_ROOT = Path(__file__).parent
MATRIX_JSON = PROJECT_ROOT / "industry-feature-matrix.json"
TRADES_DIR = PROJECT_ROOT / "src" / "data" / "trades"
SYSTEM_PROMPT_FILE = PROJECT_ROOT / "SOPHIIE_SEO_SYSTEM_PROMPT.md"

# ── API config ──
CLIENT = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key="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",
)
MODEL = "anthropic/claude-sonnet-4.5"
MAX_RETRIES = 2
MAX_WORKERS = 5

# ── CDN assets ──
FEATURE_IMG_FILENAMES = [
    "content-5.jpg",
    "content-3.jpg",
    "ai-office.jpg",
    "ai-msg.jpg",
    "improve-customer.jpg",
]

LOTTIE_URLS = [
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1ef53a94fab750c43fb75_ele-anim-1.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f026c410d388038f8318_ele-anim-2.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f06ff9da6bd30333a269_ele-anim-3.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f09fed7bfca785fc8da9_ele-anim-4.json",
]

# ── Feature keyword map for semantic dedup ──
# Maps keywords found in existing trade slugs to Sophiie feature slugs.
FEATURE_KEYWORD_MAP = {
    "ai-phone-answering": [
        "phone-answering", "answering-service", "receptionist", "call-center",
        "virtual-receptionist", "after-hours",
    ],
    "jobs-manager": [
        "job-management", "jobs-manager", "field-service", "dispatch",
        "work-order", "job-tracking", "job-costing",
    ],
    "customer-crm": [
        "crm", "customer-management", "lead-management", "lead-generation",
        "lead-prospecting",
    ],
    "ai-quotes": [
        "quote", "quoting", "estimat", "proposal", "bid-tracking",
    ],
    "invoicing": [
        "invoice", "invoicing", "billing", "accounting", "bookkeeping",
        "payment",
    ],
    "smart-scheduling": [
        "scheduling", "booking", "calendar", "appointment",
    ],
    "ai-email-responder": [
        "email-responder", "email-reply",
    ],
    "ai-text-messaging": [
        "text-messaging", "messaging", "sms",
    ],
    "ai-chatbot": [
        "chatbot", "chat-bot", "website-chat",
    ],
}

# ── Industry slug aliases ──
# Some existing trade slugs use different industry names than our matrix.
INDUSTRY_ALIASES = {
    "plumber": "plumbing",
    "plumbers": "plumbing",
    "electrician": "electrical",
    "electricians": "electrical",
    "roofer": "roofing",
    "roofers": "roofing",
    "painter": "painting",
    "painters": "painting",
    "landscaper": "landscaping",
    "landscapers": "landscaping",
    "locksmith": "locksmith",
    "locksmiths": "locksmith",
    "handyman": "handyman",
    "hvac": "hvac",
    "pest-control": "pest-control",
    "lawn-care": "lawn-care",
    "cleaning": "cleaning",
    "cleaning-services": "cleaning",
    "flooring": "flooring",
    "fencing": "fencing",
    "fence-contractor": "fencing",
    "carpentry": "carpentry",
    "carpenter": "carpentry",
    "pool-service": "pool-service",
    "pool": "pool-service",
    "pressure-washing": "pressure-washing",
    "window-cleaner": "window-cleaning",
    "window-cleaners": "window-cleaning",
    "window-cleaning": "window-cleaning",
    "auto-detailing": "auto-detailing",
    "appliance-repair": "appliance-repair",
    "junk-removal": "junk-removal",
    "solar": "solar",
    "solar-installer": "solar",
    "arborist": "arborist",
    "concrete": "concrete-paving",
    "concrete-contractor": "concrete-paving",
    "concreting": "concrete-paving",
    "paving": "concrete-paving",
    "mold-remediation": "mold-water-damage",
    "water-damage": "mold-water-damage",
    "mold-water-damage": "mold-water-damage",
    "roofing": "roofing",
    "plumbing": "plumbing",
    "electrical": "electrical",
    "painting": "painting",
    "landscaping": "landscaping",
    "fencing": "fencing",
    "carpentry": "carpentry",
}


# ── Pydantic schema ──

class Feature(BaseModel):
    title: str
    desc: str
    img: str


class Step(BaseModel):
    num: str = Field(..., pattern=r"^\d{2}$")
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
    def other_trades_empty(cls, v: list) -> list:
        if v:
            raise ValueError("otherTrades must be []")
        return v

    @field_validator("metaDescription")
    @classmethod
    def meta_length(cls, v: str) -> str:
        if len(v) < 120:
            raise ValueError(f"metaDescription too short ({len(v)} chars, need 120+)")
        if len(v) > 160:
            raise ValueError(f"metaDescription too long ({len(v)} chars, max 160)")
        return v


# ── Semantic dedup ──

def classify_existing_slug(slug: str, industry_slugs: set[str]) -> tuple[str | None, str | None]:
    """Classify an existing trade JSON slug into (industry_slug, feature_slug).

    Returns (None, None) if the slug can't be mapped to a known combo.
    """
    # Find industry
    matched_industry = None
    for alias, canonical in sorted(INDUSTRY_ALIASES.items(), key=lambda x: -len(x[0])):
        if alias in slug:
            matched_industry = canonical
            break

    # Find feature
    matched_feature = None
    for feature_slug, keywords in FEATURE_KEYWORD_MAP.items():
        for kw in keywords:
            if kw in slug:
                matched_feature = feature_slug
                break
        if matched_feature:
            break

    return matched_industry, matched_feature


def build_existing_coverage(industry_slugs: set[str]) -> set[tuple[str, str]]:
    """Scan all existing trade JSONs and return set of (industry_slug, feature_slug) pairs."""
    covered = set()
    if not TRADES_DIR.exists():
        return covered

    for f in TRADES_DIR.glob("*.json"):
        slug = f.stem
        ind, feat = classify_existing_slug(slug, industry_slugs)
        if ind and feat:
            covered.add((ind, feat))

    return covered


# ── Prompt builder ──

def load_system_prompt() -> str:
    if SYSTEM_PROMPT_FILE.exists():
        return SYSTEM_PROMPT_FILE.read_text()
    return (
        "You are generating SEO page content for Sophiie.ai, an AI-powered office manager "
        "for Australian trades businesses (~$300/mo). Each page targets a specific feature x "
        "industry combination. Content must match the target feature exactly. Australian English only."
    )


def build_user_prompt(entry: dict) -> str:
    industry = entry["industry"]
    industry_slug = entry["industry_slug"]
    feature = entry["feature"]
    feature_slug = entry["feature_slug"]
    slug = entry["page_slug"]
    cdn = f"https://sophie-trade-images.b-cdn.net/{industry_slug}"
    feat_imgs = [f"{cdn}/{f}" for f in FEATURE_IMG_FILENAMES]

    return f"""Generate a JSON object for this Sophiie.ai SEO page:

TOPIC: {feature} for {industry}
CATEGORY (Sophiie feature): {feature}
INDUSTRY: {industry}
SLUG: {slug}

IMPORTANT RULES:
- Every feature title and description must be about {feature} for {industry} businesses
- Do NOT drift into other Sophiie features — this page is ONLY about {feature}
- Australian English spelling (organise, specialise, colour, favour)
- Australian business context (ABN, Xero/MYOB, tradies, BAS)
- Industry-specific scenarios, pain points, and workflow examples for {industry}
- Do NOT offer the trade service itself — this is about SOFTWARE for {industry} businesses
- Sophiie is the AI engine that powers {feature} — frame all copy around Sophiie delivering this capability

STRICT FIELD REQUIREMENTS:
- slug: "{slug}" (use exactly this)
- pageTitle: "{feature} for {industry} | 24/7 AI Office Manager | Sophiie AI"
- metaDescription: MUST be 120-160 characters. Count carefully. No exceptions.
- heroTitle: benefit-led, mentions {feature} and {industry}
- heroSubtitle: one sentence, topic-specific outcome
- featuresHeading: "Why choose {feature} for {industry}?"
- features: exactly 5 objects. Each desc MUST be 60-90 words. Each title names a specific angle of {feature}, not a generic Sophiie product line.
- steps: exactly 4 objects. num is zero-padded ("01" to "04"). Each step describes how a {industry} business uses {feature} day-to-day.
- faqs: exactly 4 objects. Questions must be specific to {feature} for {industry}.
- otherTrades: [] (always empty)

Use these exact image URLs for the 5 features (in order):
{json.dumps(feat_imgs, indent=2)}

Use these exact lottie URLs for the 4 steps (in order):
{json.dumps(LOTTIE_URLS, indent=2)}

heroSideImg: "{cdn}/trade-banner.jpg"
phoneSectionImg: "{cdn}/sec-image.jpg"

Return ONLY the raw JSON object. No markdown fences. No commentary. No trailing text."""


# ── Generation ──

def generate_page(entry: dict, system: str, dry_run: bool = False) -> dict:
    slug = entry["page_slug"]
    start = time.time()

    # Skip if file already exists and is valid
    out_path = TRADES_DIR / f"{slug}.json"
    if out_path.exists():
        try:
            raw = json.loads(out_path.read_text())
            TradePage.model_validate(raw)
            return {
                "slug": slug, "path": str(out_path),
                "duration_s": round(time.time() - start, 1),
                "attempts": 0, "skipped": True, "reason": "file_exists",
                "input_tokens": 0, "output_tokens": 0,
            }
        except (json.JSONDecodeError, ValidationError):
            pass  # File exists but invalid — regenerate

    user_prompt = build_user_prompt(entry)

    if dry_run:
        return {
            "slug": slug, "skipped": False, "dry_run": True,
            "duration_s": 0, "attempts": 0,
            "input_tokens": 0, "output_tokens": 0,
            "prompt_len": len(user_prompt),
        }

    TRADES_DIR.mkdir(parents=True, exist_ok=True)
    totals = {"input_tokens": 0, "output_tokens": 0}
    attempts = 0
    last_error = ""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_prompt},
    ]

    while attempts <= MAX_RETRIES:
        attempts += 1
        try:
            resp = CLIENT.chat.completions.create(
                model=MODEL,
                messages=messages,
                max_tokens=4096,
            )
        except Exception as e:
            last_error = f"API error: {e}"
            if attempts > MAX_RETRIES:
                break
            time.sleep(2 ** attempts)
            continue

        content = resp.choices[0].message.content
        if resp.usage:
            totals["input_tokens"] += resp.usage.prompt_tokens
            totals["output_tokens"] += resp.usage.completion_tokens

        # Strip markdown fences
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
                last_error = str(e)

        if attempts > MAX_RETRIES:
            break

        print(f"  retry {attempts}/{MAX_RETRIES} for {slug}: {last_error.splitlines()[0]}", flush=True)
        # Append conversation for self-correction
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
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--row", type=int, help="Single matrix entry (1-indexed)")
    g.add_argument("--rows", type=str, help="Range, e.g. '1-50'")
    g.add_argument("--all", action="store_true", help="All 216 matrix pages")
    parser.add_argument("--dry-run", action="store_true", help="Print stats without calling API")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help=f"Parallel workers (default {MAX_WORKERS})")
    parser.add_argument("--no-dedup", action="store_true", help="Skip semantic dedup, generate all requested")
    args = parser.parse_args()

    if not (args.row or args.rows or args.all):
        parser.print_help()
        return

    # Load matrix
    matrix_data = json.loads(MATRIX_JSON.read_text())
    matrix = matrix_data["matrix"]
    industries = {i["slug"] for i in matrix_data["industries"]}
    print(f"Loaded matrix: {len(matrix)} entries ({len(matrix_data['industries'])} industries x {len(matrix_data['features'])} features)")

    # Semantic dedup
    if not args.no_dedup:
        existing_coverage = build_existing_coverage(industries)
        print(f"Existing coverage: {len(existing_coverage)} industry+feature combos already have pages")

        # Mark matrix entries that are covered
        for entry in matrix:
            pair = (entry["industry_slug"], entry["feature_slug"])
            entry["_covered"] = pair in existing_coverage
    else:
        for entry in matrix:
            entry["_covered"] = False

    # Select rows
    if args.row:
        indices = [args.row - 1]
    elif args.rows:
        a, b = args.rows.split("-", 1)
        indices = list(range(int(a) - 1, int(b)))
    else:
        indices = list(range(len(matrix)))

    selected = [matrix[i] for i in indices if i < len(matrix)]
    to_generate = [e for e in selected if not e["_covered"]]
    to_skip = [e for e in selected if e["_covered"]]

    print(f"Selected: {len(selected)} | To generate: {len(to_generate)} | Skipped (dedup): {len(to_skip)}")

    if to_skip and args.dry_run:
        print(f"\nSkipped (existing coverage):")
        for e in to_skip[:20]:
            print(f"  {e['industry_slug']:20s} + {e['feature_slug']:25s}")
        if len(to_skip) > 20:
            print(f"  ... and {len(to_skip) - 20} more")

    if not to_generate:
        print("Nothing to generate.")
        return

    if args.dry_run:
        print(f"\nWould generate:")
        for e in to_generate[:20]:
            print(f"  {e['page_slug']}")
        if len(to_generate) > 20:
            print(f"  ... and {len(to_generate) - 20} more")

        # Estimate cost: ~2100 in + ~2100 out tokens per page (from test run)
        est_in = len(to_generate) * 2100
        est_out = len(to_generate) * 2100
        # Sonnet 4.5 via OpenRouter: $3/M input, $15/M output
        est_cost = (est_in / 1_000_000 * 3.0) + (est_out / 1_000_000 * 15.0)
        print(f"\nEstimated tokens: ~{est_in:,} in / ~{est_out:,} out")
        print(f"Estimated cost:   ~${est_cost:.2f} USD")
        return

    system = load_system_prompt()
    total_in = total_out = errors = generated = file_skipped = 0
    done = 0

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(generate_page, e, system): e for e in to_generate}
        for fut in as_completed(futures):
            entry = futures[fut]
            done += 1
            try:
                r = fut.result()
            except Exception as e:
                print(f"[{done}/{len(to_generate)}] ERROR | {entry['page_slug']} | {e}", flush=True)
                errors += 1
                continue

            total_in += r["input_tokens"]
            total_out += r["output_tokens"]

            if r["skipped"]:
                file_skipped += 1
                print(f"[{done}/{len(to_generate)}] SKIP (valid file) | {r['slug']}", flush=True)
            else:
                generated += 1
                print(
                    f"[{done}/{len(to_generate)}] OK | {r['duration_s']}s | "
                    f"attempts={r['attempts']} | {r['slug']}",
                    flush=True,
                )

    # Sonnet 4.5 via OpenRouter pricing
    est_cost = (total_in / 1_000_000 * 3.0) + (total_out / 1_000_000 * 15.0)
    print(f"\n{'='*60}")
    print(f"DONE")
    print(f"{'='*60}")
    print(f"Generated:      {generated}")
    print(f"Skipped (dedup):{len(to_skip)}")
    print(f"Skipped (file): {file_skipped}")
    print(f"Errors:         {errors}")
    print(f"Input tokens:   {total_in:,}")
    print(f"Output tokens:  {total_out:,}")
    print(f"Est cost:       ~${est_cost:.2f} USD (Sonnet 4.5 via OpenRouter)")


if __name__ == "__main__":
    main()
