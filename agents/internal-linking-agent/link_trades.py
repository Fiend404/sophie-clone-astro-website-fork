"""
Internal linking for Sophiie trade pages using DeepSeek v3.2 (non-reasoning).

Flow (per trade):
  1. Build algo-ranked top-20 destination shortlist (services + industry + siblings).
  2. Send snippets + shortlist to DeepSeek.
  3. Validate response against Pydantic schema.
  4. Apply verified anchors in-place, write to trades-linked/.

On validation failure: retry 2x, then halt the whole run.

Usage:
    uv run python3 link_trades.py \
        --trades-dir /Users/jasper/Desktop/sophie/website/src/data/trades \
        --context /Users/jasper/Desktop/sophie/website/agents/internal-linking-agent/dist-pages-context.md \
        --out /Users/jasper/Desktop/sophie/website/agents/internal-linking-agent/trades-linked \
        [--limit 5]        # test mode: process first N files
        [--resume]         # skip files that already exist in --out
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DEFAULT_MODEL = "deepseek/deepseek-v3.2"
MIN_LINKS = 3
MAX_LINKS = 8
MAX_RETRIES = 2
SHORTLIST_SIZE = 20

TRADES = [
    "auto-detailing", "appliance-repair", "pest-control", "tree-removal",
    "pool-service", "lawn-care", "lawn", "landscaping", "landscaper",
    "plumber", "plumbing", "electrician", "electrical", "hvac", "roofer",
    "roofing", "locksmith", "cleaner", "cleaning", "handyman", "painter",
    "painting", "fencing", "fence", "flooring", "carpenter", "tiler",
    "pest", "concreter", "concrete", "solar", "mechanic", "arborist",
    "detailer", "detailing",
]

DOMAIN_TERMS = {
    "plumb", "plumber", "plumbers", "plumbing", "electric", "electrical",
    "electrician", "electricians", "hvac", "roof", "roofer", "roofers",
    "roofing", "locksmith", "landscaper", "landscaping", "cleaner",
    "cleaning", "handyman", "painter", "painting", "fencing", "fence",
    "flooring", "detailing", "detailer", "carpenter", "tiler", "pest",
    "concreter", "solar", "appliance", "mechanic", "lawn", "gardening",
    "arborist", "phone", "answering", "receptionist", "chatbot", "messaging",
    "invoicing", "invoice", "quoting", "quote", "quotes", "scheduling",
    "dispatch", "booking", "bookings", "crm", "accounting", "payroll",
    "payments", "follow-up", "followup", "marketing", "appointment",
    "appointments", "after-hours", "emergency", "chat", "bot", "text",
}

STOPWORDS_EDGE = {
    "for", "the", "a", "an", "and", "or", "to", "of", "in", "on", "at",
    "by", "with", "from", "into", "as", "it", "is", "this", "that",
    "these", "those", "our", "your", "we", "my", "best", "apps", "app",
    "software", "tools", "tool", "system", "systems", "business",
    "businesses", "company", "companies", "services", "service", "smart",
    "24", "7",
}


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class LinkSuggestion(BaseModel):
    snippet: str = Field(description="Snippet id (f0, f1, q0, q1, ...)")
    anchor: str = Field(min_length=3, max_length=80)
    url: str = Field(pattern=r"^/[a-z0-9\-/]+/$")

    @field_validator("snippet")
    @classmethod
    def _check_snippet(cls, v: str) -> str:
        if not re.match(r"^[fq]\d+$", v):
            raise ValueError(f"snippet must match f|q + digits, got {v!r}")
        return v


class LinkResponse(BaseModel):
    links: list[LinkSuggestion] = Field(min_length=MIN_LINKS, max_length=MAX_LINKS)


# ---------------------------------------------------------------------------
# Context loading & phrase index
# ---------------------------------------------------------------------------

def trade_of(s: str) -> str | None:
    s = s.lower()
    for t in sorted(TRADES, key=len, reverse=True):
        if t in s:
            return t
    return None


def _split_md_pipes(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line)
    return [p.strip().replace("\\|", "|") for p in parts]


def _clean_title(t: str) -> str:
    t = t.strip().rstrip("\\").strip()
    return re.split(r"\s*\|\s*", t)[0].strip()


def load_pages(context_md: Path) -> dict[str, dict[str, str]]:
    pages: dict[str, dict[str, str]] = {}
    for line in context_md.read_text().splitlines():
        if not line.startswith("| /"):
            continue
        cells = [c for c in _split_md_pipes(line) if c]
        if len(cells) < 3:
            continue
        url, title, h1 = cells[0], cells[1], cells[2]
        if not url.endswith("/"):
            url += "/"
        pages[url] = {"title": _clean_title(title), "h1": _clean_title(h1)}
    return pages


def _extract_phrases(text: str, max_n: int = 5, min_n: int = 2) -> set[str]:
    toks = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    out: set[str] = set()
    for n in range(min_n, max_n + 1):
        for i in range(len(toks) - n + 1):
            g = toks[i : i + n]
            if g[0] in STOPWORDS_EDGE or g[-1] in STOPWORDS_EDGE:
                continue
            if not any(t in DOMAIN_TERMS for t in g):
                continue
            out.add(" ".join(g))
    return out


def build_phrase_index(
    pages: dict[str, dict[str, str]],
) -> dict[str, list[tuple[str, int]]]:
    idx: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for url, meta in pages.items():
        if not (
            url.startswith("/services/")
            or url.startswith("/industry/")
            or url.startswith("/industries-why-sophiies/")
        ):
            continue
        for p in _extract_phrases(f"{meta['h1']} {meta['title']}"):
            idx[p].append((url, len(p.split())))
    return idx


def top_shortlist(
    source_slug: str,
    source_trade: str | None,
    source_text: str,
    pages: dict[str, dict[str, str]],
    phrase_idx: dict[str, list[tuple[str, int]]],
    n: int = SHORTLIST_SIZE,
) -> list[dict[str, str]]:
    """Rank destination pages by phrase overlap + URL-class bonus."""
    scores: dict[str, float] = defaultdict(float)
    source_lower = source_text.lower()
    for phrase, dests in phrase_idx.items():
        if phrase not in source_lower:
            continue
        for url, spec in dests:
            if url == source_slug:
                continue
            dt = trade_of(url)
            if source_trade and dt and dt != source_trade:
                continue
            bonus = 0.0
            if url.startswith("/services/"):
                bonus += 30
            elif url.startswith("/industry/"):
                bonus += 10
            elif url.startswith("/industries-why-sophiies/"):
                bonus += 6 if dt == source_trade else -2
            scores[url] += bonus + spec * 2

    # Always include all 7 services (high-value destinations)
    for url in pages:
        if url.startswith("/services/") and url != source_slug:
            scores[url] = max(scores[url], 25)

    # Include sibling trade pages (same trade keyword)
    if source_trade:
        for url in pages:
            if (
                url.startswith("/industries-why-sophiies/")
                and url != source_slug
                and trade_of(url) == source_trade
            ):
                scores[url] = max(scores[url], 5)

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:n]
    return [
        {"url": url, "title": pages[url]["h1"] or pages[url]["title"]}
        for url, _ in ranked
        if url in pages
    ]


# ---------------------------------------------------------------------------
# DeepSeek call
# ---------------------------------------------------------------------------

PROMPT_TEMPLATE = """You pick internal links for a Sophiie AI trade page.

