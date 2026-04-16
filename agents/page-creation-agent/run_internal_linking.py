"""Add relevant internal links to trade-page JSON files via Kimi K2.5.

Candidate pool is built from the on-disk trade JSONs in --in-dir. Every page
is both a source (edited in place) and a potential link target. Each page
gets:
  - otherTrades cards (same-industry peers OR closely related cross-industry)
  - inline_links inside features[].desc and faqs[].a

Industry is inferred from the slug using 29 known industries + 3 stem
aliases (carpentry -> carpenters, concrete -> concreting, fence -> fencing).

Usage:
  uv run --with openai --with pydantic python3 run_internal_linking.py \
    --in-dir /Users/jasper/Desktop/sophie/website/src/data/trades \
    --out-dir /tmp/trades_linked
"""
import argparse
import json
import random
import re
import time
from pathlib import Path
from typing import List

from openai import APIError, APITimeoutError, OpenAI, RateLimitError
from pydantic import BaseModel, Field, ValidationError, field_validator

ROUTE_PREFIX = "/industries-why-sophiies/"
INDUSTRY_DIR = Path("/Users/jasper/Desktop/sophie/agents/expand_csv_agent/core_industries")
MAX_INLINE_LINKS = 5
MAX_OTHER_TRADES = 4
MAX_RETRIES = 2
MIN_ANCHOR_WORDS = 3
MAX_ANCHOR_WORDS = 8
MAX_RELATED_CANDIDATES = 30
MAX_SAME_CANDIDATES = 40

STEM_ALIASES = {"carpentry": "carpenters", "concrete": "concreting", "fence": "fencing"}
STOPWORDS = {"for", "and", "the", "of", "with", "a", "an", "in", "on", "to", "from", "by"}
GENERIC_TOKENS = {"software", "business", "company", "companies", "services", "service",
                  "app", "apps", "tool", "tools", "system", "systems", "solution",
                  "solutions", "online", "cloud"}

CLIENT = OpenAI(
    base_url="https://api.moonshot.ai/v1",
    api_key="sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD",
    timeout=120.0,
    max_retries=0,
)


class OtherTrade(BaseModel):
    href: str
    img: str = ""
    alt: str
    title: str
    description: str

    @field_validator("href")
    @classmethod
    def href_format(cls, v: str) -> str:
        if not v.startswith(ROUTE_PREFIX):
            raise ValueError(f"href must start with {ROUTE_PREFIX}")
        return v


class LinkInsertion(BaseModel):
    target_slug: str
    anchor_text: str
    location: str

    @field_validator("location")
    @classmethod
    def loc_format(cls, v: str) -> str:
        if not re.match(r"^(features|faqs)\[\d+\]\.(desc|a)$", v):
            raise ValueError("location must be 'features[N].desc' or 'faqs[N].a'")
        return v


class LinkingResponse(BaseModel):
    otherTrades: List[OtherTrade] = Field(default_factory=list, max_length=MAX_OTHER_TRADES)
    inline_links: List[LinkInsertion] = Field(default_factory=list, max_length=MAX_INLINE_LINKS)


_KNOWN_INDUSTRIES: list[str] = []


def _load_known_industries() -> list[str]:
    industries: set[str] = set()
    for p in sorted(INDUSTRY_DIR.glob("*-existing-topics.json")):
        d = json.loads(p.read_text())
        if d.get("industry"):
            industries.add(d["industry"])
    return sorted(industries, key=len, reverse=True)


def _match_industry(slug: str) -> str | None:
    for ind in _KNOWN_INDUSTRIES:
        if ind in slug:
            return ind
        if ind.endswith("s") and ind[:-1] in slug:
            return ind
    for stem, ind in STEM_ALIASES.items():
        if stem in slug:
            return ind
    return None


def _content_tokens(slug: str, industry: str | None) -> set[str]:
    tokens = set(slug.split("-"))
    if industry:
        tokens -= set(industry.split("-"))
        if industry.endswith("s"):
            tokens.discard(industry[:-1])
        for stem, ind in STEM_ALIASES.items():
            if ind == industry:
                tokens.discard(stem)
    return {t for t in tokens if t and t not in STOPWORDS and t not in GENERIC_TOKENS}


