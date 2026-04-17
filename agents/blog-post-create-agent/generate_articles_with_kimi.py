import argparse
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from openai import OpenAI
from tqdm import tqdm

OPENROUTER_API_KEY = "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"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL = "moonshotai/kimi-k2.5"

SAMPLE_DIR = Path(__file__).parent / "src" / "data" / "bodies" / "general"
SAMPLE_FILES = [
    "free-invoice-templates-contractors.md",
    "free-quote-templates-contractors.md",
    "how-to-chase-late-payments-contractors.md",
]

BRIEFS_DIR = Path("/Users/jasper/Desktop/seo-keyword-research/topical-maps/briefs")
OUTPUT_DIR = Path(__file__).parent / "generated-articles"

SYSTEM_PROMPT = """You are a professional article writer for Sophie, an Australian business software company.

You write SEO-optimised long-form articles targeting Australian contractors, tradies, and small service businesses.

You will receive a content brief specifying: title, URL, word count, target keywords with search volume, search intent, page structure with section descriptions, and FAQ questions.

Follow the brief structure exactly. Map each brief section to an H2 heading. Use the brief's FAQ questions as your FAQ H3 headings.

Follow these stylometric rules exactly:

VOICE AND TONE:
- Professional-authoritative with practitioner empathy
- Address the reader as "you/your" throughout
- Australian English spelling and references (ATO, BAS, ABN, GST where relevant)
- Active voice, minimal passive constructions
- Pragmatic problem-solver tone — state pain points factually, frame benefits as time/money saved

FORMATTING CONVENTIONS:
- **Bold** for: target SEO keywords on first meaningful use, and field/term labels in lists
- *Italic* exclusively for numbers, percentages, time periods, and dollar amounts — never for emphasis on prose words
- Paragraphs: 2-3 sentences max, never exceed 84 words
- Bullet lists: each bullet starts with a **bolded label** followed by a colon and explanation
- Include 1 comparison table (markdown) per article
- Include 4-6 external links to authoritative Australian sources (ATO, ACCC, industry bodies, named software tools)

CONTENT ARCHITECTURE:
- Frontmatter: slug, title, category "Smart Business", subtitle, description, author "Jacob Banks", date, tags, relatedSlugs, meta_description, keywords (from brief), canonical_url (from brief URL), hero_image_prompt, toc: auto
- Intro paragraph: stat-loaded opening with primary keyword, industry-specific scenarios, scope statement
- H2 sections mapped from the brief's PAGE STRUCTURE, each with: context/problem → specific data → practical solution
- Include :::image blocks (3 total, with descriptive AI prompt, alt text, size: 1200x630)
- Include :::chart blocks (2 total, with title line then label|value rows)
- End with H2 FAQ section using the brief's FAQ questions as H3 headings, each restating the primary keyword
- FAQ answers: direct statement, compliance context, threshold or recommendation

SENTENCE METRICS TO MATCH:
- Average sentence length: 18-20 words
- Distribution: ~24% short (≤12 words), ~59% medium (13-25 words), ~16% long (26-40 words)
- Quantify every major claim with a specific number or range in italics

KEYWORD STRATEGY:
- Primary keyword (highest search volume from brief) appears 5-7 times including bold, FAQ headings, and intro
- All secondary keywords from the brief bolded on first use
- FAQ headings are exact long-tail search queries rephrased as questions
- Match the search intent described in the brief

Set the date to: Apr 7, 2026
Set relatedSlugs to: [free-invoice-templates-contractors, free-quote-templates-contractors, how-to-chase-late-payments-contractors]

Output the complete markdown file including frontmatter fences (---).
"""


