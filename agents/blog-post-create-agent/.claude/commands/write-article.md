---
user-invocable: true
disable-model-invocation: false
---

Write a full SEO blog article for the Sophiie website.

Input: $ARGUMENTS (plan filename from plans/ directory).

Pipeline:

1. Read plans/$ARGUMENTS for title and slug.
2. Run keyword research: uv run --with websockets python3 ahrefs_export.py "{core topic from title}". Read the exported CSV from ~/Downloads/.
3. Read /Users/jasper/Desktop/sophie/website/SOPHIIE_SEO_SYSTEM_PROMPT.md for Sophiie business context.
4. Read free-invoice-templates-contractors.md for article style, structure, and formatting reference.
5. Map each keyword (volume 100+) to an H2 header. Show mapping table to user.
6. Write the full article to draft/$ARGUMENTS following the template style exactly.
