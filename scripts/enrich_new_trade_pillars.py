"""Enrich the 10 newly-added trade pillar pages with industry-specific copy
and three new depth sections (challenges, comparison, testimonials).

Reuses Moonshot Kimi K2.5 via the OpenAI-compat endpoint — same client and
retry-on-ValidationError loop as run_moonshot_write_industry_page.py — but
operates on EXISTING industry-landing JSONs rather than scaffolding new ones.

Usage:
  uv run --with openai --with pydantic python3 scripts/enrich_new_trade_pillars.py --slug solar
  uv run --with openai --with pydantic python3 scripts/enrich_new_trade_pillars.py --all
  uv run --with openai --with pydantic python3 scripts/enrich_new_trade_pillars.py --slug solar --dry-run
  uv run --with openai --with pydantic python3 scripts/enrich_new_trade_pillars.py --all --skip-llm
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LANDING_DIR = PROJECT_ROOT / "src" / "data" / "industry-landing"
TRADES_DIR = PROJECT_ROOT / "src" / "data" / "trades"

# The 10 new trades that need enrichment
NEW_TRADES = [
    "appliance-repair",
    "auto-detailing",
    "junk-removal",
    "lawn-care",
    "locksmith",
    "mold-water-damage",
    "pest-control",
    "pressure-washing",
    "solar",
    "window-cleaning",
]

# Few-shot exemplars chosen to span flavours:
#   plumber       → emergency / after-hours dispatch
#   electricians  → regulated / compliance-heavy
#   cleaners      → recurring service
#   roofing       → project + inspection
EXEMPLAR_SLUGS = ["plumber", "electricians", "cleaners", "roofing"]

# Trade-slug → token used in src/data/trades/ sub-service filenames.
# Each new trade has its own naming convention (e.g. solar → "solar-installers",
# locksmith → "locksmiths", mold-water-damage → both "mold-water-damage" and
# "mold-remediation"). The script enumerates files matching any of these tokens.
SLUG_TOKENS: dict[str, list[str]] = {
    "appliance-repair": ["appliance-repair"],
    "auto-detailing": ["auto-detailing"],
    "junk-removal": ["junk-removal"],
    "lawn-care": ["lawn-care"],
    "locksmith": ["locksmith", "locksmiths"],
    "mold-water-damage": ["mold-water-damage", "mold-remediation"],
    "pest-control": ["pest-control"],
    "pressure-washing": ["pressure-washing"],
    "solar": ["solar-installer", "solar-installers", "solar"],
    "window-cleaning": ["window-cleaner", "window-cleaners", "window-cleaning"],
}

# Canonical priority for backfilling featuredSubServices. The leftmost prefix
# that matches a candidate slug wins; ties broken by slug alpha order.
CANONICAL_PRIORITY = [
    "ai-phone-answering",
    "customer-crm",
    "smart-scheduling",
    "jobs-manager",
    "invoicing",
    "quoting",
    "ai-text-messaging",
    "ai-email-responder",
    "ai-chatbot",
]

TARGET_SUBSERVICES_MIN = 7
TARGET_SUBSERVICES_MAX = 9

MAX_RETRIES = 5

CLIENT = OpenAI(
    base_url="https://api.moonshot.ai/v1",
    api_key="sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD",
)


# ── Pydantic schema for the enriched LLM output ────────────────────────────

class Faq(BaseModel):
    q: str = Field(min_length=20, max_length=200)
    a: str = Field(min_length=280)        # ≥~55 words

class Feature(BaseModel):
    title: str = Field(min_length=10, max_length=80)
    desc: str = Field(min_length=280)     # ≥~55 words

class Step(BaseModel):
    num: str
    title: str
    desc: str = Field(min_length=220)     # ≥~42 words

class Challenge(BaseModel):
    title: str
    desc: str = Field(min_length=220)     # ≥~42 words

class Testimonial(BaseModel):
    quote: str = Field(min_length=180)    # ≥~35 words
    name: str
    role: str

class ComparisonRow(BaseModel):
    capability: str
    sophiie: str
    humanReceptionist: str
    voicemail: str

class EnrichedPillar(BaseModel):
    metaDescription: str = Field(min_length=140, max_length=180)
    heroSubtitle: str = Field(min_length=60, max_length=180)
    ctaTitle: str
    ctaBody: str = Field(min_length=140)
    faqs: List[Faq] = Field(min_length=7, max_length=8)
    features: List[Feature] = Field(min_length=6, max_length=6)
    steps: List[Step] = Field(min_length=4, max_length=4)
    challenges: List[Challenge] = Field(min_length=4, max_length=4)
    testimonials: List[Testimonial] = Field(min_length=2, max_length=3)
    comparison: List[ComparisonRow] = Field(min_length=5, max_length=6)

    @field_validator("steps")
    @classmethod
    def steps_numbered(cls, v: list[Step]) -> list[Step]:
        expected = ["01", "02", "03", "04"]
        if [s.num for s in v] != expected:
            raise ValueError(f"steps.num must be {expected}, got {[s.num for s in v]}")
        return v


# ── Deterministic sub-service dedupe + backfill ────────────────────────────

def _candidate_pool(slug: str) -> list[str]:
    """Return sub-service slugs from src/data/trades/ matching any SLUG_TOKENS[slug]."""
    tokens = SLUG_TOKENS[slug]
    available = {p.stem for p in TRADES_DIR.glob("*.json")}
    matches: set[str] = set()
    for fname in available:
        for token in tokens:
            # Match either `*-for-{token}` suffix OR `{token}-*` prefix OR exact `{token}`.
            if (
                fname.endswith(f"-for-{token}")
                or fname.endswith(f"-{token}")
                or fname.startswith(f"{token}-")
                or fname == f"ai-{token}"
                or fname == token
            ):
                matches.add(fname)
    return sorted(matches)


def _priority_key(candidate: str) -> tuple[int, str]:
    """Lower is better. Order by CANONICAL_PRIORITY prefix match, else alpha."""
    for i, prefix in enumerate(CANONICAL_PRIORITY):
        if candidate.startswith(prefix):
            return (i, candidate)
    return (len(CANONICAL_PRIORITY), candidate)


def dedupe_and_backfill_subservices(slug: str, current: list[str]) -> list[str]:
    """Drop duplicates and slugs that don't exist on disk; backfill to >= TARGET_SUBSERVICES_MIN."""
    pool = _candidate_pool(slug)
    pool_set = set(pool)

    # 1. Keep existing entries in order, deduped, that exist on disk
    seen: set[str] = set()
    kept: list[str] = []
    for s in current:
        if s in seen:
            continue
        if s not in pool_set:
            continue
        seen.add(s)
        kept.append(s)

    # 2. Backfill from the pool in canonical priority order
    backfill = sorted([c for c in pool if c not in seen], key=_priority_key)
    for c in backfill:
        if len(kept) >= TARGET_SUBSERVICES_MAX:
            break
        kept.append(c)
        seen.add(c)

    if len(kept) < TARGET_SUBSERVICES_MIN:
        raise RuntimeError(
            f"{slug}: only {len(kept)} sub-service candidates available "
            f"(target {TARGET_SUBSERVICES_MIN}). Pool: {pool}"
        )

    return kept[:TARGET_SUBSERVICES_MAX]


