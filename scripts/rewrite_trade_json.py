#!/usr/bin/env python3
"""
Rewrite metaDescription, heroSubtitle, featuresHeading,
features[].{title, desc}, steps[].{title, desc}, and faqs[].{q, a} in a
trade landing-page JSON so they reflect the core topic derived from
`slug` + `heroTitle`. Uses Pydantic AI with DeepSeek V3.2 via OpenRouter
(non-reasoning).

Array lengths are preserved: the model returns exactly the same number of
features, steps, and faqs as the input, and only the listed fields are
rewritten. All other keys (slug, pageTitle, heroTitle, heroSideImg,
phoneSectionImg, otherTrades, features[].img, steps[].num, steps[].lottie)
are left untouched. `heroTitle` stays frozen — it's the core-topic anchor.

Usage:

    # single file, no cross-linking
    uv run --with pydantic-ai --with openai scripts/rewrite_trade_json.py \
        --file src/data/trades/plumbers.json

    # single file, with related-slug internal links (comma-separated)
    uv run --with pydantic-ai --with openai scripts/rewrite_trade_json.py \
        --file src/data/trades/auto-detailing-crm.json \
        --related-slugs auto-detailing-scheduling-software,auto-detailing-booking-software

    # batch mode — paths file (one JSON path per line), 20-worker concurrency;
    # each file's related-slugs auto-derived as top-K TF-IDF similar pages in batch
    awk '{print "src/data/trades/"$0".json"}' /tmp/auto-detailing-slugs.txt \
        > /tmp/auto-detailing-paths.txt
    uv run --with pydantic-ai --with openai --with scikit-learn scripts/rewrite_trade_json.py \
        --files-from /tmp/auto-detailing-paths.txt --workers 20

    # all 423 trade JSONs — top-15 TF-IDF related per file (default), 20 workers
    ls src/data/trades/*.json > /tmp/all-trade-paths.txt
    uv run --with pydantic-ai --with openai --with scikit-learn scripts/rewrite_trade_json.py \
        --files-from /tmp/all-trade-paths.txt --workers 20 --top-k-related 15

Internal links are embedded as MARKDOWN in features[].desc and faqs[].a:
    [anchor text](/industries-why-sophiies/<slug>)
The Astro template currently renders these as plain text. To make them
clickable, add a markdown-to-html parse step (e.g. marked or remark) at
render time or at build time before writing the JSON.

Reads OPENROUTER_API_KEY from env; falls back to the project default key.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIModel, OpenAIModelSettings
from pydantic_ai.providers.openai import OpenAIProvider

OPENROUTER_API_KEY = os.environ.get(
    "OPENROUTER_API_KEY",
    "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",
)
OPENROUTER_MODEL = "deepseek/deepseek-v3.2-exp"
TRADES_DIR_DEFAULT = Path("src/data/trades")


class Feature(BaseModel):
    title: str = Field(description="Concise feature card heading, 3-6 words, trade-specific")
    desc: str = Field(description="Feature body copy, 1-3 sentences, specific and actionable")


class Step(BaseModel):
    title: str = Field(description="Short step heading, 3-6 words, action-oriented (e.g. 'Train Sophiie', 'Capture Every Call')")
    desc: str = Field(description="Step body copy, 1-2 sentences, describes what happens at that step for the core topic")


class Faq(BaseModel):
    q: str = Field(description="FAQ question phrased as a prospect in this trade would ask")
    a: str = Field(description="FAQ answer, 2-4 sentences, specific, no invented pricing or integrations")


class Rewrite(BaseModel):
    metaDescription: str = Field(description="SEO meta description, 140-160 characters, mentions the trade and the core topic")
    heroSubtitle: str = Field(description="Short hero sub-heading, 6-12 words, pattern like '24/7 AI Office Manager for <trade>' or a direct restatement of the core topic")
    featuresHeading: str = Field(description="H2 heading above the features grid, pattern like 'Why choose <core topic>?' (question form preferred)")
    features: List[Feature]
    steps: List[Step]
    faqs: List[Faq]


# --- Internal-linking context helpers --------------------------------------

def load_related_context(
    slugs: List[str],
    trades_dir: Path = TRADES_DIR_DEFAULT,
    meta_truncate: int = 200,
) -> List[Dict[str, str]]:
    """
    Read each related slug's JSON and return a list of compact context dicts
    for the LLM to use when writing internal-link anchor text. Missing or
    malformed files are skipped silently.

    Returned shape per entry:
        {"slug": ..., "heroTitle": ..., "heroSubtitle": ..., "metaDescription": ...}

    metaDescription is truncated to `meta_truncate` chars so the prompt stays
    compact when dozens of related pages are supplied.
    """
    ctx: List[Dict[str, str]] = []
    for slug in slugs:
        path = trades_dir / f"{slug}.json"
        if not path.is_file():
            continue
        try:
            d = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        meta = (d.get("metaDescription") or "").strip()
        if len(meta) > meta_truncate:
            meta = meta[:meta_truncate].rstrip() + "..."
        ctx.append({
            "slug": slug,
            "heroTitle": (d.get("heroTitle") or "").strip(),
            "heroSubtitle": (d.get("heroSubtitle") or "").strip(),
            "metaDescription": meta,
        })
    return ctx


def compute_top_k_related(
    files: List[Path],
    k: int,
) -> Dict[str, List[str]]:
    """
    For each file in `files`, return the top-`k` most similar slugs (by TF-IDF
    cosine similarity on heroTitle + heroSubtitle + metaDescription) from the
    rest of the batch. Result maps self-slug -> [related-slug, ...].

    Imported lazily so single-file mode doesn't need scikit-learn.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    slugs: List[str] = []
    texts: List[str] = []
    for fp in files:
        try:
            d = json.loads(fp.read_text())
        except (OSError, json.JSONDecodeError):
            slugs.append(fp.stem)
            texts.append("")
            continue
        slugs.append(d.get("slug") or fp.stem)
        texts.append(" ".join([
            d.get("heroTitle", "") or "",
            d.get("heroSubtitle", "") or "",
            d.get("metaDescription", "") or "",
        ]))

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    X = vec.fit_transform(texts)
    sim = cosine_similarity(X)

    out: Dict[str, List[str]] = {}
    for i, self_slug in enumerate(slugs):
        scored = [(sim[i, j], slugs[j]) for j in range(len(slugs)) if j != i]
        scored.sort(key=lambda r: -r[0])
        out[self_slug] = [s for _, s in scored[:k]]
    return out