OUTPUT SCHEMA (strict):
{{
  "links": [
    {{
      "snippet": "<id matching ^[fq]\\\\d+$, from TEXT SNIPPETS>",
      "anchor":  "<3-8 word phrase that appears verbatim in that snippet>",
      "url":     "<exact URL copied from DESTINATIONS list>"
    }}
  ]
}}

Constraints: {min_links} <= len(links) <= {max_links}. Each snippet id used at most once.

GOOD EXAMPLES (follow this style — longer, contextual, semantically accurate):
{{
  "links": [
    {{"snippet":"f0","anchor":"send tap-to-pay invoice links by SMS","url":"/services/ai-text-messaging/"}},
    {{"snippet":"f1","anchor":"sends them by SMS or email","url":"/services/ai-email-responder/"}},
    {{"snippet":"f2","anchor":"emergency call-outs","url":"/industries-why-sophiies/ai-for-electricians/"}},
    {{"snippet":"f3","anchor":"Take deposits at booking","url":"/services/jobs-manager/"}},
    {{"snippet":"q0","anchor":"initial enquiry","url":"/services/ai-phone-answering/"}},
    {{"snippet":"q1","anchor":"professional quotes","url":"/industries-why-sophiies/estimating-software-for-landscapers/"}}
  ]
}}