# ── Prompt construction ────────────────────────────────────────────────────

REWRITEABLE_KEYS = ["metaDescription", "heroSubtitle", "ctaTitle", "ctaBody", "faqs", "features", "steps"]


def _trim_exemplar(slug: str) -> dict:
    """Load an established trade JSON and keep only rewriteable fields + identity context."""
    path = LANDING_DIR / f"{slug}.json"
    full = json.loads(path.read_text())
    return {
        "slug": full["slug"],
        "industryLabel": full["industryLabel"],
        "heroTitle": full["heroTitle"],
        **{k: full[k] for k in REWRITEABLE_KEYS if k in full},
    }


SYSTEM_PROMPT = """You are a senior B2B SaaS copywriter for Sophiie AI, an AI office manager (AI receptionist + scheduling + CRM + quoting + invoicing) for trade and home-service businesses.

Your job: rewrite the content of a trade-pillar landing page so it reads as deeply industry-specific — referencing the real workflows, terminology, regulations, equipment, customer dynamics, and pain points of THIS particular trade. Do NOT produce boilerplate that swaps a trade noun into a generic template.

Output a single JSON object matching the EnrichedPillar schema. No markdown fences, no commentary, no prefix/suffix prose.

Quality rules:
- Write in Australian English (e.g. "organise", "behaviour", "specialised").
- Every FAQ answer must include at least one industry-specific noun, workflow, or compliance detail (not just the trade name swapped in).
- Each feature description must reference at least one concrete operational detail unique to this trade (tools, materials, certifications, customer journey moments, scheduling constraints, etc.).
- Each step description must be specific to how Sophiie's AI office manager handles work in this trade — name the integrations, jobs, or compliance actions where relevant.
- Challenges: 4 named challenges that are uniquely characteristic of this trade. Each title is short (≤6 words). Each desc is 25–45 words.
- Testimonials: 2–3 composite quotes attributed to plausible operator personas with realistic business names and roles (e.g. "Operations Manager, Bright Solar Co"). Each quote 25–55 words. Quotes must describe specific outcomes (% revenue, hours saved, jobs booked) and at least one trade-specific scenario.
- Comparison: 5–6 capabilities relevant to this trade, comparing Sophiie vs Human receptionist vs Voicemail. Each cell ≤10 words. Capabilities must be trade-specific (not generic "answers calls").
- Total prose across faqs + features + steps + challenges + testimonials + comparison + meta + cta MUST exceed 1,800 words. Write generously — each FAQ answer 55–80 words, each feature description 55–80 words, each step description 45–60 words, each challenge description 45–60 words, each testimonial 35–55 words.
- No emojis. No headings inside string values. No URLs. No Markdown fences."""


