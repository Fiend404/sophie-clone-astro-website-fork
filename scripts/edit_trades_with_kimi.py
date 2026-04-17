"""
Loop through trade JSON files and use Kimi K2.5 (Moonshot direct API) to rewrite
each file's features/steps/FAQs so every block reflects the core topic implied
by the slug, while preserving pageTitle, images and Sophiie's voice.

The agent has exactly one tool: `edit`. It performs exact string replacements
on the target file (same contract as Claude Code's Edit tool).

Usage:
    uv run --with openai edit_trades_with_kimi.py \\
        --dir /Users/jasper/Desktop/sophie/website/src/data/trades \\
        --pattern "accounting-software-*.json"

    uv run --with openai edit_trades_with_kimi.py \\
        --dir /Users/jasper/Desktop/sophie/website/src/data/trades \\
        --start-from appliance-repair-scheduling-software.json
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from openai import AsyncOpenAI


MOONSHOT_API_KEY = "sk-lvBMVNvMnAyjtNIpNFWZjpMAv1J8jpw6Y4f9RjAjxnCOf89J"
MOONSHOT_BASE_URL = "https://api.moonshot.ai/v1"
MODEL_ID = "kimi-k2.5"
MAX_ITERS = 8


EXAMPLE_BEFORE = r"""{
  "slug": "accounting-software-for-auto-detailing",
  "pageTitle": "Accounting Software for Auto Detailing | 24/7 AI Office Manager | Sophiie AI",
  "metaDescription": "Run your auto detailing business on autopilot. Sophiie captures calls and enquiries, qualifies jobs, schedules appointments, sends quotes and invoices, and keeps every customer message in one place.",
  "heroTitle": "Accounting Software for Auto Detailing",
  "heroSubtitle": "24/7 AI Office Manager for Auto Detailing Companies",
  "featuresHeading": "Why choose accounting software for auto detailing?",
  "heroSideImg": "https://sophie-trade-images.b-cdn.net/auto-detailing/trade-banner.jpg",
  "phoneSectionImg": "https://sophie-trade-images.b-cdn.net/auto-detailing/sec-image.jpg",
  "features": [
    {
      "title": "AI Phone Answering for Auto Detailing",
      "desc": "Sophiie answers 24/7, qualifies jobs (interior detailing, exterior detailing, ceramic coating, paint correction, mobile detailing), books into your calendar and stores transcripts. Call-screening is rising amid phone-based scams (about one in three reported scams start by phone), and 61% of Australians used apps for voice calls in 2024 while landline use fell to 15%.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/content-5.jpg"
    },
    {
      "title": "Auto Detailing Invoicing & Accounting Software",
      "desc": "Sophiie generates branded quotes and invoices instantly after job completion, syncs with Xero for accurate bookkeeping, and tracks payments automatically. Digital invoicing reduces admin time and meets ATO guidance that electronic records help businesses meet their obligations.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/content-3.jpg"
    },
    {
      "title": "Field Management Software for Auto Detailers",
      "desc": "Capture vehicle condition photos, service notes, product usage and customer signatures in one timeline from enquiry to paid. Centralised digital records support smoother hand-offs between detailers and meet compliance requirements for warranty claims and insurance.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/ai-office.jpg"
    },
    {
      "title": "AI Messaging for Auto Detailing Business",
      "desc": "Centralise SMS and email so quotes, booking confirmations, care instructions and payment reminders auto-send while replies thread back to the job. This matches how Australians now communicate, with messaging and calling apps increasingly preferred over traditional phone lines.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/ai-msg.jpg"
    },
    {
      "title": "AI Website Chatbot for Auto Detailing Companies",
      "desc": "Give your website visitors immediate support using Sophiie, a smart AI Chatbot solution. Designed for effortless integration, it answers enquiries about services, pricing and availability, turning casual browsing into booked detailing appointments.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/improve-customer.jpg"
    }
  ],
  "steps": [
    { "num": "01", "title": "Train Sophiie", "desc": "Add your services (interior detailing, exterior detailing, ceramic coating, paint correction, mobile detailing), pricing, and service regions so she understands your business.", "lottie": "..." },
    { "num": "02", "title": "Connect Your Tools", "desc": "Sync calendars, Xero, ServiceM8, Jobber or other auto detailing software via Zapier or API.", "lottie": "..." },
    { "num": "03", "title": "Forward Calls & Messages", "desc": "Route your business line to Sophiie and embed web chat or booking forms on your site.", "lottie": "..." },
    { "num": "04", "title": "Automate Your Workflow", "desc": "Bookings, quotes, invoices, recurring maintenance reminders and follow-ups all run seamlessly in sync.", "lottie": "..." }
  ],
  "faqs": [
    { "q": "Will this accounting software work with our current calendar and Xero?", "a": "Yes. Two-way calendar sync and Xero integration keep scheduling and invoicing accurate across your auto detailing business." },
    { "q": "Can we keep using our existing detailing CRM or field management software?", "a": "Yes. Use Zapier or API to push contacts, jobs and invoice data to your CRM or existing auto detailing software." },
    { "q": "Does the software handle mobile detailing operations?", "a": "Yes. Sophiie manages bookings for both shop-based and mobile detailing services, factoring travel time and location into scheduling and invoicing." },
    { "q": "Can Sophiie generate invoices immediately after a detail is complete?", "a": "Yes. Sophiie creates branded invoices instantly using pre-set pricing, product usage and service details, then sends them via SMS or email for faster payment." }
  ],
  "otherTrades": []
}"""


EXAMPLE_AFTER = r"""{
  "slug": "accounting-software-for-auto-detailing",
  "pageTitle": "Accounting Software for Auto Detailing | 24/7 AI Office Manager | Sophiie AI",
  "metaDescription": "Streamline your auto detailing business with AI-powered accounting software. Sophiie handles quoting, invoicing, payments, Xero sync and BAS-ready reporting so your books stay accurate and your cash flow stays healthy.",
  "heroTitle": "Accounting Software for Auto Detailing",
  "heroSubtitle": "24/7 AI Office Manager for Auto Detailing Companies",
  "featuresHeading": "Why choose accounting software for auto detailing?",
  "heroSideImg": "https://sophie-trade-images.b-cdn.net/auto-detailing/trade-banner.jpg",
  "phoneSectionImg": "https://sophie-trade-images.b-cdn.net/auto-detailing/sec-image.jpg",
  "features": [
    {
      "title": "Quoting & Tax Invoicing for Auto Detailers",
      "desc": "Sophiie generates professional quotes and GST-compliant tax invoices instantly for interior detailing, exterior detailing, ceramic coating, paint correction and mobile detailing jobs. Digital invoicing meets ATO guidance that electronic records help businesses meet their tax obligations and shortens the time from job to payment.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/content-3.jpg"
    },
    {
      "title": "Xero, MYOB & QuickBooks Sync",
      "desc": "Every quote, invoice, payment and refund flows straight into Xero, MYOB or QuickBooks with the right GST codes and chart of accounts mapped to your detailing services. Reconciliations stay clean and your bookkeeper isn't re-keying line items at month-end.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/ai-office.jpg"
    },
    {
      "title": "Payments, Deposits & Overdue Chasing",
      "desc": "Take card payments and deposits at booking, send tap-to-pay invoice links by SMS or email, and let Sophiie politely chase overdue accounts on a schedule you set. Faster collection cycles protect cash flow during quieter detailing weeks and reduce reliance on awkward follow-up calls.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/ai-msg.jpg"
    },
    {
      "title": "Job Costing & Profit by Service",
      "desc": "Track product usage, labour hours and travel against each detail so you can see real margin on a ceramic coat versus an interior shampoo or full mobile package. Sophiie surfaces your most profitable services and customer types so pricing decisions are backed by actual numbers.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/content-5.jpg"
    },
    {
      "title": "BAS, GST & EOFY Reporting",
      "desc": "Income, expenses, GST collected and GST paid stay categorised against every job, with digital copies of invoices and receipts attached. When BAS or end of financial year rolls around, your accountant pulls a clean export from Xero, MYOB or QuickBooks instead of chasing paperwork.",
      "img": "https://sophie-trade-images.b-cdn.net/auto-detailing/improve-customer.jpg"
    }
  ],
  "steps": [
    { "num": "01", "title": "Set Up Services & Pricing", "desc": "Load your detailing services (interior, exterior, ceramic coating, paint correction, mobile), package pricing, GST settings and payment terms so quotes and invoices generate correctly.", "lottie": "..." },
    { "num": "02", "title": "Connect Your Accounting Tools", "desc": "Sync Xero, MYOB or QuickBooks plus your payment processor (Stripe, Square or eftpos) so invoices, payments and fees reconcile automatically.", "lottie": "..." },
    { "num": "03", "title": "Bill Straight from the Job", "desc": "Quote at booking, invoice when the car is handed back, and send a payment link by SMS or email — all without leaving the job record.", "lottie": "..." },
    { "num": "04", "title": "Automate Reminders & Reporting", "desc": "Sophiie chases overdue invoices and produces revenue, GST and job-profit reports on a schedule you choose, ready for BAS and EOFY.", "lottie": "..." }
  ],
  "faqs": [
    { "q": "Will this accounting software integrate with Xero or MYOB?", "a": "Yes. Sophiie syncs seamlessly with Xero, MYOB and QuickBooks, automatically pushing invoices and payment data with the correct GST codes to keep your books accurate without double entry." },
    { "q": "Can Sophiie generate a tax invoice as soon as the detail is finished?", "a": "Yes. She converts approved quotes to GST-compliant tax invoices the moment a job is marked complete and sends them by SMS or email with a payment link for faster settlement." },
    { "q": "Can Sophiie chase overdue invoices automatically?", "a": "Yes. Sophiie monitors payment status in your accounting software and sends polite, branded reminders on a schedule you set, protecting cash flow without awkward chase-up calls." },
    { "q": "How does it help with BAS and end-of-year tax time?", "a": "Income, expenses and GST stay categorised against each detailing job, and your accountant can pull a clean BAS or EOFY export straight from the Xero, MYOB or QuickBooks sync." }
  ],
  "otherTrades": []
}"""


SYSTEM_PROMPT = f"""You edit Sophiie AI trade landing-page JSON files so that every block — features, steps, FAQs — reflects the core topic implied by the slug (e.g. `accounting-software-for-*` must be about accounting; `scheduling-software-for-*` must be about scheduling).