def format_related_context(ctx_list: List[Dict[str, str]]) -> str:
    """
    Format the output of load_related_context as a compact prompt block.
    Empty list returns an empty string.
    """
    if not ctx_list:
        return ""
    lines = ["Related pages available for internal linking:"]
    for c in ctx_list:
        lines.append(f"  - slug: {c['slug']}")
        lines.append(f"    heroTitle: {c['heroTitle']}")
        if c.get("heroSubtitle"):
            lines.append(f"    heroSubtitle: {c['heroSubtitle']}")
        if c.get("metaDescription"):
            lines.append(f"    metaDescription: {c['metaDescription']}")
    return "\n".join(lines) + "\n"


# --- Few-shot example ------------------------------------------------------

FEW_SHOT_EXAMPLE = """
Example — good rewrite for a different topic (style reference only; do NOT copy the content):

Input topic: "Electrician Scheduling Software" (slug: electrician-scheduling-software)
Input features count: 3, input steps count: 4, input faqs count: 2.
Related pages available for internal linking:
  - slug: electrician-dispatch-software
    heroTitle: Electrician Dispatch Software
    heroSubtitle: 24/7 AI Office Manager for Electrical Contractors
  - slug: electrician-crm
    heroTitle: Electrician CRM
    heroSubtitle: Customer records built for Australian sparkies
  - slug: electrician-booking-software
    heroTitle: Electrician Booking Software
    heroSubtitle: Self-service booking for electrical call-outs

IMPORTANT: The core topic here is "Electrician Scheduling Software". EVERY
feature and EVERY faq stays locked on THAT single topic. Features do not wander
into unrelated capabilities (no after-hours call answering, no invoicing, no
CRM, no lead gen) — every item is another angle on SCHEDULING for electricians.
FAQs answer questions a buyer would ask specifically about the scheduling
product.

Internal linking rule: weave 2–4 markdown links across features[].desc and
faqs[].a using:
  [anchor text](/industries-why-sophiies/<related-slug>)
Only link to slugs from the Related pages list above. Never fabricate slugs.
Anchor text is the related page's product name (title case), not generic
phrases like "click here" or "learn more". At most ONE internal link per
desc or answer. 2–4 total across the whole rewrite is the target.

Expected output (exactly this shape, counts match input):

{
  "metaDescription": "Sophiie's scheduling software for electricians books, reschedules, and optimises every job so your sparkies always turn up on time without admin.",
  "heroSubtitle": "Smarter scheduling for Australian electrical contractors",
  "featuresHeading": "Why choose Sophiie's electrician scheduling software?",
  "features": [
    {
      "title": "Automatic Job Scheduling",
      "desc": "Every enquiry is slotted into the first available electrician's calendar based on location, licence class, and existing bookings — no manual diary juggling. Works hand-in-hand with [Electrician Dispatch Software](/industries-why-sophiies/electrician-dispatch-software) once jobs need to hit the road."
    },
    {
      "title": "Smart Reschedule Handling",
      "desc": "When an electrician runs over or a customer needs a new time, Sophiie rebooks the job into the next compatible slot and notifies both sides by SMS."
    },
    {
      "title": "Travel-Aware Time Blocks",
      "desc": "Scheduled jobs include realistic travel buffers between suburbs so back-to-back electrical callouts never clash or leave your team stranded in traffic. Customer history from your [Electrician CRM](/industries-why-sophiies/electrician-crm) is pulled in automatically so repeat visits skip repeat questions."
    }
  ],
  "steps": [
    {
      "title": "Train Sophiie on your crew",
      "desc": "Load each electrician's licence class, service suburbs, and working hours so Sophiie knows exactly who can take which job."
    },
    {
      "title": "Capture every enquiry",
      "desc": "Incoming calls, SMS, and web forms are qualified 24/7 and routed into the scheduling engine with no manual triage."
    },
    {
      "title": "Auto-slot into the calendar",
      "desc": "Sophiie matches the job to the best available electrician and books it into their diary with travel-aware buffers."
    },
    {
      "title": "Confirm and remind",
      "desc": "Customers get an SMS confirmation and reminder before the appointment, with a self-service reschedule link if plans change."
    }
  ],
  "faqs": [
    {
      "q": "Can the scheduler match jobs to the right electrician?",
      "a": "Yes. Once each electrician's licence class, service suburbs, and working hours are set, Sophiie only schedules jobs to electricians who are qualified and available."
    },
    {
      "q": "Will customers get confirmation of their scheduled time?",
      "a": "Yes. As soon as Sophiie books the job, the customer receives an SMS with the electrician's name, scheduled time window, and a self-service link to reschedule — the same link used by [Electrician Booking Software](/industries-why-sophiies/electrician-booking-software)."
    }
  ]
}

Why this is a good rewrite:
- The core topic "Electrician Scheduling Software" stays persistent across all
  5 strings. Nothing drifts into general receptionist / invoicing / lead gen.
- Each feature is a different ANGLE on the same topic (booking, rescheduling,
  travel-aware blocks) rather than a different product.
- FAQs are questions a buyer of this specific scheduling product would ask.
- metaDescription is ~150 chars and names both the trade and the topic.
- Australian English: "licence", "suburbs", "sparkies".
- 3 internal links embedded naturally (dispatch, CRM, booking) — each anchor
  text is the related page's product name, and each link flows from the
  surrounding sentence. No "click here" or dumped URLs.
""".strip()