BAD EXAMPLES (avoid — too generic, wrong semantics, or verbatim-fail):
  "invoices" -> /services/customer-crm/              (1 word, vague)
  "schedule" -> /services/smart-scheduling/          (1 word, too generic)
  "Xero, MYOB or QuickBooks" -> /services/ai-email-responder/   (accounting tools are not email)
  "customer types" -> /services/customer-crm/        (semantic stretch)
  "payment" -> /services/customer-crm/               (1 word, vague)

RULES:
  1. anchor MUST be a literal substring of the snippet text (case-insensitive match; punctuation preserved).
  2. anchor should be 3-8 words when possible — prefer a natural phrase over a single keyword.
  3. do NOT link the page's own topic (self-reference). If SOURCE H1 is "Accounting Software for Electricians", do NOT link the words "accounting software" or "electricians".
  4. one link per snippet id maximum; do NOT repeat the same anchor across snippets.
  5. url must be copied exactly from the DESTINATIONS list — no made-up URLs, no alternatives.
  6. semantic fit matters: link accounting/billing phrases to jobs-manager or invoicing pages, messaging phrases to ai-text-messaging, phone phrases to ai-phone-answering, etc.
  7. prefer /services/ destinations when the phrase is a core Sophiie capability; fall back to sibling /industries-why-sophiies/ pages for trade-specific niches.

SOURCE PAGE: {slug}
SOURCE H1: {h1}

DESTINATIONS (url -> title):
{dest_block}

TEXT SNIPPETS (id -> text):
{snip_block}

