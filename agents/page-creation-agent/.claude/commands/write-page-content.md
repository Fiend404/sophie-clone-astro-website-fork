---
user-invocable: true
disable-model-invocation: false
allowed-tools: Bash, Write
argument-hint: <slug>
---

!`uv run python3 classify_core_topic.py --slug $ARGUMENTS`

Write the JSON file `/Users/jasper/Desktop/sophie/website/src/data/trades/$ARGUMENTS.json`
using the classifier output above plus the schema in `CLAUDE.md`.

Rules for THIS page

- The `slug` field must equal `$ARGUMENTS`.
- The `pageTitle`, `heroTitle` and `metaDescription` must contain the topic phrase and the trade.
- Every one of the 5 `features` must be a different angle of the CORE TOPIC
  (see `aspects` in the classifier output). Use the `feature_slots` list as
  your 5 slots — do NOT invent a 6th filler feature and do NOT collapse two slots.
- Do NOT use any feature title listed in `forbidden_fillers`. If the classifier
  returns a forbidden filler, it is OUT-OF-SCOPE for this page and must not appear.
- `heroSideImg` and `phoneSectionImg` must use the `industry_slug` from the classifier:
  https://sophie-trade-images.b-cdn.net/{industry_slug}/trade-banner.jpg
  https://sophie-trade-images.b-cdn.net/{industry_slug}/sec-image.jpg
- Feature img URLs must follow the same `{industry_slug}/{filename}` pattern with the
  filenames listed in `CLAUDE.md` in the same order (content-5, content-3, ai-office,
  ai-msg, improve-customer).
- FAQs must be about the CORE TOPIC — integrations, edge-cases, or a daily pain point that
  the topic solves. Do NOT fall back to generic "does this integrate with Xero" boilerplate
  unless the core topic is accounting / invoicing.
- `otherTrades` must be `[]`.
