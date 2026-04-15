"""Generate industry landing page JSON directly via Moonshot's OpenAI API.

Mirrors run_moonshot_write_page.py but targets industry landing pages
(/industry/{slug}) instead of sub-service pages.

Usage:
  uv run --with openai --with pydantic python3 run_moonshot_write_industry_page.py --industry plumbing
  uv run --with openai --with pydantic python3 run_moonshot_write_industry_page.py --all
"""
import argparse
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

PROJECT_ROOT = Path(__file__).parent
LANDING_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/industry-landing")
CLAUDE_MD = PROJECT_ROOT / "CLAUDE_industry.md"
SLASH_CMD = PROJECT_ROOT / ".claude" / "commands" / "write-industry-page.md"

MAX_RETRIES = 2
MAX_WORKERS = 10

CLIENT = OpenAI(
    base_url="https://api.moonshot.ai/v1",
    api_key="sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD",
)


# ── Pydantic schema ──────────────────────────────────────────────────────────

class PainPoint(BaseModel):
    title: str
    desc: str
    icon: str


class Benefit(BaseModel):
    title: str
    desc: str
    icon: str


class Stat(BaseModel):
    value: str
    label: str


class Faq(BaseModel):
    q: str
    a: str


class IndustryLanding(BaseModel):
    slug: str
    industryLabel: str
    pageTitle: str
    metaDescription: str
    heroTitle: str
    heroSubtitle: str
    heroImg: str
    introHeading: str
    introBody: str
    painPoints: List[PainPoint] = Field(..., min_length=4, max_length=4)
    benefits: List[Benefit] = Field(..., min_length=4, max_length=4)
    stats: List[Stat] = Field(..., min_length=3, max_length=3)
    faqs: List[Faq] = Field(..., min_length=5, max_length=6)
    ctaTitle: str
    ctaBody: str
    featuredSubServices: List[str] = Field(..., min_length=6, max_length=9)

    @field_validator("slug")
    @classmethod
    def slug_no_slash(cls, v: str) -> str:
        if "/" in v:
            raise ValueError("slug must not contain '/'")
        return v

    @field_validator("metaDescription")
    @classmethod
    def meta_len(cls, v: str) -> str:
        if not (120 <= len(v) <= 180):
            raise ValueError(f"metaDescription length {len(v)} outside 120-180 char range")
        return v


# ── slash-command expansion ─────────────────────────────────────────────────

def load_slash_command_body() -> str:
    raw = SLASH_CMD.read_text()
    if raw.startswith("---"):
        _, _, body = raw.split("---", 2)
        return body.lstrip("\n")
    return raw


def expand_slash_command(industry: str) -> tuple[str, dict]:
    body = load_slash_command_body().replace("$ARGUMENTS", industry)
    cluster: dict | None = None

    def _exec(match: re.Match) -> str:
        nonlocal cluster
        out = subprocess.run(
            match.group(1), shell=True, cwd=PROJECT_ROOT,
            capture_output=True, text=True, check=True,
        ).stdout
        if cluster is None:
            cluster = json.loads(out)
        return out

    body = re.sub(r"!`([^`]+)`", _exec, body)
    if cluster is None:
        raise RuntimeError("Slash command did not produce cluster JSON via !`...`")
    return body, cluster


# ── skip-if-valid helper ────────────────────────────────────────────────────

def existing_valid_file(slug: str, allowed: set[str]) -> Path | None:
    path = LANDING_DIR / f"{slug}.json"
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text())
        page = IndustryLanding.model_validate(raw)
        # ensure featuredSubServices are all in the allowed pool
        for s in page.featuredSubServices:
            if s not in allowed:
                return None
    except (json.JSONDecodeError, ValidationError):
        return None
    return path


# ── generation loop with pydantic-retry ────────────────────────────────────

