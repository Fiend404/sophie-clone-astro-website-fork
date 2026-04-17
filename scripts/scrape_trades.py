"""
Generate trade landing-page JSON files for Sophiie AI using Kimi K2.5.

Each trade slug gets a unique JSON with trade-specific content following
the schema used by src/pages/industries-why-sophiies/[slug].astro.

NOTE: The live Webflow site (www.sophiie.ai/industries-why-sophiies/{slug})
renders identical electricians template content for all 48 slugs — the CMS
fields were never populated per-trade. This script generates the unique
content using AI, following the same approach as edit_trades_with_kimi.py.

Usage:
    uv run --with openai python3 scripts/scrape_trades.py --list
    uv run --with openai python3 scripts/scrape_trades.py --slug accountants
    uv run --with openai python3 scripts/scrape_trades.py --all
    uv run --with openai python3 scripts/scrape_trades.py --all --force
    uv run --with openai python3 scripts/scrape_trades.py --all --dry-run
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from openai import AsyncOpenAI


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

MOONSHOT_API_KEY = "sk-lvBMVNvMnAyjtNIpNFWZjpMAv1J8jpw6Y4f9RjAjxnCOf89J"
MOONSHOT_BASE_URL = "https://api.moonshot.ai/v1"
MODEL_ID = "kimi-k2.5"

TRADES_DIR = Path(__file__).resolve().parent.parent / "src" / "data" / "trades"

# Rate limiting
RATE_LIMIT_SECONDS = 0.5
MAX_RETRIES = 3

# All 48 slugs from the Webflow sitemap
ALL_SLUGS = [
    "accountants",
    "adventure-and-experience-providers",
    "air-conditioning-hvac",
    "allied-health-services",
    "arborists",
    "architects-and-designers",
    "bookkeepers",
    "bricklaying",
    "builders-job",
    "car-dealerships",
    "carpenters",
    "cleaners",
    "concreting",
    "consultants",
    "corporate-legal-teams",
    "creative-professionals",
    "criminal-lawyers",
    "dental-clinics",
    "electricians",
    "family-law-firms",
    "fencing",
    "financial-planners",
    "fire-services",
    "fleet-managers",
    "flooring",
    "general-practitioners",
    "handyman-property-maintenance",
    "hardware-providers",
    "holistic-health-practices",
    "landscapers",
    "managed-service-providers-msps",
    "personal-trainers",
    "plastering",
    "plumbers",
    "pool-maintenance",
    "professional-painters",
    "roofing",
    "saas-companies",
    "spas-and-salons",
    "specialist-practices",
    "specialist-services",
    "specialists",
    "tech-consultants",
    "tilers",
    "tour-operators",
    "travel-agencies",
    "workshops-and-garages",
    "yoga-and-fitness-studios",
]

# Shared lottie URLs (same for every trade page)
LOTTIE_URLS = [
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1ef53a94fab750c43fb75_ele-anim-1.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f026c410d388038f8318_ele-anim-2.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f06ff9da6bd30333a269_ele-anim-3.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f09fed7bfca785fc8da9_ele-anim-4.json",
]

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You generate JSON data files for Sophiie AI trade landing pages. Each trade gets a unique page that promotes Sophiie (a 24/7 AI Office Manager for trade businesses).

You will be given a trade slug and must generate a complete JSON object following the exact schema and writing style below.

SCHEMA (every field required):
- slug: the trade slug exactly as given (e.g. "accountants")
- pageTitle: "24/7 AI Job Management Software for {Trade Name} | Sophiie AI"
- metaDescription: 1-2 sentences. "Run your {trade} business on autopilot. Sophiie [captures/answers/handles] [trade-specific verbs]..."
- heroTitle: "24/7 AI Job Management Software for {Trade Name}"
- heroSubtitle: "24/7 AI Office Manager for {Trade Name}"
- featuresHeading: "Why choose an AI office manager?" (keep this exact text for all trades)
- heroSideImg: "" (empty string - images will be added later)
- phoneSectionImg: "" (empty string - images will be added later)
- features: array of exactly 5 objects, each with:
  - title: trade-specific feature name (e.g. "AI Phone Answering for {Trade}")
  - desc: 2-3 sentences. Trade-specific benefit. Reference Australian context (ATO, GST, ACMA stats). Use Sophiie by name.
  - img: "" (empty string)
- steps: array of exactly 4 objects, each with:
  - num: "01" through "04"
  - title: step name
  - desc: 1 sentence. Trade-specific description of that step.
  - lottie: use these exact URLs in order:
    1: "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1ef53a94fab750c43fb75_ele-anim-1.json"
    2: "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f026c410d388038f8318_ele-anim-2.json"
    3: "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f06ff9da6bd30333a269_ele-anim-3.json"
    4: "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f09fed7bfca785fc8da9_ele-anim-4.json"
- faqs: array of exactly 4 objects with q and a. Each answer MUST start with "Yes."
- otherTrades: empty array []

WRITING STYLE:
- Tone: confident, benefit-led, conversational-professional
- Voice: second person ("your", "you"), Sophiie personified as she/her
- Sentence shape: short, declarative, verb-first, comma-stacked service lists
- AU English, AU integrations (Xero, MYOB, ServiceM8, Jobber, Stripe, Square)
- Reference real AU context where it fits (ATO, GST, BAS, EOFY, ACMA figures)
- Feature titles must name the trade specifically
- Step descriptions must reference trade-specific services and tools
- FAQ questions must be things a {trade} business owner would actually ask about AI/automation

OUTPUT: Return ONLY the JSON object. No markdown, no explanation, no code fences."""