def build_user_prompt(target: dict, exemplars: list[dict]) -> str:
    examples_block = "\n\n".join(
        f"### Exemplar: /trade/{ex['slug']}\n```json\n{json.dumps(ex, indent=2, ensure_ascii=False)}\n```"
        for ex in exemplars
    )
    target_block = json.dumps(
        {
            "slug": target["slug"],
            "industryLabel": target["industryLabel"],
            "heroTitle": target["heroTitle"],
            # Pass the current copy as a "do-not-copy" anchor — Kimi sees what
            # the boilerplate looks like and should diverge from it.
            "currentBoilerplate": {k: target[k] for k in REWRITEABLE_KEYS if k in target},
        },
        indent=2,
        ensure_ascii=False,
    )
    return f"""Below are 4 EXEMPLAR established trade pillars. Study their tone and depth — they show the bar you must meet, but DO NOT copy their language verbatim. Each is industry-specific to its own trade.

{examples_block}

---

Now rewrite the content for THIS trade pillar. The "currentBoilerplate" field is the existing generic copy — your job is to replace it with deeply trade-specific copy that diverges substantively from the boilerplate.

TARGET:
{target_block}

Output ONLY the JSON object matching the EnrichedPillar schema, with these top-level keys:
  metaDescription, heroSubtitle, ctaTitle, ctaBody,
  faqs (7-8 items, each {{q, a}}),
  features (exactly 6 items, each {{title, desc}}),
  steps (exactly 4 items, each {{num: "01".."04", title, desc}}),
  challenges (exactly 4 items, each {{title, desc}}),
  testimonials (2-3 items, each {{quote, name, role}}),
  comparison (5-6 items, each {{capability, sophiie, humanReceptionist, voicemail}}).

No markdown fences. No commentary. Just the JSON object."""


# ── LLM call ───────────────────────────────────────────────────────────────

def call_kimi(messages: list[dict]) -> tuple[str, dict]:
    """Call Moonshot Kimi K2.5 with exponential-backoff retry on 429/5xx."""
    import random
    from openai import APIError, RateLimitError

    backoff = 4.0
    for attempt in range(6):
        try:
            resp = CLIENT.chat.completions.create(
                model="kimi-k2.5",
                messages=messages,
                temperature=1,
                response_format={"type": "json_object"},
            )
            break
        except (RateLimitError, APIError) as e:
            msg = str(e)
            is_429 = "429" in msg or "overloaded" in msg.lower() or "rate" in msg.lower()
            is_5xx = any(code in msg for code in ("500", "502", "503", "504"))
            if not (is_429 or is_5xx) or attempt == 5:
                raise
            jitter = random.uniform(0, 2)
            wait = backoff + jitter
            print(f"  transient ({msg.splitlines()[0][:80]}); backoff {wait:.1f}s", flush=True)
            time.sleep(wait)
            backoff = min(backoff * 2, 60)

    content = resp.choices[0].message.content
    usage = {
        "input_tokens": resp.usage.prompt_tokens,
        "output_tokens": resp.usage.completion_tokens,
        "cached_tokens": getattr(resp.usage, "prompt_cache_hit_tokens", 0) or 0,
    }
    return content, usage