Return the JSON object only. No prose, no reasoning, no markdown fences."""


def build_prompt(
    slug: str,
    h1: str,
    shortlist: list[dict[str, str]],
    snippets: dict[str, str],
) -> str:
    dest_block = "\n".join(f"- {s['url']} -> {s['title']}" for s in shortlist)
    snip_block = "\n".join(f"{sid}: {text}" for sid, text in snippets.items())
    return PROMPT_TEMPLATE.format(
        slug=slug,
        h1=h1,
        dest_block=dest_block,
        snip_block=snip_block,
        min_links=MIN_LINKS,
        max_links=MAX_LINKS,
    )


def call_deepseek(
    client: OpenAI,
    prompt: str,
    model: str,
    prior_error: str | None = None,
    attempt: int = 0,
) -> str:
    messages: list[dict] = [{"role": "user", "content": prompt}]
    if prior_error:
        messages.append(
            {
                "role": "user",
                "content": (
                    f"Your previous response was rejected: {prior_error}\n"
                    "Return a corrected JSON object that fixes this error. "
                    "Each snippet id (f0/f1/q0/...) must appear at most once."
                ),
            }
        )
    kwargs = dict(
        model=model,
        messages=messages,
        temperature=0.2 + 0.3 * attempt,  # bump temp on retry to avoid same output
    )
    if not model.startswith("anthropic/"):
        kwargs["response_format"] = {"type": "json_object"}
    resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


# ---------------------------------------------------------------------------
# Validation & application
# ---------------------------------------------------------------------------

class LinkApplyError(Exception):
    pass


def validate_response(
    raw: str,
    snippets: dict[str, str],
    allowed_urls: set[str],
) -> LinkResponse:
    # Extract the first balanced JSON object containing a "links" key,
    # regardless of surrounding prose or markdown fences.
    cleaned = raw.strip()
    # Strip fences
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    # Find a {...} block with "links" inside
    data = None
    for m in re.finditer(r"\{", cleaned):
        depth = 0
        for i in range(m.start(), len(cleaned)):
            if cleaned[i] == "{":
                depth += 1
            elif cleaned[i] == "}":
                depth -= 1
                if depth == 0:
                    chunk = cleaned[m.start() : i + 1]
                    if '"links"' in chunk:
                        try:
                            data = json.loads(chunk)
                        except json.JSONDecodeError:
                            pass
                    break
        if data is not None:
            break
    if data is None:
        raise LinkApplyError(f"no valid JSON object with 'links' key found")

    try:
        parsed = LinkResponse.model_validate(data)
    except ValidationError as e:
        raise LinkApplyError(f"schema validation failed: {e}") from e

    seen_snips: set[str] = set()
    for link in parsed.links:
        if link.snippet not in snippets:
            raise LinkApplyError(f"unknown snippet id {link.snippet!r}")
        if link.snippet in seen_snips:
            raise LinkApplyError(f"duplicate snippet {link.snippet!r}")
        seen_snips.add(link.snippet)
        if link.url not in allowed_urls:
            raise LinkApplyError(
                f"url {link.url!r} not in shortlist (snippet {link.snippet})"
            )
        text = snippets[link.snippet]
        if link.anchor.lower() not in text.lower():
            raise LinkApplyError(
                f"anchor {link.anchor!r} not in snippet {link.snippet!r}"
            )

    return parsed


def apply_links(snippets: dict[str, str], response: LinkResponse) -> dict[str, str]:
    """Return a new {snippet_id: text} with <a> tags wrapped around first match."""
    out = dict(snippets)
    for link in response.links:
        text = out[link.snippet]
        pat = re.compile(
            r"(?<![\w/>])(" + re.escape(link.anchor) + r")(?![\w<])",
            re.IGNORECASE,
        )
        for m in pat.finditer(text):
            before = text[: m.start()]
            if before.rfind("<a ") > before.rfind("</a>"):
                continue  # inside existing <a>
            text = (
                text[: m.start()]
                + f'<a href="{link.url}">{m.group(1)}</a>'
                + text[m.end() :]
            )
            break
        out[link.snippet] = text
    return out


# ---------------------------------------------------------------------------
# otherTrades
# ---------------------------------------------------------------------------

def pick_other_trades(
    trade_slug: str,
    pages: dict[str, dict[str, str]],
    n: int = 6,
) -> list[dict[str, str]]:
    source_slug = f"/industries-why-sophiies/{trade_slug}/"
    cur_tokens = set(re.findall(r"[a-z]+", trade_slug))
    iw = [
        (u, m)
        for u, m in pages.items()
        if u.startswith("/industries-why-sophiies/") and u != source_slug
    ]
    iw.sort(
        key=lambda x: len(
            cur_tokens & set(re.findall(r"[a-z]+", x[0].split("/")[2]))
        ),
        reverse=True,
    )
    return [
        {"url": u, "title": m["h1"] or m["title"]} for u, m in iw[:n]
    ]


# ---------------------------------------------------------------------------
# Per-page processing
# ---------------------------------------------------------------------------

def process_trade(
    trade_path: Path,
    client: OpenAI,
    pages: dict[str, dict[str, str]],
    phrase_idx: dict[str, list[tuple[str, int]]],
    out_dir: Path,
    model: str = DEFAULT_MODEL,
) -> tuple[int, int]:
    """Returns (links_applied, tokens_used_estimate)."""
    trade = json.loads(trade_path.read_text())
    slug = trade["slug"]
    source_slug = f"/industries-why-sophiies/{slug}/"
    source_trade = trade_of(slug)
    h1 = trade.get("heroTitle") or trade.get("pageTitle") or slug

    # Build snippets
    snippets: dict[str, str] = {}
    for i, feat in enumerate(trade.get("features", [])):
        snippets[f"f{i}"] = feat["desc"]
    for i, faq in enumerate(trade.get("faqs", [])):
        snippets[f"q{i}"] = faq["a"]

    # Combined text for shortlist scoring
    source_text = " ".join(snippets.values())

    shortlist = top_shortlist(
        source_slug, source_trade, source_text, pages, phrase_idx
    )
    allowed_urls = {s["url"] for s in shortlist}

    prompt = build_prompt(slug, h1, shortlist, snippets)

    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            raw = call_deepseek(
                client,
                prompt,
                model,
                prior_error=str(last_err) if last_err else None,
                attempt=attempt,
            )
            response = validate_response(raw, snippets, allowed_urls)
            break
        except LinkApplyError as e:
            last_err = e
            print(
                f"  [attempt {attempt + 1}/{MAX_RETRIES + 1}] {slug}: {e}",
                file=sys.stderr,
            )
            print(f"    raw[:400]={raw[:400]!r}", file=sys.stderr)
            if attempt < MAX_RETRIES:
                time.sleep(1.5)
    else:
        raise RuntimeError(
            f"HALT: {slug} failed after {MAX_RETRIES + 1} attempts: {last_err}"
        )

    updated = apply_links(snippets, response)

    # Write back into trade
    for i in range(len(trade.get("features", []))):
        trade["features"][i]["desc"] = updated[f"f{i}"]
    for i in range(len(trade.get("faqs", []))):
        trade["faqs"][i]["a"] = updated[f"q{i}"]

    trade["otherTrades"] = pick_other_trades(slug, pages)

    out_path = out_dir / trade_path.name
    out_path.write_text(json.dumps(trade, indent=2))

    # Rough token estimate for cost reporting
    tokens = len(prompt) // 4 + len(raw) // 4
    return len(response.links), tokens


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trades-dir", required=True, type=Path)
    parser.add_argument("--context", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help=f"OpenRouter model id (default: {DEFAULT_MODEL})")
    args = parser.parse_args()

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        # Fall back to ~/.env
        env_path = Path.home() / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith("OPENROUTER_API_KEY="):
                    api_key = line.split("=", 1)[1].strip()
                    break
    if not api_key:
        sys.exit("OPENROUTER_API_KEY not set")

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )

    print(f"Loading context from {args.context}")
    pages = load_pages(args.context)
    phrase_idx = build_phrase_index(pages)
    print(f"  {len(pages)} pages, {len(phrase_idx)} indexed phrases")

    args.out.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in args.trades_dir.glob("*.json") if p.name != "trades.json"
    )
    if args.limit:
        files = files[: args.limit]

    total_links = 0
    total_tokens = 0
    skipped = 0
    for i, f in enumerate(files, 1):
        if args.resume and (args.out / f.name).exists():
            skipped += 1
            continue
        print(f"[{i}/{len(files)}] {f.name}")
        links, tokens = process_trade(
            f, client, pages, phrase_idx, args.out, model=args.model
        )
        total_links += links
        total_tokens += tokens
        print(f"  -> {links} links, ~{tokens} tokens")

    # Cost per million tokens (avg in+out) per model
    rates = {
        "deepseek/deepseek-v3.2": 0.32,
        "anthropic/claude-sonnet-4.6": 9.0,
        "anthropic/claude-opus-4.7": 15.0,
    }
    rate = rates.get(args.model, 1.0)
    est_cost = total_tokens * rate / 1_000_000
    print(
        f"\nModel: {args.model}\n"
        f"Done. {len(files) - skipped} processed, {skipped} skipped. "
        f"{total_links} total links. ~{total_tokens} tokens. "
        f"Est cost ${est_cost:.3f}"
    )


if __name__ == "__main__":
    main()
