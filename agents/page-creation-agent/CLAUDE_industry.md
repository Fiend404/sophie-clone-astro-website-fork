Industry landing page JSON schema

Purpose: top-of-funnel landing page for a whole trade industry (Plumbing,
HVAC, Pest Control, etc.). Sits ABOVE the 191+ sub-service pages in the
information architecture. Visitors who search a generic industry term land
here, read a high-level Sophiie pitch, then click through to a specific
sub-service page.

Data source: /Users/jasper/Desktop/sophie/website/src/data/industry-landing/{slug}.json
Route: /Users/jasper/Desktop/sophie/website/src/pages/industry/[slug].astro
Rendered URL: /industry/{slug}

Schema (strict)

```json
{
  "slug": "plumbing",
  "industryLabel": "Plumbing",
  "pageTitle": "AI Office Manager for Plumbing Businesses | Sophiie AI",
  "metaDescription": "Sophiie is the AI office manager built for plumbing companies — answer calls 24/7, dispatch emergency jobs, send quotes and invoices, and keep every customer message in one place.",
  "heroTitle": "AI Office Manager for Plumbing Businesses",
  "heroSubtitle": "24/7 AI receptionist, scheduling, dispatch and billing for plumbers",
  "heroImg": "https://sophie-trade-images.b-cdn.net/plumbers/trade-banner.jpg",
  "introHeading": "Why plumbing businesses run on Sophiie",
  "introBody": "Plumbers lose jobs every time a call rings out after hours. Sophiie answers every call 24/7, qualifies emergency leaks from standard bookings, and drops the job into your calendar before the customer hangs up. From one-person shops to multi-crew operations, she keeps the phones, scheduling and paperwork moving while your technicians are on the tools.",
  "painPoints": [
    {
      "title": "Missed after-hours calls",
      "desc": "One in three plumbing enquiries happens outside business hours. Every unanswered call is a customer phoning the next plumber on Google.",
      "icon": "phone-missed"
    },
    {
      "title": "Emergency vs standard triage",
      "desc": "Burst pipes need a truck in 30 minutes. Leaky taps can wait until Thursday. A junior answering calls can't always tell the difference.",
      "icon": "alert-circle"
    },
    {
      "title": "Paperwork eats evenings",
      "desc": "Quotes, invoices, job notes and compliance forms mean plumbers spend hours every week on admin instead of billable work.",
      "icon": "document"
    },
    {
      "title": "Customer follow-up slips",
      "desc": "The lead who called last Tuesday gets forgotten unless someone remembers to chase them. Sophiie does the chasing.",
      "icon": "message"
    }
  ],
  "benefits": [
    {
      "title": "Never miss an emergency",
      "desc": "Burst-pipe calls get flagged and dispatched immediately, day or night.",
      "icon": "check-24-7"
    },
    {
      "title": "Jobs booked while you work",
      "desc": "Sophiie checks crew availability and books directly into your calendar.",
      "icon": "calendar"
    },
    {
      "title": "Automatic quotes and invoices",
      "desc": "Quotes go out the same day; invoices hit Xero the moment the job closes.",
      "icon": "receipt"
    },
    {
      "title": "Every customer interaction on record",
      "desc": "Every call, SMS and email threaded to the job — no more he-said-she-said.",
      "icon": "archive"
    }
  ],
  "stats": [
    { "value": "32%", "label": "fewer missed appointments with SMS reminders" },
    { "value": "24/7", "label": "call coverage without hiring a night receptionist" },
    { "value": "<3 min", "label": "average response to after-hours enquiries" }
  ],
  "faqs": [
    {
      "q": "Does Sophiie integrate with ServiceM8 and Xero?",
      "a": "Yes. Two-way sync with ServiceM8, AroFlo, Tradify, Simpro and Xero keeps jobs, invoices and customer records in step with your existing stack."
    },
    {
      "q": "Can Sophiie tell an emergency from a standard job?",
      "a": "Sophiie is trained on your intake script and triages calls — burst pipes, gas leaks and hot-water failures are escalated immediately; bookable work is slotted into the next available crew opening."
    },
    {
      "q": "What happens if a customer demands a human?",
      "a": "Sophiie transfers to a nominated technician or logs a priority callback request with full call context, so nothing is lost in handover."
    },
    {
      "q": "How fast can we be live?",
      "a": "Most plumbing businesses go live within 48 hours — we import your services, pricing and service regions, connect your calendar, and port your number or forward the existing line."
    },
    {
      "q": "Is my data safe?",
      "a": "Calls, transcripts and customer records are encrypted at rest and in transit. Data residency can be pinned to AU."
    }
  ],
  "ctaTitle": "Ready to stop losing plumbing jobs to voicemail?",
  "ctaBody": "Get Sophiie answering your phones, dispatching your crews and closing the loop on every customer — book a free demo and see her handle a live plumbing call.",
  "featuredSubServices": [
    "ai-for-plumbers",
    "plumber-software",
    "crm-for-plumbers",
    "plumber-estimating-software",
    "plumber-invoicing",
    "dispatch-software-for-plumbers",
    "after-hours-plumber",
    "job-management-software-for-plumbers",
    "lead-generation-for-plumbers"
  ]
}
```

Hard constraints

- slug: lowercase, hyphen-separated, matches the industry key
  (e.g. "plumbing", "pest-control", "mold-water-damage"). NO slashes.
- industryLabel: human-readable form ("Plumbing", "Pest Control").
- painPoints: exactly 4 items (4-column grid — 5 breaks the UI).
  Each has title (2-5 words), desc (30-50 words), icon (keyword only).
- benefits: exactly 4 items (4-column grid — 5 breaks the UI). Same shape as painPoints.
- stats: exactly 3 items. value is short (e.g. "32%", "24/7", "<3 min");
  label is one sentence (≤10 words).
- faqs: 5-6 items. Questions industry-specific, not generic Sophiie boilerplate.
- featuredSubServices: 6-9 slugs. Each slug MUST exist in the list of
  sub-service slugs for this industry (provided in the user prompt).
  No slugs from other industries.
- heroImg, icon strings: keep as provided placeholders if real URLs
  unknown — post-processing wires them up.
- metaDescription: 140-160 chars. Must mention the industry by name and
  name at least one concrete capability (calls / scheduling / invoicing).
- Body copy must reference the industry explicitly ("plumbing", "HVAC",
  "lawn care", etc.) — no generic "service business" filler.
- No emojis. No markdown. No `$ARGUMENTS` placeholders left in output.
- Return ONLY the JSON object. No commentary, no fences.
