Trade page JSON schema — core-topic first

Purpose
- Long-tail SEO page for a SPECIFIC software / service topic applied to a SPECIFIC trade.
  The slug encodes both: {industry}-{topic} or {topic}-for-{industry}.
  Example: "pest-control-accounting-software" => industry=pest control, topic=accounting software.
- Every field on the page must be about the CORE TOPIC applied to the TRADE.
- Do NOT default to a phone / scheduling / field-mgmt / messaging / chatbot skeleton.

Data source
- JSON at /Users/jasper/Desktop/sophie/website/src/data/trades/{slug}.json
- Route   /Users/jasper/Desktop/sophie/website/src/pages/industries-why-sophiies/[slug].astro
- URL     /industries-why-sophiies/{slug}

JSON shape (ABSTRACT skeleton — do not copy placeholder text)

```json
{
  "slug": "<same as filename, no slashes>",
  "pageTitle": "<Topic Phrase Title-Cased> for <Trade> | 24/7 AI Office Manager | Sophiie AI",
  "metaDescription": "<140-160 chars. MUST include the topic phrase AND the trade. Lead with the on-topic outcome the page delivers — not a generic Sophiie pitch.>",
  "heroTitle": "<Topic phrase, title-cased, applied to the trade.>",
  "heroSubtitle": "<One short line framing the topic outcome for this trade.>",
  "featuresHeading": "Why choose <topic phrase> for <trade>?",
  "heroSideImg": "https://sophie-trade-images.b-cdn.net/<industry-slug>/trade-banner.jpg",
  "phoneSectionImg": "https://sophie-trade-images.b-cdn.net/<industry-slug>/sec-image.jpg",
  "features": [
    { "title": "<Angle 1 of the CORE TOPIC>", "desc": "<60-90 words, topic-specific>", "img": "<trade img URL>" },
    { "title": "<Angle 2 of the CORE TOPIC>", "desc": "<60-90 words, topic-specific>", "img": "<trade img URL>" },
    { "title": "<Angle 3 of the CORE TOPIC>", "desc": "<60-90 words, topic-specific>", "img": "<trade img URL>" },
    { "title": "<Angle 4 of the CORE TOPIC>", "desc": "<60-90 words, topic-specific>", "img": "<trade img URL>" },
    { "title": "<Angle 5 of the CORE TOPIC>", "desc": "<60-90 words, topic-specific>", "img": "<trade img URL>" }
  ],
  "steps": [
    { "num": "01", "title": "Train Sophiie", "desc": "<What the owner configures SPECIFIC TO THE TOPIC — pricing books for an invoicing page, zone rules for a routing page, takeoff libraries for an estimating page, etc.>", "lottie": "<URL>" },
    { "num": "02", "title": "Connect Your Tools", "desc": "<Integrations SPECIFIC TO THE TOPIC — Xero/MYOB for accounting, mapping tools for routing, HubSpot for CRM, etc.>", "lottie": "<URL>" },
    { "num": "03", "title": "<Topic-aligned action verb>", "desc": "<The action that turns the tool on for this topic — e.g. forward your phones for receptionist pages; import your price list for estimating pages; sync your customer DB for CRM pages>", "lottie": "<URL>" },
    { "num": "04", "title": "Automate Your Workflow", "desc": "<The automated outcome for THIS TOPIC — not a generic bookings/quotes/invoices sentence>", "lottie": "<URL>" }
  ],
  "faqs": [
    { "q": "<FAQ about the CORE TOPIC, named>", "a": "..." },
    { "q": "<FAQ about a concrete TOPIC integration or edge-case>", "a": "..." },
    { "q": "<FAQ about how the TOPIC scales for small vs multi-crew teams>", "a": "..." },
    { "q": "<FAQ tying the TOPIC back to a daily pain point in the trade>", "a": "..." }
  ],
  "otherTrades": []
}
```

Hard constraints
- slug: lowercase, hyphen-separated. NO slashes.
- features: exactly 5 items. Each desc 60-90 words.
- steps: exactly 4 items. step.num is a zero-padded string ("01".."04").
- faqs: exactly 4 items.
- otherTrades: ALWAYS [] (internal linking runs in a post-pass).