You have exactly ONE tool: `edit(file_path, old_string, new_string)`. It performs exact string replacements. `old_string` must appear exactly once in the file. Use multiple `edit` calls if you need to change multiple regions.

HARD RULES (from the human reviewer, verbatim):

  1. "dont alter the pageTitle since it accurately reflects the real context of sophiie."
     → Preserve `pageTitle`, `heroTitle`, `heroSubtitle`, `featuresHeading` unchanged.

  2. "use write tool. must reflect the real sophiie context."
     → Sophiie is a 24/7 AI Office Manager. Keep her voice: second person, short declarative sentences,
       AU English, light on adjectives. Do NOT rename the product or change her positioning.

  3. "the features must reflect the core topic."
     → EVERY one of the 5 features must be on-topic for the slug's core domain.
       No mixing in generic AI phone answering / chatbot / messaging features on a topic-specific page.

  4. Preserve all image URLs (`img`, `heroSideImg`, `phoneSectionImg`) and all `lottie` URLs.
     Preserve the `slug` and `otherTrades` fields.

  5. Steps and FAQs must align with the same core topic as the features.

  6. FAQs always start with "Yes." + one-sentence reassurance naming integrations or capabilities.

WRITING STYLE:
  - Tone: confident, benefit-led, conversational-professional.
  - Voice: second person ("your", "you"), product personified as Sophiie (she/her).
  - Sentence shape: short, declarative, verb-first, comma-stacked service lists.
  - Credibility devices: concrete AU stats (ATO, GST, BAS, EOFY, ACMA-style figures) where they fit the topic.
  - Localisation: Australian English, AU integrations (Xero, MYOB, QuickBooks, ServiceM8, Jobber, Stripe, Square, eftpos).