# --- Prompt builder --------------------------------------------------------

def build_prompt(
    data: dict,
    n_features: int,
    n_steps: int,
    n_faqs: int,
    related_context: List[Dict[str, str]],
) -> str:
    slug = data.get("slug", "")
    hero = data.get("heroTitle", "")
    raw = json.dumps(data, indent=2)

    if related_context:
        related_block = (
            format_related_context(related_context)
            + "\n"
            + "Internal linking rule:\n"
            "- Weave 2–4 markdown links across features[].desc and faqs[].a,\n"
            "  using [anchor](/industries-why-sophiies/<slug>).\n"
            "- Only link to slugs from the list above. Never fabricate slugs.\n"
            "- Anchor text should be the related page's product name (title case),\n"
            "  not generic phrases like \"click here\" or \"learn more\".\n"
            "- At most ONE internal link per desc or answer.\n"
            "- Not every field needs a link; 2–4 total across the rewrite is the target.\n\n"
        )
    else:
        related_block = (
            "No related pages provided. Do NOT include any internal links in the\n"
            "rewrite — keep features[].desc and faqs[].a as plain text.\n\n"
        )

    return (
        "You are rewriting landing-page copy for Sophiie, an AI office-manager / receptionist "
        "product for Australian trade and service businesses.\n\n"
        f"{FEW_SHOT_EXAMPLE}\n\n"
        "----------------------------------------\n"
        "NOW YOUR TASK:\n"
        "----------------------------------------\n\n"
        f"Core topic: {hero}\n"
        f"Slug: {slug}\n\n"
        f"{related_block}"
        "Rewrite ONLY these fields so they properly reflect the core topic above:\n"
        f"- metaDescription: 1 string, 140-160 characters, centred on the core topic.\n"
        f"- heroSubtitle: 1 short string, 6-12 words, restates the topic or its audience.\n"
        f"- featuresHeading: 1 string, H2 above features grid, question form preferred (e.g. 'Why choose <topic>?').\n"
        f"- features: exactly {n_features} entries. Rewrite each title + desc.\n"
        f"- steps: exactly {n_steps} entries. Rewrite each title + desc. Keep them in how-it-works order.\n"
        f"- faqs: exactly {n_faqs} entries. Rewrite each q + a.\n"
        "DO NOT touch heroTitle, slug, pageTitle, images, otherTrades, steps[].num, steps[].lottie, or any other fields.\n\n"
        "CRITICAL rule — core topic persistence:\n"
        "- The core topic above describes ONE thing. Every feature and every faq\n"
        "  must stay locked on that single topic, just exploring different\n"
        "  angles of it. Do NOT drift into unrelated product capabilities.\n"
        "- If the topic is narrow (e.g. a specific software category), every\n"
        "  feature must be another facet of THAT software, not a different\n"
        "  product feature.\n\n"
        "Other guidelines:\n"
        "- Tone: professional, friendly, trade-specific (match the example's voice).\n"
        "- Reference the trade explicitly where natural.\n"
        "- Do not invent pricing, integrations, guarantees, or stats.\n"
        "- Australian English spelling (enquiry, organise, specialise).\n"
        "- Do not change array lengths.\n"
        "- Do NOT copy the example content verbatim — it is only a style guide.\n\n"
        "Current full JSON (reference only; return ONLY the three rewritten fields):\n\n"
        f"{raw}\n"
    )