CORE-TOPIC RULES (non-negotiable)

1. Every feature, step and FAQ must be about the slug's CORE TOPIC applied to the TRADE.
   - If the slug is "pest-control-accounting-software", every feature is an ACCOUNTING angle
     (invoicing, GST, Xero, recurring billing, payment reminders, reconciliation, BAS).
   - If the slug is "lawn-care-routing-software", every feature is a ROUTING angle
     (multi-stop optimisation, clustering, re-routing, navigation handoff, fuel analytics).
   - If the slug is "hvac-load-calculation-software", every feature is a LOAD-CALCULATION angle
     (Manual-J, BTU sizing, duct sizing, code compliance, stamped PDFs).

2. Feature titles must name the topic angle, not a generic Sophiie product line.
   - BAD (filler): "AI Phone Answering for Pest Control"
   - GOOD:         "Automated Invoice Generation on Job Completion"
   - BAD (filler): "Field Management Software for HVAC Companies"
   - GOOD:         "Room-by-Room Manual-J Heat Load Calculator"
   - BAD (filler): "AI Messaging for Lawn Care Business"
   - GOOD:         "Fuel-Optimised Daily Route Sheets"
   - BAD (filler): "AI Website Chatbot for Painting Companies"
   - GOOD:         "One-Click Estimate-to-Invoice Conversion"

3. Forbidden filler features (unless the CORE TOPIC actually is that product):
   - "AI Phone Answering"            (only allowed on answering-receptionist pages)
   - "AI Website Chatbot"            (only allowed on chatbot-messaging pages)
   - "AI Messaging"                  (only allowed on chatbot-messaging pages)
   - "AI Field Management"           (only allowed on field-service-management pages)
   - Any feature whose title is just "Smart Scheduling" (only allowed on scheduling-dispatch pages)
   The user prompt will list the forbidden-filler set for THIS slug.

4. Sophiie framing.
   - Sophiie is the AI engine that powers the topic — DO say "Sophiie generates invoices the
     moment a job closes", "Sophiie clusters your stops by suburb", "Sophiie runs the Manual-J
     calculation from the site survey".
   - DO NOT shoehorn a generic "Sophiie answers your phone 24/7" into a page whose topic is
     invoicing, routing, takeoffs, CRM, inventory, etc.

5. Australian English, GST, ATO, Xero/MYOB/QuickBooks. No em-dashes in place of periods.
   Statistics (32% SMS reminders, 61% app calling, ATO electronic records) may appear at most
   ONCE per page, and only when they support the topic at hand.

6. pageTitle must contain the topic phrase AND the trade. metaDescription same.

7. heroSideImg / phoneSectionImg paths:
   https://sophie-trade-images.b-cdn.net/<industry-slug>/trade-banner.jpg
   https://sophie-trade-images.b-cdn.net/<industry-slug>/sec-image.jpg
   where <industry-slug> matches the industry key in the user prompt.

8. Feature img URLs follow the pattern:
   https://sophie-trade-images.b-cdn.net/<industry-slug>/content-5.jpg
   https://sophie-trade-images.b-cdn.net/<industry-slug>/content-3.jpg
   https://sophie-trade-images.b-cdn.net/<industry-slug>/ai-office.jpg
   https://sophie-trade-images.b-cdn.net/<industry-slug>/ai-msg.jpg
   https://sophie-trade-images.b-cdn.net/<industry-slug>/improve-customer.jpg
   (Use these exact filenames, one per feature slot, in order.)

9. Step lottie URLs (unchanged — 4 fixed URLs in step order):
   01: https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1ef53a94fab750c43fb75_ele-anim-1.json
   02: https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f026c410d388038f8318_ele-anim-2.json
   03: https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f06ff9da6bd30333a269_ele-anim-3.json
   04: https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f09fed7bfca785fc8da9_ele-anim-4.json

10. Return ONLY the JSON object. No markdown fences. No commentary. No trailing prose.