FEW-SHOT EXAMPLE — the exact transformation applied for `accounting-software-for-auto-detailing.json`:

BEFORE (the file as it existed):
```json
{EXAMPLE_BEFORE}
```

AFTER (the file after on-topic rewrite — pageTitle/heroTitle/heroSubtitle preserved, all 5 features now accounting-focused, steps and FAQs aligned):
```json
{EXAMPLE_AFTER}
```

For each target file you are given, produce the same quality of transformation using one or more `edit` tool calls. When replacing the `features`, `steps`, and `faqs` arrays, it is usually cleanest to replace each array as a single `edit` call (match the entire array from `"features": [` through its closing `]`).

After you have made all edits, reply with a one-line summary of what you changed. Do not call `edit` again after that."""


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "edit",
            "description": "Replace exactly one occurrence of old_string with new_string in file_path.",
            "parameters": {
                "type": "object",
                "required": ["file_path", "old_string", "new_string"],
                "properties": {
                    "file_path": {"type": "string", "description": "Absolute path to the file to edit."},
                    "old_string": {"type": "string", "description": "Exact substring to replace (must be unique)."},
                    "new_string": {"type": "string", "description": "Replacement text."},
                },
            },
        },
    }
]


def run_edit(file_path: str, old_string: str, new_string: str) -> str:
    path = Path(file_path)
    if not path.exists():
        return f"ERROR: {file_path} does not exist"
    content = path.read_text(encoding="utf-8")
    count = content.count(old_string)
    if count == 0:
        return (
            f"ERROR: old_string not found in {file_path}. "
            "Copy the exact substring from the file content shown in the user prompt."
        )
    if count > 1:
        return (
            f"ERROR: old_string matches {count} times in {file_path}. "
            "Expand the match to include more surrounding context so it is unique."
        )
    path.write_text(content.replace(old_string, new_string, 1), encoding="utf-8")
    return f"OK: replaced 1 occurrence in {file_path}"


async def run_tool_loop(client: AsyncOpenAI, messages: list) -> None:
    for _ in range(MAX_ITERS):
        response = await client.chat.completions.create(
            model=MODEL_ID,
            messages=messages,
            tools=TOOLS,
            stream=True,
        )

        content, reasoning, tcs = "", "", {}
        async for chunk in response:
            delta = chunk.choices[0].delta
            if rc := getattr(delta, "reasoning_content", None):
                reasoning += rc
                print(rc, end="", flush=True)
            if delta.content:
                content += delta.content
                print(delta.content, end="", flush=True)
            for tc in delta.tool_calls or []:
                slot = tcs.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] = tc.function.name
                if tc.function and tc.function.arguments:
                    slot["args"] += tc.function.arguments
        print()

        tool_calls = [
            {
                "id": v["id"],
                "type": "function",
                "function": {"name": v["name"] or "edit", "arguments": v["args"]},
            }
            for _, v in sorted(tcs.items())
        ]

        messages.append(
            {
                "role": "assistant",
                "content": content,
                "reasoning_content": reasoning,
                "tool_calls": tool_calls or None,
            }
        )

        if not tool_calls:
            return

        for tc in tool_calls:
            try:
                args = json.loads(tc["function"]["arguments"])
            except json.JSONDecodeError as e:
                result = f"ERROR: could not parse tool arguments as JSON: {e}"
            else:
                if tc["function"]["name"] != "edit":
                    result = f"ERROR: unknown tool {tc['function']['name']}"
                else:
                    result = run_edit(**args)
            short_args = {k: (v if k != "old_string" and k != "new_string" else f"<{len(v)} chars>") for k, v in args.items()} if isinstance(locals().get("args"), dict) else {}
            print(f"[edit] {short_args}")
            print(f"[ out] {result}")
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

    print("  (hit MAX_ITERS without terminating)")


async def process_file(client: AsyncOpenAI, file_path: Path, dry_run: bool = False) -> None:
    raw = file_path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"  SKIP (invalid JSON): {e}")
        return

    slug = data.get("slug", file_path.stem)
    page_title = data.get("pageTitle", "")

    user_prompt = f"""Target file: {file_path}