def build_initial_messages(industry: str) -> tuple[list[dict], dict]:
    system = CLAUDE_MD.read_text()
    user_body, cluster = expand_slash_command(industry)
    user = (
        user_body
        + "\n\nReturn ONLY the JSON object for the industry landing page. "
        "No markdown fences, no commentary."
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    return messages, cluster


def call_kimi(messages: list[dict]) -> tuple[str, dict]:
    resp = CLIENT.chat.completions.create(
        model="kimi-k2.5",
        messages=messages,
        temperature=1,
        response_format={"type": "json_object"},
    )
    content = resp.choices[0].message.content
    usage = {
        "input_tokens": resp.usage.prompt_tokens,
        "output_tokens": resp.usage.completion_tokens,
        "cached_tokens": getattr(resp.usage, "prompt_cache_hit_tokens", 0) or 0,
    }
    return content, usage


def generate_page(industry: str) -> dict:
    start = time.time()
    _, cluster = expand_slash_command(industry)
    slug = cluster["slug"]
    allowed = set(cluster["allowed_sub_service_slugs"])

    existing = existing_valid_file(slug, allowed)
    if existing:
        return {
            "industry": industry, "slug": slug, "path": str(existing),
            "duration_s": round(time.time() - start, 1),
            "attempts": 0, "skipped": True,
            "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
        }

    messages, _ = build_initial_messages(industry)
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    out_path = LANDING_DIR / f"{slug}.json"
    totals = {"input_tokens": 0, "output_tokens": 0, "cached_tokens": 0}
    attempts = 0
    last_error = ""

    while attempts <= MAX_RETRIES:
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
                page = IndustryLanding.model_validate(raw)
                # post-validate featuredSubServices against the allowed pool
                bad = [s for s in page.featuredSubServices if s not in allowed]
                if bad:
                    raise ValidationError.from_exception_data(
                        title="featuredSubServices not in allowed pool",
                        line_errors=[{
                            "type": "value_error",
                            "loc": ("featuredSubServices",),
                            "msg": f"slugs not in allowed_sub_service_slugs: {bad}",
                            "input": bad,
                        }],
                    )
                out_path.write_text(
                    json.dumps(page.model_dump(), indent=2, ensure_ascii=False) + "\n"
                )
                return {
                    "industry": industry, "slug": slug, "path": str(out_path),
                    "duration_s": round(time.time() - start, 1),
                    "attempts": attempts, "skipped": False, **totals,
                }
            except ValidationError as e:
                last_error = f"Pydantic validation error:\n{e}"

        if attempts > MAX_RETRIES:
            break
        print(f"  retry {attempts}/{MAX_RETRIES} for {industry}: {last_error.splitlines()[0]}", flush=True)
        messages.append({"role": "assistant", "content": content})
        messages.append({
            "role": "user",
            "content": (
                f"Your previous JSON failed validation:\n\n{last_error}\n\n"
                "Fix the issues and return ONLY the corrected JSON object. "
                "No markdown fences, no commentary."
            ),
        })

    raise RuntimeError(f"validation failed after {MAX_RETRIES + 1} attempts: {last_error}")


# ── CLI ──────────────────────────────────────────────────────────────────

ALL_INDUSTRIES = [
    "plumbing", "electrical", "hvac", "pest-control", "landscaping",
    "lawn-care", "cleaning", "roofing", "handyman", "painting",
    "carpentry", "concrete-paving", "flooring", "fencing", "locksmith",
    "junk-removal", "pool-service", "pressure-washing",
    "mold-water-damage", "window-cleaning", "appliance-repair",
    "solar", "auto-detailing", "arborist",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--industry", type=str, help="Single industry slug")
    g.add_argument("--all", action="store_true", help="All 24 industries")
    args = parser.parse_args()
    if not (args.industry or args.all):
        parser.print_help()
        return

    industries = ALL_INDUSTRIES if args.all else [args.industry]
    total_in = total_out = total_cached = total_attempts = errors = skipped = 0
    done = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(generate_page, ind): ind for ind in industries}
        for fut in as_completed(futures):
            ind = futures[fut]
            done += 1
            try:
                r = fut.result()
            except Exception as e:
                print(f"[{done}/{len(industries)}] {ind} → ERROR: {e}", flush=True)
                errors += 1
                continue
            total_in += r["input_tokens"]
            total_out += r["output_tokens"]
            total_cached += r["cached_tokens"]
            total_attempts += r["attempts"]
            if r["skipped"]:
                skipped += 1
                print(f"[{done}/{len(industries)}] {ind} → SKIP | valid file exists", flush=True)
            else:
                print(
                    f"[{done}/{len(industries)}] {ind} → OK | {r['duration_s']}s | "
                    f"attempts={r['attempts']} | in={r['input_tokens']} out={r['output_tokens']} "
                    f"cached={r['cached_tokens']}",
                    flush=True,
                )

    est_cost = (total_in / 1_000_000 * 0.60) + (total_out / 1_000_000 * 2.50)
    print("\n── summary ──")
    print(f"industries:     {len(industries)}")
    print(f"skipped:        {skipped}")
    print(f"errors:         {errors}")
    print(f"attempts_total: {total_attempts}")
    print(f"input_tokens:   {total_in}")
    print(f"output_tokens:  {total_out}")
    print(f"cached_tokens:  {total_cached}")
    print(f"est_cost_usd:   ${round(est_cost, 4)}")


if __name__ == "__main__":
    main()