WORD_TARGET = 1700


def _prose_word_count(page: "EnrichedPillar") -> int:
    return sum(
        len(s.split())
        for s in _walk_strings(page.model_dump())
    )


def llm_enrich(target: dict, exemplars: list[dict]) -> tuple["EnrichedPillar", dict]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(target, exemplars)},
    ]
    totals = {"input_tokens": 0, "output_tokens": 0, "cached_tokens": 0}
    last_error = ""
    last_valid_page: "EnrichedPillar | None" = None
    last_valid_words = 0
    attempts = 0

    while attempts < MAX_RETRIES:
        attempts += 1
        content, usage = call_kimi(messages)
        for k in totals:
            totals[k] += usage[k]
        try:
            raw = json.loads(content)
        except json.JSONDecodeError as e:
            last_error = f"JSON parse error: {e}"
        else:
            try:
                page = EnrichedPillar.model_validate(raw)
                words = _prose_word_count(page)
                # Always keep the best (highest-word) schema-valid result as fallback
                if words > last_valid_words:
                    last_valid_page = page
                    last_valid_words = words
                if words >= WORD_TARGET:
                    totals["attempts"] = attempts
                    return page, totals
                last_error = (
                    f"Output too short: produced {words} words, need ≥{WORD_TARGET}. "
                    "Expand EVERY faq answer, feature desc, step desc, challenge desc, "
                    "and testimonial quote to the upper end of the ranges in the system prompt."
                )
            except ValidationError as e:
                last_error = f"Pydantic validation error:\n{e}"

        if attempts >= MAX_RETRIES:
            break
        err_summary = "\n    ".join(last_error.splitlines()[:8])
        print(f"  retry {attempts}/{MAX_RETRIES} for {target['slug']}:\n    {err_summary}", flush=True)
        messages.append({"role": "assistant", "content": content})
        messages.append({
            "role": "user",
            "content": (
                f"Your previous JSON did not meet requirements:\n\n{last_error}\n\n"
                "Return ONLY the corrected JSON object with the same schema. "
                "No markdown fences, no commentary."
            ),
        })

    # All retries exhausted. If we have ANY schema-valid output, return the best one
    # rather than erroring — post-write validation will enforce the absolute 1300 floor.
    if last_valid_page is not None:
        totals["attempts"] = attempts
        print(f"  WARN {target['slug']}: returning best-of-retries with {last_valid_words} words (target {WORD_TARGET})", flush=True)
        return last_valid_page, totals
    raise RuntimeError(f"validation failed after {MAX_RETRIES} attempts: {last_error}")


# ── Word count helper ──────────────────────────────────────────────────────

def _walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_strings(v)


def total_word_count(merged: dict) -> int:
    PROSE_KEYS = {
        "metaDescription", "heroSubtitle", "ctaTitle", "ctaBody",
        "faqs", "features", "steps", "challenges", "testimonials", "comparison",
    }
    return sum(
        len(s.split())
        for k, v in merged.items() if k in PROSE_KEYS
        for s in _walk_strings(v)
    )


# ── Process one trade ──────────────────────────────────────────────────────

