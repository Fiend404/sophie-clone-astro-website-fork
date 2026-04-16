"""Insert inline internal links from industry landing pages → sub-service pages.

For each src/data/industry-landing/{slug}.json, Kimi selects 8-12 anchors
inside introBody / painPoints[].desc / benefits[].desc / faqs[].a and links
them to matching sub-service pages at /industries-why-sophiies/{sub_slug}.

Every target slug MUST belong to the SAME industry (candidate pool = slugs
we parsed from src/data/trades that matched the industry keyword). Anchor
text must be a verbatim substring of the source field.

Usage:
  uv run --with openai --with pydantic python3 run_industry_linking.py --all
  uv run --with openai --with pydantic python3 run_industry_linking.py --industry plumbing
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import List

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError, field_validator

from inspect_industry import build_map, INDUSTRY_LABELS

ROUTE_PREFIX = "/industries-why-sophiies/"
LANDING_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/industry-landing")
MAX_INLINE_LINKS = 12
MIN_INLINE_LINKS = 6
MIN_ANCHOR_WORDS = 3
MAX_ANCHOR_WORDS = 8
MAX_RETRIES = 2

CLIENT = OpenAI(
    base_url="https://api.moonshot.ai/v1",
    api_key="sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD",
)


class LinkInsertion(BaseModel):
    target_slug: str
    anchor_text: str
    location: str

    @field_validator("location")
    @classmethod
    def loc_format(cls, v: str) -> str:
        if not re.match(
            r"^(introBody|painPoints\[\d+\]\.desc|benefits\[\d+\]\.desc|faqs\[\d+\]\.a|ctaBody)$",
            v,
        ):
            raise ValueError(
                "location must be 'introBody', 'ctaBody', 'painPoints[N].desc', "
                "'benefits[N].desc', or 'faqs[N].a'"
            )
        return v


class LinkingResponse(BaseModel):
    inline_links: List[LinkInsertion] = Field(..., min_length=MIN_INLINE_LINKS, max_length=MAX_INLINE_LINKS)


def get_field(landing: dict, location: str) -> str:
    if location in ("introBody", "ctaBody"):
        return landing[location]
    m = re.match(r"(painPoints|benefits|faqs)\[(\d+)\]\.(desc|a)", location)
    section, idx, field = m.group(1), int(m.group(2)), m.group(3)
    if idx >= len(landing[section]):
        raise IndexError(location)
    return landing[section][idx][field]


def set_field(landing: dict, location: str, value: str) -> None:
    if location in ("introBody", "ctaBody"):
        landing[location] = value
        return
    m = re.match(r"(painPoints|benefits|faqs)\[(\d+)\]\.(desc|a)", location)
    section, idx, field = m.group(1), int(m.group(2)), m.group(3)
    landing[section][idx][field] = value


def validate_response(parsed: LinkingResponse, landing: dict, allowed: set, self_slug: str) -> list[str]:
    errors = []
    seen_anchors = set()
    for il in parsed.inline_links:
        if il.target_slug not in allowed:
            errors.append(f"target_slug '{il.target_slug}' not in candidates")
            continue
        if il.target_slug == self_slug:
            errors.append(f"self-link to industry slug: {il.target_slug}")
            continue
        wc = len(il.anchor_text.split())
        if wc < MIN_ANCHOR_WORDS:
            errors.append(f"anchor '{il.anchor_text}' too short ({wc} words, min {MIN_ANCHOR_WORDS})")
            continue
        if wc > MAX_ANCHOR_WORDS:
            errors.append(f"anchor '{il.anchor_text}' too long ({wc} words, max {MAX_ANCHOR_WORDS})")
            continue
        try:
            source = get_field(landing, il.location)
        except IndexError:
            errors.append(f"location {il.location} out of bounds")
            continue
        if il.anchor_text not in source:
            errors.append(f"anchor '{il.anchor_text}' not present in {il.location}")
            continue
        if il.anchor_text in seen_anchors:
            errors.append(f"duplicate anchor '{il.anchor_text}'")
        seen_anchors.add(il.anchor_text)
    return errors


def apply_links(landing: dict, parsed: LinkingResponse) -> dict:
    # Apply links one by one, respecting that after each replacement the source
    # field changes. Only replace the first unlinked occurrence of each anchor.
    for il in parsed.inline_links:
        src = get_field(landing, il.location)
        href = f"{ROUTE_PREFIX}{il.target_slug}"
        anchor_html = f'<a href="{href}">{il.anchor_text}</a>'
        # Guard: if the anchor has already been wrapped in <a>, skip
        already_linked = f'>{il.anchor_text}</a>' in src
        if already_linked:
            continue
        set_field(landing, il.location, src.replace(il.anchor_text, anchor_html, 1))
    return landing


def call_kimi(messages: list[dict]) -> str:
    resp = CLIENT.chat.completions.create(
        model="kimi-k2.5",
        messages=messages,
        temperature=1,
        response_format={"type": "json_object"},
    )
    return resp.choices[0].message.content


def process_industry(industry_slug: str) -> dict:
    path = LANDING_DIR / f"{industry_slug}.json"
    if not path.exists():
        return {"industry": industry_slug, "error": f"no landing JSON at {path}"}
    landing = json.loads(path.read_text())

    # Build allowed pool = all sub-service slugs that matched this industry
    idx = build_map()
    sub_services = idx.get(industry_slug, [])
    if not sub_services:
        return {"industry": industry_slug, "error": "no candidate sub-services"}
    allowed = {s["slug"] for s in sub_services}

    # Surface ONLY the fields Kimi should touch
    linkable_fields = {
        "introBody": landing["introBody"],
        "ctaBody": landing["ctaBody"],
        "painPoints": [{"desc": p["desc"]} for p in landing["painPoints"]],
        "benefits": [{"desc": b["desc"]} for b in landing["benefits"]],
        "faqs": [{"a": f["a"]} for f in landing["faqs"]],
    }

    sub_summary = [{"slug": s["slug"], "heroTitle": s["heroTitle"]} for s in sub_services]

    system = (
        "You insert HIGHLY CONTEXTUAL internal links from a Sophiie industry "
        "landing page to sub-service pages in the SAME industry. Every href "
        f"must be {ROUTE_PREFIX}<candidate-slug>.\n\n"
        "ANCHOR TEXT RULES (strict):\n"
        "- Anchor must be a verbatim substring of the source field (case-sensitive).\n"
        f"- Anchor must be a NATURAL {MIN_ANCHOR_WORDS}-{MAX_ANCHOR_WORDS} word phrase that reads naturally in surrounding copy.\n"
        "- Reject single generic words: 'CRM', 'scheduling', 'quotes', 'billing'.\n"
        "- Prefer noun phrases describing the destination sub-service.\n"
        "- Anchor phrases must be unique across all inline_links (no duplicates).\n\n"
        "SEMANTIC RELEVANCE:\n"
        "- The anchor must describe a capability that is clearly the destination page's topic.\n"
        "- Test: if a reader clicks the anchor, the destination heroTitle must feel "
        "like the obvious payoff.\n\n"
        "DISTRIBUTION:\n"
        f"- Produce {MIN_INLINE_LINKS}-{MAX_INLINE_LINKS} inline_links total.\n"
        "- Spread links across introBody, painPoints, benefits, faqs "
        "(avoid cramming all links into one field).\n"
        "- Prefer destinations with clear intent match over keyword-stuffing.\n"
    )
    user = (
        f"INDUSTRY: {landing['industryLabel']} ({landing['slug']})\n"
        f"SELF_SLUG (industry landing — DO NOT link to this):\n  {landing['slug']}\n\n"
        f"SOURCE FIELDS (anchors must be verbatim substrings of these):\n"
        f"{json.dumps(linkable_fields, indent=2, ensure_ascii=False)}\n\n"
        f"SUB-SERVICE CANDIDATES ({len(sub_summary)}):\n"
        f"{json.dumps(sub_summary, indent=2, ensure_ascii=False)}\n\n"
        'Return JSON: {"inline_links": [{"target_slug":..., "anchor_text":..., '
        '"location":"introBody|ctaBody|painPoints[N].desc|benefits[N].desc|faqs[N].a"}, ...]}'
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

    last_error = ""
    for attempt in range(MAX_RETRIES + 1):
        content = call_kimi(messages)
        try:
            parsed = LinkingResponse.model_validate_json(content)
            errs = validate_response(parsed, landing, allowed, landing["slug"])
            if errs:
                raise ValueError("; ".join(errs))
            mutated = apply_links(landing, parsed)
            path.write_text(json.dumps(mutated, indent=2, ensure_ascii=False) + "\n")
            # Count link distribution
            by_loc = {}
            for il in parsed.inline_links:
                base = re.sub(r"\[\d+\]", "", il.location)
                by_loc[base] = by_loc.get(base, 0) + 1
            return {
                "industry": industry_slug,
                "inline_links": len(parsed.inline_links),
                "by_loc": by_loc,
                "attempts": attempt + 1,
            }
        except (ValidationError, ValueError, json.JSONDecodeError) as e:
            last_error = str(e)
            if attempt == MAX_RETRIES:
                break
            messages.append({"role": "assistant", "content": content})
            messages.append({
                "role": "user",
                "content": f"Validation failed: {last_error}\nFix and resend ONLY the JSON object.",
            })

    return {"industry": industry_slug, "error": last_error[:300], "attempts": MAX_RETRIES + 1}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--industry", type=str)
    g.add_argument("--all", action="store_true")
    args = p.parse_args()

    if args.all:
        industries = [k for k in INDUSTRY_LABELS if (LANDING_DIR / f"{k}.json").exists()]
    else:
        industries = [args.industry]

    print(f"Linking {len(industries)} industry landing pages\n")
    ok = err = 0
    for i, ind in enumerate(industries, 1):
        res = process_industry(ind)
        if "error" in res:
            err += 1
            print(f"[{i}/{len(industries)}] {ind} → ERROR: {res['error']}")
        else:
            ok += 1
            print(f"[{i}/{len(industries)}] {ind} → {res['inline_links']} links | attempts={res['attempts']} | {res['by_loc']}")

    print(f"\ndone: {ok} ok, {err} errors")


if __name__ == "__main__":
    main()
