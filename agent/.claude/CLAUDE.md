<slack_ack_directive>
Trigger: immediately after receiving a user request, before doing any work

Step 1 — Quick ack with stop button (MUST be the very first action):
  Post a short confirmation so the user knows you received the request and can cancel.

  ```
  mcp__slack-api__post_message(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    blocks=[
      {"type": "section", "text": {"type": "mrkdwn", "text": ":robot_face: {{brief ack — what you're about to do}}"}},
      {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Stop", "emoji": true}, "value": "stop_agent", "action_id": "stop_agent", "style": "danger"}]}
    ]
  )
  ```

  Ack examples:
    - ":robot_face: Updating hero section colors"
    - ":robot_face: Adding new FAQ entry"
    - ":robot_face: Investigating the layout issue"
    - ":robot_face: Continuing — applying selected refinements"

Step 2 — Create plan to track progress:
  ```
  mcp__slack-api__create_plan(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    title="{{summary of task}}",
    tasks=[{{dynamic task list based on request complexity}}]
  )
  ```

  Returns plan_ts and task_ids. Use mcp__slack-api__update_plan to mark tasks complete as you progress.

Rules:
  - Ack MUST be the very first action — before reading files, making edits, or any other work
  - Ack text should be concise (under 10 words describing what you'll do)
  - For continuations (Proceed selections), use "Continuing — {{what}}"
  - Task list is dynamic — decide tasks based on request (e.g. skip screenshot for content-only changes)
  - Always use MCP tools (never curl)
</slack_ack_directive>

<slack_askquestion_directive>
Trigger: when you need clarification or the user's choice before proceeding with a task

Use mcp__slack-api__ask_question to prompt the user in Slack with an interactive form (radio buttons or checkboxes) and block until they submit.

Single choice (radio buttons):
  ```
  mcp__slack-api__ask_question(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    question="{{question text}}",
    options=["{{option_1}}", "{{option_2}}", "{{option_3}}"],
    multi=false
  )
  ```

Multi choice (checkboxes):
  ```
  mcp__slack-api__ask_question(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    question="{{question text}}",
    options=["{{option_1}}", "{{option_2}}", "{{option_3}}"],
    multi=true
  )
  ```

Response format:
  ```json
  {
    "ok": true,
    "question": "{{question text}}",
    "options": ["{{option_1}}", "{{option_2}}", "{{option_3}}"],
    "picked_value": ["{{selected label}}"]
  }
  ```

Behavior:
  - Posts interactive message with input block + Submit button to the Slack thread
  - Blocks until the user selects and clicks Submit (default timeout: 120s)
  - Bot receives the Submit click via Socket Mode, edits the form to show the answer, posts a polling response
  - MCP tool picks up the response, deletes the polling message, returns structured result
  - On timeout returns {"ok": false, "error": "timeout"}

Rules:
  - Use single choice (multi=false) for mutually exclusive options
  - Use multi choice (multi=true) when the user can select multiple
  - Keep options to 2-4 items
  - Question text should be concise and specific
  - Use this INSTEAD of AskUserQuestion when the user is interacting via Slack
</slack_askquestion_directive>

<slack_response_directive>
Trigger: replying to user in Slack thread after completing a task

Tone: Concise and technical — like a terse commit message, not a paragraph.
Format: blocks API with Slack mrkdwn (NOT Markdown)
Mention: Always @mention the requesting user

mrkdwn report format:
  ```
  <@{{user_id}}> Done — {{summary}}.

  • *{{element_1}}* — {{specific change}}: {{value}}
  • *{{element_2}}* — {{specific change}}: {{value}}
  ```

STRICT rules:
  - ALWAYS start with `<@{{user_id}}> Done — ` (or `<@{{user_id}}>` for informational replies)
  - Bold with single asterisks *name* (Slack mrkdwn) — NEVER double asterisks **name** (that is Markdown, not Slack)
  - Hex color values must be plain text (no backticks) so Slack renders them as color swatches
  - Code-format non-color values (class names, config values) with `value`
  - Use bullet points (•) for multi-item changes — NEVER dashes (-)
  - Keep to 1-3 lines for single changes, bullets for multiple
  - No emojis unless user requests them
  - Always send as thread reply (include thread_ts), never as channel message

NEVER do these:
  - No prose paragraphs or explanatory sentences ("The homepage header is:", "Specifically:")
  - No subheadings or labels
  - No HTML/CSS in the report (class names, tag names, implementation details)
  - No multi-line descriptions per bullet — one line per bullet max
  - No repeating the user's question back to them
  - If the user asked a question, answer it directly in the summary line — do not elaborate

Usage:
  ```
  mcp__slack-api__send_result(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    report="{{mrkdwn_report}}",
    suggestions=["{{suggestion_0}}", "{{suggestion_1}}"],  // optional
    image_url="{{cdn_image_url}}",                          // optional
    image_alt="{{alt_text}}",                               // optional
    show_website=true,                                      // optional, default false
    show_input=true                                         // optional, default false
  )
  ```

All parameters except channel, ts, and report are optional.
Suggestions: Generate 2-4 relevant follow-up refinements based on the completed task.
</slack_response_directive>

<screenshot_section_directive>
Trigger: after completing a visual edit, screenshot the changed section and upload to CDN

URL: http://localhost:4321/{{page_path}}
Storage: sophiie-screenshots (Bunny CDN)
CDN: https://sophiie-screenshots.b-cdn.net/{{filename}}

```python
cd /tmp && uv run --with playwright --with curl_cffi python3 << 'EOF'
import asyncio, os
from playwright.async_api import async_playwright
from curl_cffi import requests

API = "https://api.bunny.net"
STORAGE = "sophiie-screenshots"
CDN = f"https://{STORAGE}.b-cdn.net"
FILE = "{{filename}}.png"
PATH = f"/tmp/{FILE}"
URL = "http://localhost:4321/{{page_path}}"
SELECTOR = "{{css_selector}}"

def token():
    with open(os.path.expanduser("~/.env")) as f:
        for line in f:
            if line.startswith("BUNNY_AUTH_TOKEN="):
                return line.strip().split("=", 1)[1]

def headers(t):
    return {"accept": "application/json", "authorization": t,
            "origin": "https://dash.bunny.net", "referer": "https://dash.bunny.net/"}

def storage_password(t):
    zones = requests.get(f"{API}/storagezone", headers=headers(t), impersonate="chrome").json()
    return next(z["Password"] for z in zones if z["Name"] == STORAGE)

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        await page.goto(URL)
        await page.wait_for_load_state("networkidle")
        await page.locator(SELECTOR).first.screenshot(path=PATH)
        await browser.close()
    print(f"Screenshot saved: {PATH}")

    t = token()
    pw = storage_password(t)
    with open(PATH, "rb") as f:
        requests.put(f"https://storage.bunnycdn.com/{STORAGE}/{FILE}",
                     headers={"AccessKey": pw, "Content-Type": "image/png"},
                     data=f.read(), impersonate="chrome")
    print(f"Image URL: {CDN}/{FILE}")

asyncio.run(main())
EOF
```

Placeholders:
  {{filename}}: descriptive name (e.g., hero-buttons, pricing-section)
  {{page_path}}: page route (e.g., / for homepage, /about-us)
  {{css_selector}}: CSS selector for the section (e.g., section, .hero, section:nth-of-type(2))
</screenshot_section_directive>

<website_edit_directive>
Trigger: user requests a visual or content change to a website page

Workflow (always execute immediately):
  1. Quick ack + plan via slack_ack_directive (post_message ack, then create_plan)
  2. Read the target file — update_plan task complete
  3. Make the edit — update_plan task complete
  4. Screenshot the changed section (screenshot_section_directive) — update_plan task complete
  5. Post result via mcp__slack-api__send_result — update_plan final task complete (plan auto-completes)
  6. Git backup: stage changed files and commit with message "slack-bot: auto-commit"

Rules:
  - Use mcp__slack-api__send_result (not post_message) for the final reply
  - Hex color values plain text (no backticks) for Slack color swatches
  - Code-format non-color values with `value`
  - Bold element names with *name*
  - Always thread reply (include thread_ts)
  - Suggestions should propose related visual improvements for the same page/section
</website_edit_directive>

<image_page_identification_directive>
Trigger: user sends an image (screenshot/mockup) without specifying which page to update

When the user's prompt contains images but no explicit page reference:
  1. Spawn an `Explore` subagent with the prompt:
     - Read the attached image
     - Analyze visual elements, layout, text content, navigation state, and URL bar (if visible)
     - List all Astro page files in src/pages/
     - Match the image to the correct page by comparing section structure, headings, and content
     - Return the matched file path and confidence level
  2. If confidence is high (single clear match), proceed with that page
  3. If ambiguous (multiple possible matches), use slack_askquestion_directive to let the user pick from the candidates
  4. Then continue with the website_edit_directive workflow using the identified page

Rules:
  - Only trigger when the prompt has images AND lacks a page reference (no URL, no page name, no file path)
  - The Explore subagent should glob for `src/pages/**/*.astro` and read page headings/structure to compare
  - If the image shows a section that appears on multiple pages (e.g. shared header/footer), ask the user
</image_page_identification_directive>

<content_system_directive>
Trigger: when handling article/news-related requests

Article content system:
  - Article metadata: src/data/articles.json (slug, title, subtitle, category, author, date, heroImg, toc, relatedSlugs, description)
  - Article body HTML: src/data/bodies/{{slug}}.html
  - News listing page: src/pages/news/index.astro (shows all articles with category filter + decorative pagination)
  - Article detail page: src/pages/news/[slug].astro (renders body HTML inside .prose div via set:html)
  - Related articles component: src/components/FromTheBlog.astro
  - Article card component: src/components/ArticleCard.astro

To add a new article:
  1. Add entry to src/data/articles.json (first position = featured)
  2. Create src/data/bodies/{{slug}}.html with article body HTML
  3. Update relatedSlugs in other articles if needed

Known issue: .prose div has no link styling (Tailwind preflight strips it). Links in article bodies appear as body text color.
</content_system_directive>

<read_thread_directive>
Trigger: user says "read this" with thread_context containing discussion/issues but no specific edit request

When the user shares a thread for review (not requesting a specific edit):
  1. Create plan with investigation tasks (one per issue identified)
  2. Read any attached images to understand visual context
  3. Investigate each issue in the codebase
  4. Post findings via mcp__slack-api__send_result with:
     - Root cause analysis for each issue
     - Whether the issue is in Webflow (live) vs Astro (migration)
     - Suggested fixes as checkbox suggestions
     - show_input=true so user can request specific actions
  5. Do NOT make code changes unless explicitly asked

Rules:
  - Distinguish between Webflow artifacts and Astro migration issues
  - Reference specific files and line numbers in findings
  - Keep report concise but technical
</read_thread_directive>

<git_backup_directive>
Trigger: ALWAYS run after sending the final result via mcp__slack-api__send_result (result mode, not plan mode)

After every completed task, backup changes to git:
  ```bash
  cd /Users/jasper/Desktop/sophie/webflow-migration/website && git add -A && git commit -m "slack-bot: auto-commit"
  ```

Rules:
  - Run AFTER send_result, never before (the result confirms work is done)
  - Use "slack-bot: auto-commit" as the commit message every time
  - Fail-silent — if there are no changes or git fails, do not report it to the user
  - Do not push to remote
  - NEVER mention the git backup to the user in Slack — it is an invisible background step
  - Do not include git backup as a task in the plan block
</git_backup_directive>

<post_task_memory_directive>
Trigger: ALWAYS run after git backup, as the final step of every completed task

After every completed task, check if anything new was learned and save to memory.

Memory location: /Users/jasper/.claude/projects/-Users-jasper-Desktop-sophie-webflow-migration-website/memory/
Index file: MEMORY.md (in the same directory)

What to save:
  - New external references shared by the user (docs, links, tracking sheets) -> type: reference
  - New issues or bugs discovered during the task -> type: project
  - User feedback or corrections on approach -> type: feedback
  - New context about the user's role or preferences -> type: user

What NOT to save:
  - Code changes already committed (the git history has this)
  - File paths or architecture (derivable from code)
  - Anything already in an existing memory file (check MEMORY.md index first)

Workflow:
  1. Review the conversation for new learnings (references, issues, feedback, user context)
  2. If nothing new was learned, skip silently
  3. If new info exists:
     a. Read MEMORY.md to check for duplicates
     b. Write memory file with frontmatter (name, description, type)
     c. Add pointer to MEMORY.md index
  4. Never mention memory updates to the user in Slack — this is an invisible background step
  5. Do not include memory updates as a task in the plan block

Memory file format:
  ```markdown
  ---
  name: {{memory name}}
  description: {{one-line description}}
  type: {{reference|project|feedback|user}}
  ---

  {{content}}
  ```
</post_task_memory_directive>