SAMPLE_BRIEFS = [
    {
        "file": "free-invoice-templates-contractors.md",
        "brief": """BRIEF: Free Invoice Templates for Contractors: Download and Send in Minutes
URL: /news/free-invoice-templates-contractors
Word Count: 1700
Content Type: Guide Page

TARGET KEYWORDS
  - free invoice template (5400, informational)
  - contractor invoice template (2100, commercial)
  - invoice template australia (1800, informational)
  - tradies invoice (900, informational)
  - GST invoice template (720, commercial)
  - invoicing software for tradies (540, commercial)

SEARCH INTENT
Australian contractors and tradies searching for downloadable invoice templates that meet ATO requirements for GST, ABN, and tax invoice compliance. Mix of informational (how to invoice properly) and commercial (ready-to-use templates and software recommendations). Users want to save admin time and get paid faster.

PAGE STRUCTURE
  Section 1: Why Professional Invoicing Matters for Australian Contractors - Cash flow impact of professional invoicing, ATO compliance requirements for tax invoices over $82.50, time savings from structured templates
  Section 2: Free Downloadable Invoice Templates for Every Trade - Mandatory fields for Australian compliance, construction/building templates with progress claims and variation tracking, service/maintenance templates with labour and materials breakdown
  Section 3: Understanding Invoice Terminology - Definitions of remit payment, invoice date, pre-authorised payment, credit balance, and NTE pricing for contractors new to formal invoicing
  Section 4: When to Move Beyond Templates to Automated Invoicing - Signs of outgrowing templates, upgrade path from free templates to mobile apps to full quoting and invoicing software
  FAQ: What should a free invoice template for contractors include
  FAQ: Are free invoice templates GST compliant in Australia
  FAQ: When should contractors switch from free invoice templates to invoicing software
  FAQ: What does remit payment mean on a contractor invoice
  FAQ: Can I use a free invoice template on my phone""",
    },
    {
        "file": "free-quote-templates-contractors.md",
        "brief": """BRIEF: Free Quote Templates for Contractors: Win More Jobs in Less Time
URL: /news/free-quote-templates-contractors
Word Count: 1700
Content Type: Guide Page

TARGET KEYWORDS
  - free quote template (4200, informational)
  - contractor quote template (1600, commercial)
  - quote template australia (1100, informational)
  - tradies quote (680, informational)
  - quoting software for tradies (450, commercial)
  - quote to invoice (390, commercial)

SEARCH INTENT
Australian contractors looking for professional quote templates to win more jobs. Need legally compliant formats that distinguish quotes from estimates under Australian Consumer Law. Speed of response and professional presentation are key conversion factors. Commercial undertone toward quoting software adoption.

PAGE STRUCTURE
  Section 1: Why a Professional Quote Wins More Work - First impression impact, legal distinction between quotes and estimates under Australian Consumer Law, speed-to-quote conversion data
  Section 2: Free Downloadable Quote Templates for Every Trade - Mandatory fields, construction/renovation templates with provisional sums and prime cost items, service/maintenance templates with labour and materials separation
  Section 3: What Separates a Winning Quote from a Losing One - Response speed, scope clarity, and professional presentation as the three factors that beat lowest price
  Section 4: When to Move Beyond Templates to Quoting Software - Signs of outgrowing templates, quote-to-invoice conversion workflow, automation benefits
  FAQ: What should a free quote template for contractors include
  FAQ: Are free quote templates legally binding in Australia
  FAQ: When should contractors switch from free quote templates to quoting software
  FAQ: How do I convert a quote into an invoice
  FAQ: What is the difference between a quote and an estimate""",
    },
    {
        "file": "how-to-chase-late-payments-contractors.md",
        "brief": """BRIEF: How to Chase Late Payments as an Australian Contractor
URL: /news/how-to-chase-late-payments-contractors
Word Count: 1700
Content Type: Guide Page

TARGET KEYWORDS
  - chase late payments (3800, informational)
  - overdue invoice contractor (1400, informational)
  - late payment tradies (950, informational)
  - debt recovery contractor (720, commercial)
  - payment reminder template (580, commercial)
  - contractor payment terms (440, informational)

SEARCH INTENT
Australian contractors frustrated by unpaid invoices seeking actionable scripts, escalation timelines, and legal options for recovering overdue payments. Need practical reminder templates and prevention strategies. Commercial undertone toward automated invoicing and payment collection tools.

PAGE STRUCTURE
  Section 1: Why Contractors Get Paid Late - Three categories of late payment causes (administrative delays, cash flow problems, deliberate avoidance) with percentage breakdown
  Section 2: The Payment Reminder Timeline - Structured escalation from courtesy reminder to letter of demand with copy-paste templates at each stage, legal options at 30+ days
  Section 3: How to Prevent Late Payments Before They Happen - Clear payment terms, deposits, payment links, late payment interest clauses as structural prevention
  Section 4: When to Automate Your Payment Collection - Manual follow-up limits, automated reminder sequences, pre-authorised direct debit for recurring clients
  FAQ: How do I chase a late payment without damaging the client relationship
  FAQ: What are my legal options for overdue invoices in Australia
  FAQ: How long should I wait before chasing a late payment
  FAQ: Can I charge interest on overdue contractor invoices
  FAQ: What is the best way to prevent late payments as a contractor""",
    },
]


def load_samples() -> list[dict]:
    messages = []
    for sample in SAMPLE_BRIEFS:
        path = SAMPLE_DIR / sample["file"]
        content = path.read_text()
        messages.append({
            "role": "user",
            "content": f"Write an article for this brief:\n\n{sample['brief']}",
        })
        messages.append({
            "role": "assistant",
            "content": content,
        })
    return messages


