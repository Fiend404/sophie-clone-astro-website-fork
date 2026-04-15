"""Generate trade-page JSON directly via Moonshot's OpenAI-compatible API.

- Skips the Claude Code CLI entirely
- System prompt = project CLAUDE.md verbatim
- User prompt = slash command file verbatim with $ARGUMENTS expanded and
  the leading `!bash` directive replaced with actual stdout
- Output validated with pydantic; validation errors trigger a retry with the
  error message fed back to the model
- If the target JSON already exists and passes validation, the row is skipped

Usage:
  uv run --with openai --with pydantic python3 run_moonshot_write_page.py --row N
  uv run --with openai --with pydantic python3 run_moonshot_write_page.py --rows 3-191
  uv run --with openai --with pydantic python3 run_moonshot_write_page.py --all
"""
import argparse
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator

PROJECT_ROOT = Path(__file__).parent
TRADES_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/trades")
CLAUDE_MD = PROJECT_ROOT / "CLAUDE.md"
SLASH_CMD = PROJECT_ROOT / ".claude" / "commands" / "write-page-content.md"

START_ROW = 1
END_ROW = 248
MAX_RETRIES = 2
MAX_WORKERS = 20

CLIENT = OpenAI(
    base_url="https://api.moonshot.ai/v1",
    api_key="sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD",
)


# ── Pydantic schema ──────────────────────────────────────────────────────────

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


class OtherTrade(BaseModel):
    href: str
    img: str
    alt: str
    title: str
    description: str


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
    otherTrades: List[OtherTrade] = Field(default_factory=list)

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
            raise ValueError("otherTrades must be [] per internal linking directive")
        return v


# ── slash-command expansion ─────────────────────────────────────────────────

def load_slash_command_body() -> str:
    raw = SLASH_CMD.read_text()
    if raw.startswith("---"):
        _, _, body = raw.split("---", 2)
        return body.lstrip("\n")
    return raw


def expand_slash_command(row: int) -> tuple[str, dict]:
    body = load_slash_command_body().replace("$ARGUMENTS", str(row))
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


# ── skip-if-valid helper ───────────────────────────────────────────────────

def existing_valid_file(slug: str) -> Path | None:
    """Return path if a valid TradePage JSON already exists for this slug."""
    path = TRADES_DIR / f"{slug}.json"
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text())
        TradePage.model_validate(raw)
    except (json.JSONDecodeError, ValidationError):
        return None
    return path


# ── generation loop with pydantic-retry ────────────────────────────────────

def build_initial_messages(row: int) -> tuple[list[dict], dict]:
    system = CLAUDE_MD.read_text()
    user_body, cluster = expand_slash_command(row)
    user = (
        user_body
        + "\n\nReturn ONLY the JSON object for the trade page. "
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


def generate_page(row: int) -> dict:
    start = time.time()

    # First resolve the slug (cheap — local subprocess only) to check for existing file
    _, cluster = expand_slash_command(row)
    slug = cluster["slug"]

    existing = existing_valid_file(slug)
    if existing:
        return {
            "row": row, "slug": slug, "path": str(existing),
            "duration_s": round(time.time() - start, 1),
            "attempts": 0, "skipped": True,
            "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
        }

    messages, _ = build_initial_messages(row)
    out_path = TRADES_DIR / f"{slug}.json"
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
                page = TradePage.model_validate(raw)
                out_path.write_text(
                    json.dumps(page.model_dump(), indent=2, ensure_ascii=False) + "\n"
                )
                return {
                    "row": row, "slug": slug, "path": str(out_path),
                    "duration_s": round(time.time() - start, 1),
                    "attempts": attempts, "skipped": False, **totals,
                }
            except ValidationError as e:
                last_error = f"Pydantic validation error:\n{e}"

        if attempts > MAX_RETRIES:
            break
        print(f"  retry {attempts}/{MAX_RETRIES}: {last_error.splitlines()[0]}", flush=True)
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

def parse_rows(args: argparse.Namespace) -> list[int]:
    if args.all:
        return list(range(START_ROW, END_ROW + 1))
    if args.row is not None:
        return [args.row]
    if args.rows:
        a, b = args.rows.split("-", 1)
        return list(range(int(a), int(b) + 1))
    raise SystemExit("Must pass --row, --rows N-M, or --all")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--row", type=int, help="Single cluster row (1-indexed)")
    g.add_argument("--rows", type=str, help="Row range, e.g. '3-191'")
    g.add_argument("--all", action="store_true", help=f"All rows {START_ROW}..{END_ROW}")
    args = parser.parse_args()
    if not (args.row or args.rows or args.all):
        parser.print_help()
        return

    rows = parse_rows(args)
    total_in = total_out = total_cached = total_attempts = errors = skipped = 0
    done = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(generate_page, row): row for row in rows}
        for fut in as_completed(futures):
            row = futures[fut]
            done += 1
            try:
                r = fut.result()
            except Exception as e:
                print(f"[{done}/{len(rows)}] row {row} → ERROR: {e}", flush=True)
                errors += 1
                continue
            total_in += r["input_tokens"]
            total_out += r["output_tokens"]
            total_cached += r["cached_tokens"]
            total_attempts += r["attempts"]
            if r["skipped"]:
                skipped += 1
                print(f"[{done}/{len(rows)}] row {row} → SKIP | valid file exists | {r['slug']}", flush=True)
            else:
                print(
                    f"[{done}/{len(rows)}] row {row} → OK | {r['duration_s']}s | attempts={r['attempts']} | "
                    f"in={r['input_tokens']} out={r['output_tokens']} cached={r['cached_tokens']} | "
                    f"{r['slug']}",
                    flush=True,
                )

    est_cost = (total_in / 1_000_000 * 0.60) + (total_out / 1_000_000 * 2.50)
    print("\n── summary ──")
    print(f"rows:           {len(rows)}")
    print(f"skipped:        {skipped}")
    print(f"errors:         {errors}")
    print(f"attempts_total: {total_attempts}")
    print(f"input_tokens:   {total_in}")
    print(f"output_tokens:  {total_out}")
    print(f"cached_tokens:  {total_cached}")
    print(f"est_cost_usd:   ${round(est_cost, 4)} (list price $0.60/$2.50 per 1M)")


if __name__ == "__main__":
    main()