# --- Agent factory ---------------------------------------------------------

def make_agent() -> Agent:
    """Build a thread-safe Agent. pydantic-ai + httpx are safe to share across workers."""
    model = OpenAIModel(
        OPENROUTER_MODEL,
        provider=OpenAIProvider(
            base_url="https://openrouter.ai/api/v1",
            api_key=OPENROUTER_API_KEY,
        ),
    )
    return Agent(
        model=model,
        output_type=Rewrite,
        # Retry output validation up to 3 times before giving up. DeepSeek V3.2
        # occasionally returns a response that doesn't quite match the schema
        # (wrong array count, missing field) — 3 tries smooths this out.
        retries=3,
        # OpenRouter's `reasoning: {exclude: true}` keeps DeepSeek V3.2 non-reasoning.
        model_settings=OpenAIModelSettings(
            extra_body={"reasoning": {"exclude": True}},
        ),
        system_prompt=(
            "Return only the structured JSON output matching the schema. "
            "Preserve the exact requested array counts for features and faqs."
        ),
    )


# --- Per-file processor ----------------------------------------------------

def process_file(
    path: Path,
    agent: Agent,
    related_slugs: List[str],
    trades_dir: Path = TRADES_DIR_DEFAULT,
) -> str:
    """
    Rewrite one trade JSON in place. Returns a human-readable status string
    (prefixed "✓" on success, "✗" on handled failure). Raises on unexpected
    errors so the caller can log them.
    """
    if not path.is_file():
        return f"✗ {path}: not a file"

    data = json.loads(path.read_text())
    slug = data.get("slug", "")
    hero = data.get("heroTitle", "")
    if not slug or not hero:
        return f"✗ {path}: missing slug or heroTitle"

    n_features = len(data.get("features", []))
    n_steps = len(data.get("steps", []))
    n_faqs = len(data.get("faqs", []))
    if n_features == 0 or n_steps == 0 or n_faqs == 0:
        return f"✗ {path}: features={n_features} steps={n_steps} faqs={n_faqs}"

    # Exclude self-slug from related list
    related = [s for s in related_slugs if s and s != slug]
    ctx = load_related_context(related, trades_dir=trades_dir)

    prompt = build_prompt(data, n_features, n_steps, n_faqs, ctx)
    result = agent.run_sync(prompt)
    out: Rewrite = result.output

    if len(out.features) != n_features:
        return f"✗ {path}: model returned {len(out.features)} features, expected {n_features}"
    if len(out.steps) != n_steps:
        return f"✗ {path}: model returned {len(out.steps)} steps, expected {n_steps}"
    if len(out.faqs) != n_faqs:
        return f"✗ {path}: model returned {len(out.faqs)} faqs, expected {n_faqs}"

    data["metaDescription"] = out.metaDescription
    data["heroSubtitle"] = out.heroSubtitle
    data["featuresHeading"] = out.featuresHeading
    for i, f in enumerate(out.features):
        data["features"][i]["title"] = f.title
        data["features"][i]["desc"] = f.desc
    for i, s in enumerate(out.steps):
        data["steps"][i]["title"] = s.title
        data["steps"][i]["desc"] = s.desc
    for i, q in enumerate(out.faqs):
        data["faqs"][i]["q"] = q.q
        data["faqs"][i]["a"] = q.a

    path.write_text(json.dumps(data, indent=2) + "\n")
    link_note = f", {len(ctx)} related pages for linking" if ctx else ", no internal linking"
    return (
        f"✓ {path} (meta + heroSubtitle + featuresHeading + "
        f"{n_features} features + {n_steps} steps + {n_faqs} faqs{link_note})"
    )