def process_trade(slug: str, dry_run: bool, skip_llm: bool, force: bool, exemplars: list[dict]) -> dict:
    start = time.time()
    path = LANDING_DIR / f"{slug}.json"
    if not path.exists():
        raise RuntimeError(f"missing landing JSON: {path}")
    original = json.loads(path.read_text())

    # Auto-skip if already enriched (has the new sections AND no duplicate sub-services)
    # unless --force is set. Lets us re-run --all incrementally on failed trades.
    already_has_sections = all(k in original for k in ("challenges", "testimonials", "comparison"))
    subs = original.get("featuredSubServices", [])
    subs_unique = len(subs) == len(set(subs)) and len(subs) >= TARGET_SUBSERVICES_MIN
    if not force and already_has_sections and subs_unique and not dry_run:
        words = total_word_count(original)
        return {
            "slug": slug, "dry_run": False, "skipped": True,
            "words": words, "subservices_count": len(subs),
            "duration_s": round(time.time() - start, 1),
            "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "attempts": 0,
        }

    # 1. Deterministic sub-service fix (always runs, even with --skip-llm)
    new_subservices = dedupe_and_backfill_subservices(slug, original.get("featuredSubServices", []))
    merged = {**original, "featuredSubServices": new_subservices}

    usage = {"input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "attempts": 0}

    # 2. LLM enrichment
    if not skip_llm:
        page, usage = llm_enrich(original, exemplars)
        enriched = page.model_dump()
        # Merge: rewriteable fields replaced, identity/images/otherTrades preserved.
        merged.update({k: enriched[k] for k in REWRITEABLE_KEYS if k in enriched})
        merged["challenges"] = enriched["challenges"]
        merged["testimonials"] = enriched["testimonials"]
        merged["comparison"] = enriched["comparison"]

    # 3. Post-write validation
    words = total_word_count(merged)
    unique_subs = len(set(merged["featuredSubServices"])) == len(merged["featuredSubServices"])
    has_new_sections = (
        skip_llm  # not relevant in this mode
        or all(k in merged for k in ("challenges", "testimonials", "comparison"))
    )

    if not skip_llm and words < 1300:
        raise RuntimeError(f"{slug}: word count {words} < 1300 (absolute floor)")
    if not unique_subs:
        raise RuntimeError(f"{slug}: featuredSubServices contains duplicates after dedupe")
    if not has_new_sections:
        raise RuntimeError(f"{slug}: missing one of challenges/testimonials/comparison after enrichment")

    if dry_run:
        return {
            "slug": slug,
            "dry_run": True,
            "words": words,
            "subservices_count": len(merged["featuredSubServices"]),
            "duration_s": round(time.time() - start, 1),
            **usage,
        }

    path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return {
        "slug": slug,
        "dry_run": False,
        "words": words,
        "subservices_count": len(merged["featuredSubServices"]),
        "duration_s": round(time.time() - start, 1),
        **usage,
    }


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--slug", help=f"Single trade slug (one of: {', '.join(NEW_TRADES)})")
    g.add_argument("--all", action="store_true", help="All 10 new trades")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true", help="Validate but do not write")
    parser.add_argument("--skip-llm", action="store_true", help="Only run deterministic sub-service fix")
    parser.add_argument("--force", action="store_true", help="Re-enrich even if file already has new sections")
    args = parser.parse_args()

    targets = NEW_TRADES if args.all else [args.slug]
    bad = [s for s in targets if s not in NEW_TRADES]
    if bad:
        parser.error(f"unknown trade slug(s): {bad}. Allowed: {NEW_TRADES}")

    exemplars = [_trim_exemplar(s) for s in EXEMPLAR_SLUGS] if not args.skip_llm else []
    if not args.skip_llm:
        print(f"loaded {len(exemplars)} few-shot exemplars: {EXEMPLAR_SLUGS}", flush=True)

    total_in = total_out = total_cached = total_attempts = errors = 0
    done = 0
    results = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(process_trade, s, args.dry_run, args.skip_llm, args.force, exemplars): s
            for s in targets
        }
        for fut in as_completed(futures):
            s = futures[fut]
            done += 1
            try:
                r = fut.result()
            except Exception as e:
                print(f"[{done}/{len(targets)}] {s} → ERROR: {e}", flush=True)
                errors += 1
                continue
            total_in += r["input_tokens"]
            total_out += r["output_tokens"]
            total_cached += r["cached_tokens"]
            total_attempts += r.get("attempts", 0)
            results.append(r)
            tag = "DRY" if r.get("dry_run") else ("SKIP" if r.get("skipped") else "OK")
            print(
                f"[{done}/{len(targets)}] {s} → {tag} | {r['duration_s']}s | "
                f"words={r['words']} | subs={r['subservices_count']} | "
                f"attempts={r.get('attempts', 0)} | "
                f"in={r['input_tokens']} out={r['output_tokens']}",
                flush=True,
            )

    est_cost = (total_in / 1_000_000 * 0.60) + (total_out / 1_000_000 * 2.50)
    print("\n── summary ──")
    print(f"trades:         {len(targets)}")
    print(f"errors:         {errors}")
    print(f"attempts_total: {total_attempts}")
    print(f"input_tokens:   {total_in}")
    print(f"output_tokens:  {total_out}")
    print(f"cached_tokens:  {total_cached}")
    print(f"est_cost_usd:   ${round(est_cost, 4)}")
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