# ---------------------------------------------------------------------------
# Slug to display name mapping (handles special cases)
# ---------------------------------------------------------------------------

DISPLAY_NAMES = {
    "air-conditioning-hvac": "HVAC & Air Conditioning",
    "builders-job": "Builders",
    "car-dealerships": "Car Dealerships",
    "corporate-legal-teams": "Corporate Legal Teams",
    "creative-professionals": "Creative Professionals",
    "criminal-lawyers": "Criminal Lawyers",
    "dental-clinics": "Dental Clinics",
    "family-law-firms": "Family Law Firms",
    "financial-planners": "Financial Planners",
    "fire-services": "Fire Services",
    "fleet-managers": "Fleet Managers",
    "general-practitioners": "General Practitioners",
    "handyman-property-maintenance": "Handyman & Property Maintenance",
    "hardware-providers": "Hardware Providers",
    "holistic-health-practices": "Holistic Health Practices",
    "allied-health-services": "Allied Health Services",
    "managed-service-providers-msps": "Managed Service Providers (MSPs)",
    "personal-trainers": "Personal Trainers",
    "pool-maintenance": "Pool Maintenance",
    "professional-painters": "Professional Painters",
    "saas-companies": "SaaS Companies",
    "spas-and-salons": "Spas & Salons",
    "specialist-practices": "Specialist Practices",
    "specialist-services": "Specialist Services",
    "tech-consultants": "Tech Consultants",
    "tour-operators": "Tour Operators",
    "travel-agencies": "Travel Agencies",
    "workshops-and-garages": "Workshops & Garages",
    "yoga-and-fitness-studios": "Yoga & Fitness Studios",
    "adventure-and-experience-providers": "Adventure & Experience Providers",
    "architects-and-designers": "Architects & Designers",
}


def slug_to_name(slug: str) -> str:
    """Convert slug to display name."""
    if slug in DISPLAY_NAMES:
        return DISPLAY_NAMES[slug]
    return slug.replace("-", " ").title()


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

async def generate_trade(client: AsyncOpenAI, slug: str) -> dict:
    """Generate a trade JSON for the given slug using Kimi K2.5."""
    trade_name = slug_to_name(slug)

    user_prompt = (
        f'Generate the complete JSON object for the trade slug: "{slug}"\n'
        f'Trade name for display: "{trade_name}"\n\n'
        f"Make all 5 features, 4 steps, and 4 FAQs specifically relevant to "
        f"{trade_name} businesses.\nReturn ONLY valid JSON."
    )

    response = await client.chat.completions.create(
        model=MODEL_ID,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )

    text = response.choices[0].message.content.strip()
    # Remove markdown code fences if model wraps output
    if text.startswith("```"):
        text = text.split("\n", 1)[1]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    data = json.loads(text)
    return data


def validate_trade_json(data: dict, slug: str) -> list[str]:
    """Validate that the generated JSON matches the required schema.
    Returns a list of error messages (empty = valid).
    """
    errors = []

    required_keys = [
        "slug", "pageTitle", "metaDescription", "heroTitle", "heroSubtitle",
        "features", "steps", "faqs", "otherTrades",
    ]
    for key in required_keys:
        if key not in data:
            errors.append(f"Missing key: {key}")

    if data.get("slug") != slug:
        errors.append(f"slug mismatch: expected '{slug}', got '{data.get('slug')}'")

    features = data.get("features", [])
    if len(features) != 5:
        errors.append(f"features count: expected 5, got {len(features)}")
    for i, f in enumerate(features):
        for k in ("title", "desc", "img"):
            if k not in f:
                errors.append(f"features[{i}] missing key: {k}")

    steps = data.get("steps", [])
    if len(steps) != 4:
        errors.append(f"steps count: expected 4, got {len(steps)}")
    for i, s in enumerate(steps):
        for k in ("num", "title", "desc", "lottie"):
            if k not in s:
                errors.append(f"steps[{i}] missing key: {k}")
        if i < len(LOTTIE_URLS) and s.get("lottie") != LOTTIE_URLS[i]:
            errors.append(f"steps[{i}] wrong lottie URL")

    faqs = data.get("faqs", [])
    if len(faqs) != 4:
        errors.append(f"faqs count: expected 4, got {len(faqs)}")
    for i, faq in enumerate(faqs):
        if "q" not in faq or "a" not in faq:
            errors.append(f"faqs[{i}] missing q or a")
        elif not faq["a"].startswith("Yes."):
            errors.append(f"faqs[{i}] answer does not start with 'Yes.'")

    return errors


