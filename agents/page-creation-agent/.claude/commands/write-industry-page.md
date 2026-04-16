---
user-invocable: true
disable-model-invocation: false
allowed-tools: Bash, Write
argument-hint: <industry-slug>
---

!`uv run python3 inspect_industry.py --industry $ARGUMENTS`

Write `/Users/jasper/Desktop/sophie/website/src/data/industry-landing/{slug}.json` using the industry cluster above and the schema in `CLAUDE_industry.md`.

Rules:
- `slug` must equal the `slug` from the cluster.
- `industryLabel` must equal the `industryLabel` from the cluster.
- Every entry in `featuredSubServices` MUST be a verbatim string from
  `allowed_sub_service_slugs`. Pick 6-9 that best represent the industry's
  top-of-funnel intent (answer, schedule, CRM, invoice, estimate, marketing).
- Body copy must reference the industry by name throughout.