Slug: {slug}
PageTitle (do NOT alter): {page_title}

Core topic to enforce across features, steps, and FAQs: the slug above
(e.g. `{slug}` → every feature, step and FAQ must map to this topic).

Current file content:

```json
{raw}
```

Now make the file on-topic using `edit` tool calls. Remember: preserve pageTitle/heroTitle/heroSubtitle/featuresHeading/images/lottie/slug; every one of the 5 features must reflect the core topic; steps and FAQs must align; FAQs start with "Yes."."""

    if dry_run:
        print(f"  DRY RUN — would prompt Kimi with slug={slug}")
        return

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    await run_tool_loop(client, messages)


async def main_async(args: argparse.Namespace) -> None:
    directory = Path(args.dir).expanduser().resolve()
    if not directory.is_dir():
        print(f"ERROR: --dir not found: {directory}", file=sys.stderr)
        sys.exit(1)

    files = sorted(directory.glob(args.pattern))
    if args.start_from:
        files = [f for f in files if f.name >= args.start_from]
    if args.limit:
        files = files[: args.limit]

    if not files:
        print(f"No files matched {args.pattern} in {directory}")
        return

    print(f"Processing {len(files)} file(s) with {MODEL_ID}")
    client = AsyncOpenAI(api_key=MOONSHOT_API_KEY, base_url=MOONSHOT_BASE_URL)

    for i, file_path in enumerate(files, 1):
        print(f"\n[{i}/{len(files)}] {file_path.name}")
        try:
            await process_file(client, file_path, dry_run=args.dry_run)
        except Exception as e:
            print(f"  ERROR: {type(e).__name__}: {e}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rewrite trade JSON files with Kimi K2.5 (Moonshot direct) so every block reflects the slug's core topic.",
    )
    parser.add_argument("--dir", required=True, help="Directory containing trade JSON files.")
    parser.add_argument("--pattern", default="*.json", help="Glob pattern within --dir. Default: *.json")
    parser.add_argument("--limit", type=int, default=None, help="Process only the first N matching files.")
    parser.add_argument("--start-from", default=None, help="Skip files alphabetically before this filename (for resuming).")
    parser.add_argument("--dry-run", action="store_true", help="List files without calling Kimi.")
    return parser.parse_args(argv)


def main() -> None:
    if len(sys.argv) == 1:
        parse_args(["--help"])
        return
    args = parse_args(sys.argv[1:])
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