def build_registry(in_dir: Path) -> dict[str, dict]:
    global _KNOWN_INDUSTRIES
    _KNOWN_INDUSTRIES = _load_known_industries()
    registry: dict[str, dict] = {}
    for p in sorted(in_dir.glob("*.json")):
        slug = p.stem
        data = json.loads(p.read_text())
        ind = _match_industry(slug)
        registry[slug] = {
            "slug": slug,
            "industry": ind,
            "heroTitle": data.get("heroTitle", "") or data.get("pageTitle", ""),
            "heroSubtitle": data.get("heroSubtitle", ""),
            "heroSideImg": data.get("heroSideImg", ""),
            "tokens": _content_tokens(slug, ind),
        }
    return registry


def candidates_for(self_slug: str, registry: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    self = registry[self_slug]
    same: list[dict] = []
    related: list[dict] = []
    for slug, r in registry.items():
        if slug == self_slug:
            continue
        if r["industry"] and r["industry"] == self["industry"]:
            same.append(r)
            continue
        overlap = self["tokens"] & r["tokens"]
        if overlap:
            related.append({**r, "_overlap": sorted(overlap)})
    related.sort(key=lambda x: (-len(x["_overlap"]), x["slug"]))
    return same[:MAX_SAME_CANDIDATES], related[:MAX_RELATED_CANDIDATES]


def call_kimi(messages: list[dict]) -> str:
    max_attempts = 8
    for attempt in range(max_attempts):
        try:
            resp = CLIENT.chat.completions.create(
                model="kimi-k2.5",
                messages=messages,
                temperature=1,
                response_format={"type": "json_object"},
            )
            return resp.choices[0].message.content
        except (RateLimitError, APITimeoutError, APIError) as e:
            if attempt == max_attempts - 1:
                raise
            delay = min(120, 5 * (2 ** attempt)) + random.uniform(0, 2)
            print(f"    transient error ({type(e).__name__}): sleeping {delay:.1f}s "
                  f"[attempt {attempt + 1}/{max_attempts}]", flush=True)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def validate_response(parsed: LinkingResponse, trade: dict, self_slug: str,
                      allowed_slugs: set[str]) -> list[str]:
    errors: list[str] = []
    for ot in parsed.otherTrades:
        slug = ot.href.removeprefix(ROUTE_PREFIX).strip("/")
        if slug not in allowed_slugs:
            errors.append(f"otherTrades href slug '{slug}' not in candidates")
        if slug == self_slug:
            errors.append(f"otherTrades self-link: {slug}")
    for il in parsed.inline_links:
        if il.target_slug not in allowed_slugs:
            errors.append(f"inline_links target_slug '{il.target_slug}' not in candidates")
        if il.target_slug == self_slug:
            errors.append(f"inline_links self-link: {il.target_slug}")
        wc = len(il.anchor_text.split())
        if wc < MIN_ANCHOR_WORDS:
            errors.append(f"anchor '{il.anchor_text}' too short ({wc} words, min {MIN_ANCHOR_WORDS})")
        if wc > MAX_ANCHOR_WORDS:
            errors.append(f"anchor '{il.anchor_text}' too long ({wc} words, max {MAX_ANCHOR_WORDS})")
        m = re.match(r"(features|faqs)\[(\d+)\]\.(desc|a)", il.location)
        section, idx, field = m.group(1), int(m.group(2)), m.group(3)
        if idx >= len(trade[section]):
            errors.append(f"location {il.location} index out of bounds")
            continue
        if il.anchor_text not in trade[section][idx][field]:
            errors.append(f"anchor '{il.anchor_text}' not present in {il.location}")
    return errors


def apply_links(trade: dict, parsed: LinkingResponse, registry: dict[str, dict]) -> dict:
    cards = []
    for ot in parsed.otherTrades:
        slug = ot.href.removeprefix(ROUTE_PREFIX).strip("/")
        card = ot.model_dump()
        card["img"] = registry[slug]["heroSideImg"]
        cards.append(card)
    trade["otherTrades"] = cards
    for il in parsed.inline_links:
        m = re.match(r"(features|faqs)\[(\d+)\]\.(desc|a)", il.location)
        section, idx, field = m.group(1), int(m.group(2)), m.group(3)
        href = f"{ROUTE_PREFIX}{il.target_slug}"
        anchor_html = f'<a href="{href}">{il.anchor_text}</a>'
        trade[section][idx][field] = trade[section][idx][field].replace(il.anchor_text, anchor_html, 1)
    return trade


def _summarise(c: dict, include_industry: bool = False, include_overlap: bool = False) -> dict:
    out = {
        "slug": c["slug"],
        "heroTitle": c["heroTitle"],
        "heroSubtitle": c["heroSubtitle"],
    }
    if include_industry:
        out["industry"] = c["industry"]
    if include_overlap:
        out["shared_keywords"] = c["_overlap"]
    return out


def process_file(path: Path, out_dir: Path, registry: dict[str, dict]) -> dict:
    self_slug = path.stem
    trade = json.loads(path.read_text())
    same, related = candidates_for(self_slug, registry)
    same_slugs = {c["slug"] for c in same}
    related_slugs = {c["slug"] for c in related}
    allowed = same_slugs | related_slugs
    industry = registry[self_slug]["industry"]

    if not allowed:
        out_path = out_dir / path.name
        trade["otherTrades"] = []
        out_path.write_text(json.dumps(trade, indent=2, ensure_ascii=False) + "\n")
        return {"slug": self_slug, "industry": industry, "same": 0, "related": 0,
                "otherTrades": 0, "inline_links": 0, "skipped": True}

    same_summary = [_summarise(c) for c in same]
    related_summary = [_summarise(c, include_industry=True, include_overlap=True) for c in related]

    system = (
        "You add HIGHLY CONTEXTUAL internal links between Sophiie trade pages. "
        f"All hrefs MUST start with {ROUTE_PREFIX} followed by a candidate slug.\n\n"
        "CANDIDATE POOLS:\n"
        "- SAME-INDUSTRY: peers in the same industry as the current page.\n"
        "- RELATED (cross-industry): pages in other industries that share ≥1 service "
        "keyword with this page (e.g., 'scheduling', 'estimating', 'invoicing', 'ai', "
        "'answering-service', 'crm', 'marketing').\n\n"
        "ANCHOR TEXT RULES (strict):\n"
        "- Anchor must be a VERBATIM substring of the source field (case-sensitive).\n"
        f"- Anchor must be a NATURAL {MIN_ANCHOR_WORDS}-{MAX_ANCHOR_WORDS} word phrase.\n"
        "- Reject single generic words: 'CRM', 'scheduling', 'quotes', 'billing'.\n"
        "- Prefer noun phrases describing the destination capability, not filler or "
        "generic brand hooks like 'Sophiie answers 24/7'.\n\n"
        "SEMANTIC RELEVANCE (mandatory for EVERY link):\n"
        "- Use the destination's heroTitle + heroSubtitle to judge what the page is about.\n"
        "- A reader clicking the anchor should land on a page whose topic is the obvious "
        "payoff of the anchor phrase.\n\n"
        "RELATED (cross-industry) RULES — extra strict:\n"
        "- Only pick a related link when the anchor describes the shared service concept "
        "(the 'shared_keywords' in the candidate). Example: an anchor mentioning "
        "'scheduling crews' can point to any industry's scheduling page.\n"
        "- Do NOT use industry-specific anchors (e.g. 'books plumbing jobs') for a "
        "different-industry target.\n"
        "- Do NOT use generic brand hooks for related targets.\n\n"
        "GOOD related examples:\n"
        "  plumbers page → 'centralise customer contacts and job history' → appliance-repair-crm\n"
        "  pest-control page → 'send quotes and invoices in one click' → plumber-invoicing-software\n"
        "  flooring page → 'estimating quotes from site measurements' → carpentry-estimating-software\n\n"
        "BAD related examples (DO NOT produce):\n"
        "  plumbers page → 'Sophiie answers 24/7' → ai-pest-control  (generic hook, no topic tie)\n"
        "  appliance-repair page → 'sends branded confirmations' → lawn-care-business-software\n\n"
        "LINK MIX RULES:\n"
        f"- Max {MAX_OTHER_TRADES} otherTrades cards, max {MAX_INLINE_LINKS} inline_links total.\n"
        "- Prefer a mix: ~2-3 same-industry + ~1-2 related per section. If strong related "
        "candidates don't exist, produce FEWER rather than weak links. Quality beats quota.\n\n"
        "OUTPUT FORMAT:\n"
        "- otherTrades: [{href, alt, title, description}] — DO NOT emit img, it is filled "
        "  server-side from the candidate's own heroSideImg.\n"
        "- inline_links: [{target_slug, anchor_text, location}] where location is "
        "  'features[N].desc' or 'faqs[N].a'.\n"
    )
    user = (
        f"SELF_INDUSTRY: {industry}\nSELF_SLUG (exclude): {self_slug}\n\n"
        f"CURRENT TRADE PAGE:\n{json.dumps(trade, indent=2, ensure_ascii=False)}\n\n"
        f"SAME-INDUSTRY CANDIDATES ({len(same_summary)}):\n"
        f"{json.dumps(same_summary, indent=2, ensure_ascii=False)}\n\n"
        f"RELATED CANDIDATES (cross-industry, ranked by shared keyword count, "
        f"{len(related_summary)}):\n"
        f"{json.dumps(related_summary, indent=2, ensure_ascii=False)}\n\n"
        "Return JSON:\n"
        "{\"otherTrades\": [{\"href\":..., \"alt\":..., \"title\":..., \"description\":...}, ...],\n"
        " \"inline_links\": [{\"target_slug\":..., \"anchor_text\":..., "
        "\"location\":\"features[N].desc\"|\"faqs[N].a\"}, ...]}"
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

    last_error = ""
    for attempt in range(MAX_RETRIES + 1):
        content = call_kimi(messages)
        try:
            parsed = LinkingResponse.model_validate_json(content)
            errors = validate_response(parsed, trade, self_slug, allowed)
            if errors:
                raise ValueError("; ".join(errors))
            mutated = apply_links(trade, parsed, registry)
            out_path = out_dir / path.name
            out_path.write_text(json.dumps(mutated, indent=2, ensure_ascii=False) + "\n")
            same_count = sum(1 for il in parsed.inline_links if il.target_slug in same_slugs)
            rel_count = sum(1 for il in parsed.inline_links if il.target_slug in related_slugs)
            return {"slug": self_slug, "industry": industry,
                    "same": len(same), "related": len(related),
                    "otherTrades": len(parsed.otherTrades),
                    "inline_links": len(parsed.inline_links),
                    "inline_same": same_count, "inline_related": rel_count,
                    "attempts": attempt + 1}
        except (ValidationError, ValueError, json.JSONDecodeError) as e:
            last_error = str(e)
            if attempt == MAX_RETRIES:
                break
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user",
                "content": f"Validation failed: {last_error}\nFix and resend ONLY the JSON object."})

    return {"slug": self_slug, "industry": industry,
            "same": len(same), "related": len(related),
            "error": last_error[:200], "attempts": MAX_RETRIES + 1}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--in-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--overwrite", action="store_true",
                   help="reprocess files even if they already exist in out-dir")
    args = p.parse_args()

    in_dir = Path(args.in_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    registry = build_registry(in_dir)
    all_files = sorted(in_dir.glob("*.json"))
    if args.overwrite:
        files = all_files
    else:
        files = [p for p in all_files if not (out_dir / p.name).exists()]
    if args.limit:
        files = files[:args.limit]

    print(f"Processing {len(files)} files → {out_dir}")
    print(f"  (skipped {len(all_files) - len(files)} already-done files; "
          f"pass --overwrite to redo)")
    print(f"Registry size: {len(registry)} | industries: "
          f"{len({r['industry'] for r in registry.values() if r['industry']})}\n")
    for i, path in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {path.name}", flush=True)
        try:
            result = process_file(path, out_dir, registry)
        except Exception as e:
            result = {"slug": path.stem, "fatal_error": f"{type(e).__name__}: {e}"[:300]}
        print(f"  {json.dumps(result, ensure_ascii=False)}\n", flush=True)


if __name__ == "__main__":
    main()