def fix_common_issues(data: dict, slug: str) -> dict:
    """Fix common AI generation issues in-place."""
    # Ensure slug matches
    data["slug"] = slug

    # Ensure lottie URLs are correct
    for i, step in enumerate(data.get("steps", [])):
        if i < len(LOTTIE_URLS):
            step["lottie"] = LOTTIE_URLS[i]

    # Ensure otherTrades is empty array
    data["otherTrades"] = []

    # Ensure images are empty strings
    data.setdefault("heroSideImg", "")
    data.setdefault("phoneSectionImg", "")
    for f in data.get("features", []):
        f.setdefault("img", "")

    # Ensure featuresHeading is set
    data.setdefault("featuresHeading", "Why choose an AI office manager?")

    return data


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def process_slug(
    client: AsyncOpenAI,
    slug: str,
    force: bool = False,
    dry_run: bool = False,
) -> tuple[str, bool, str]:
    """Process a single slug. Returns (slug, success, message)."""
    out_path = TRADES_DIR / f"{slug}.json"

    if out_path.exists() and not force:
        return slug, True, "SKIP (exists)"

    if dry_run:
        return slug, True, "DRY RUN"

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            data = await generate_trade(client, slug)
            data = fix_common_issues(data, slug)

            errors = validate_trade_json(data, slug)
            if errors:
                print(f"  [{slug}] Validation errors (attempt {attempt}): {errors}")
                if attempt < MAX_RETRIES:
                    time.sleep(RATE_LIMIT_SECONDS)
                    continue
                return slug, False, f"FAIL: {errors}"

            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.write("\n")

            return slug, True, f"OK -> {out_path.name}"

        except json.JSONDecodeError as e:
            msg = f"JSON parse error (attempt {attempt}): {e}"
            print(f"  [{slug}] {msg}")
            if attempt < MAX_RETRIES:
                time.sleep(RATE_LIMIT_SECONDS)
                continue
            return slug, False, f"FAIL: {msg}"

        except Exception as e:
            msg = f"Error (attempt {attempt}): {e}"
            print(f"  [{slug}] {msg}")
            if attempt < MAX_RETRIES:
                time.sleep(RATE_LIMIT_SECONDS)
                continue
            return slug, False, f"FAIL: {msg}"

    return slug, False, "FAIL: max retries exceeded"


async def main():
    parser = argparse.ArgumentParser(
        description="Generate trade landing-page JSON files for Sophiie AI",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--slug", type=str, help="Generate JSON for a single trade slug")
    group.add_argument("--all", action="store_true", help="Generate all missing trade JSONs")
    group.add_argument("--list", action="store_true", help="List missing trade slugs")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be generated")

    args = parser.parse_args()

    # Determine which slugs are missing
    existing = {f.stem for f in TRADES_DIR.glob("*.json")}
    missing = [s for s in ALL_SLUGS if s not in existing]

    if args.list:
        print(f"Total slugs: {len(ALL_SLUGS)}")
        print(f"Existing: {len([s for s in ALL_SLUGS if s in existing])}")
        print(f"Missing: {len(missing)}")
        print()
        for s in missing:
            print(f"  {s}")
        return

    # Determine target slugs
    if args.slug:
        if args.slug not in ALL_SLUGS:
            print(f"Unknown slug: {args.slug}")
            print(f"Valid slugs: {', '.join(ALL_SLUGS)}")
            sys.exit(1)
        targets = [args.slug]
    else:
        targets = missing if not args.force else ALL_SLUGS

    if not targets:
        print("Nothing to generate - all trade JSONs already exist.")
        print("Use --force to overwrite existing files.")
        return

    print(f"Generating {len(targets)} trade JSON(s)...")
    if args.dry_run:
        print("(DRY RUN - no files will be written)")
    print()

    client = AsyncOpenAI(api_key=MOONSHOT_API_KEY, base_url=MOONSHOT_BASE_URL)

    results = []
    for i, slug in enumerate(targets, 1):
        print(f"[{i}/{len(targets)}] {slug}...", end=" ", flush=True)
        slug_result = await process_slug(client, slug, args.force, args.dry_run)
        results.append(slug_result)
        _, success, msg = slug_result
        print(msg)
        sys.stdout.flush()

        if not args.dry_run and i < len(targets):
            time.sleep(RATE_LIMIT_SECONDS)

    # Summary
    ok = sum(1 for _, s, _ in results if s)
    fail = sum(1 for _, s, _ in results if not s)
    print(f"\nDone: {ok} succeeded, {fail} failed out of {len(results)} total")

    if fail > 0:
        print("\nFailed slugs:")
        for slug, success, msg in results:
            if not success:
                print(f"  {slug}: {msg}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