# --- CLI entry -------------------------------------------------------------

def _derive_slug_from_path(p: Path) -> str:
    return p.stem


def main():
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--file", help="Single trade JSON path (mutated in place)")
    p.add_argument(
        "--files-from",
        help="Path to a text file containing one JSON path per line (batch mode)",
    )
    p.add_argument(
        "--related-slugs",
        default="",
        help=(
            "Comma-separated slugs available as internal link targets. "
            "In batch mode, if omitted, related = all OTHER slugs in the batch."
        ),
    )
    p.add_argument(
        "--workers",
        type=int,
        default=20,
        help="Concurrent workers for batch mode (default 20)",
    )
    p.add_argument(
        "--top-k-related",
        type=int,
        default=15,
        help=(
            "In batch mode, limit each file's related-slugs to the top-K most "
            "TF-IDF-similar pages in the batch (default 15). Set 0 to use every "
            "other batch slug as related (may blow out prompt size)."
        ),
    )
    p.add_argument(
        "--trades-dir",
        default=str(TRADES_DIR_DEFAULT),
        help="Directory containing the trade JSONs (for related-page lookup)",
    )
    args = p.parse_args()

    trades_dir = Path(args.trades_dir)

    # Resolve file list
    files: List[Path] = []
    if args.file:
        files.append(Path(args.file))
    if args.files_from:
        for line in Path(args.files_from).read_text().splitlines():
            line = line.strip()
            if line:
                files.append(Path(line))
    if not files:
        raise SystemExit("Supply --file or --files-from.")

    # Resolve related slugs per file
    explicit_related: Optional[List[str]] = None
    if args.related_slugs:
        explicit_related = [s.strip() for s in args.related_slugs.split(",") if s.strip()]

    batch_slugs = [_derive_slug_from_path(f) for f in files] if len(files) > 1 else []
    top_k_map: Dict[str, List[str]] = {}
    if len(files) > 1 and explicit_related is None and args.top_k_related > 0:
        print(f"Computing TF-IDF top-{args.top_k_related} related per file across {len(files)} files...",
              flush=True)
        top_k_map = compute_top_k_related(files, args.top_k_related)
        print("  done.", flush=True)

    def related_for(fp: Path) -> List[str]:
        if explicit_related is not None:
            return explicit_related
        self_slug = _derive_slug_from_path(fp)
        if top_k_map:
            return top_k_map.get(self_slug, [])
        if batch_slugs:
            return [s for s in batch_slugs if s != self_slug]
        return []

    agent = make_agent()

    # Execute
    if len(files) == 1:
        status = process_file(files[0], agent, related_for(files[0]), trades_dir)
        print(status)
        return

    print(f"Batch: {len(files)} files, workers={args.workers}, model={OPENROUTER_MODEL}")
    ok = fail = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {ex.submit(process_file, fp, agent, related_for(fp), trades_dir): fp for fp in files}
        for fut in as_completed(futures):
            fp = futures[fut]
            try:
                status = fut.result()
            except Exception as e:  # noqa: BLE001
                status = f"✗ {fp}: {type(e).__name__}: {e}"
            print(status, flush=True)
            if status.startswith("✓"):
                ok += 1
            else:
                fail += 1
    print(f"\nDone. ok={ok} fail={fail} total={len(files)}")
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