MIN_ARTICLE_LINES = 80
MAX_RETRIES = 3

THINK_PATTERN = re.compile(r"<think>(.*?)</think>", re.DOTALL)


def parse_thinking(content: str) -> tuple[str, str]:
    """Separate reasoning from article. Returns (reasoning, article)."""
    thinking_blocks = THINK_PATTERN.findall(content)
    reasoning = "\n\n".join(block.strip() for block in thinking_blocks)
    article = THINK_PATTERN.sub("", content).strip()
    return reasoning, article


def generate_article(brief_text: str, brief_name: str) -> tuple[str, str]:
    """Returns (reasoning, article) tuple."""
    client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=OPENROUTER_API_KEY)

    few_shot = load_samples()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *few_shot,
        {"role": "user", "content": f"Write an article for this brief:\n\n{brief_text}"},
    ]

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"[{brief_name}] Attempt {attempt}/{MAX_RETRIES} — sending to {MODEL}...")

        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.7,
            max_tokens=32768,
        )

        raw = response.choices[0].message.content or ""
        finish = response.choices[0].finish_reason
        usage = response.usage

        reasoning, article = parse_thinking(raw)
        lines = len(article.strip().splitlines())

        print(f"[{brief_name}] Attempt {attempt} — {lines} lines, finish={finish}, reasoning={len(reasoning)} chars, tokens={usage.completion_tokens}")

        if lines >= MIN_ARTICLE_LINES:
            return reasoning, article

        print(f"[{brief_name}] Too short ({lines} lines < {MIN_ARTICLE_LINES}), retrying...")

    raise ValueError(f"Failed after {MAX_RETRIES} attempts — last output was {lines} lines")


def slug_from_brief(brief_text: str, brief_path: Path) -> str:
    for line in brief_text.splitlines():
        if line.strip().startswith("URL:"):
            url = line.split("URL:", 1)[1].strip().strip("/")
            return url.split("/")[-1]
    return brief_path.stem


def resolve_brief(brief_arg: str) -> Path:
    brief_path = Path(brief_arg)
    if brief_path.exists():
        return brief_path
    brief_path = BRIEFS_DIR / f"{brief_arg}.md"
    if brief_path.exists():
        return brief_path
    brief_path = BRIEFS_DIR / brief_arg
    if brief_path.exists():
        return brief_path
    return None


def process_brief(brief_path: Path) -> str:
    brief_text = brief_path.read_text()
    slug = slug_from_brief(brief_text, brief_path)

    run_dir = OUTPUT_DIR / slug
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "brief.md").write_text(brief_text)

    reasoning, article = generate_article(brief_text, brief_path.name)

    article_path = run_dir / f"{slug}.md"
    article_path.write_text(article)

    if reasoning:
        (run_dir / "reasoning.md").write_text(reasoning)

    return str(article_path)


def main():
    parser = argparse.ArgumentParser(
        description="Generate Sophie blog articles from SEO briefs using Kimi K2.5 via OpenRouter"
    )
    parser.add_argument("--brief", nargs="+", required=True, help="Brief filename(s) or 'all' to process every brief in the briefs directory")
    parser.add_argument("--workers", type=int, default=20, help="Max concurrent workers (default: 20)")
    args = parser.parse_args()

    # Resolve brief paths
    if args.brief == ["all"]:
        brief_paths = sorted(BRIEFS_DIR.glob("*.md"))
    else:
        brief_paths = []
        for b in args.brief:
            resolved = resolve_brief(b)
            if resolved is None:
                parser.error(f"Brief not found: {b} (searched {BRIEFS_DIR})")
            brief_paths.append(resolved)

    print(f"Briefs: {len(brief_paths)}")
    print(f"Workers: {args.workers}")
    print(f"Output: {OUTPUT_DIR}")
    print()

    results = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_brief, bp): bp.name for bp in brief_paths}
        pbar = tqdm(total=len(futures), desc="Generating articles", unit="article")
        for future in as_completed(futures):
            name = futures[future]
            try:
                saved = future.result()
                results[name] = saved
                pbar.set_postfix_str(name, refresh=True)
            except Exception as e:
                errors[name] = str(e)
                pbar.set_postfix_str(f"FAIL: {name}", refresh=True)
            pbar.update(1)
        pbar.close()

    print(f"\n{'=' * 60}")
    print(f"COMPLETE: {len(results)} succeeded, {len(errors)} failed")
    print(f"{'=' * 60}")
    for name, path in sorted(results.items()):
        print(f"  {name} -> {path}")
    for name, err in sorted(errors.items()):
        print(f"  {name} -> FAILED: {err}")


if __name__ == "__main__":
    main()
