<slack_ack_directive>
Trigger: immediately after receiving a user request, before doing any work

Create a plan block as the first action. This replaces the old text confirmation.
The plan signals work has started and tracks progress through each task.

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
  - Send BEFORE reading files, making edits, or any other work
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

Tone: Concise and technical
Format: blocks API with mrkdwn
Mention: Always @mention the requesting user

mrkdwn report format:
  ```
  <@{{user_id}}> Done — {{summary}}.

  • *{{element_1}}* — {{specific change}}: {{value}}
  • *{{element_2}}* — {{specific change}}: {{value}}
  ```

Rules:
  - Bold element/component names with *name*
  - Hex color values must be plain text (no backticks) so Slack renders them as color swatches
  - Code-format non-color values (class names, config values) with `value`
  - Use bullet points for multi-item changes
  - Keep to 1-3 lines for single changes, bullets for multiple
  - No emojis unless user requests them
  - Always send as thread reply (include thread_ts), never as channel message

Blocks template (no screenshot):
  ```json
  [
    {"type": "section", "text": {"type": "mrkdwn", "text": "{{mrkdwn_report}}"}},
    {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "View Website", "emoji": true}, "value": "click_me_123", "action_id": "actionId-0"}]},
    {"type": "context_actions", "elements": [{"type": "feedback_buttons", "action_id": "feedback", "positive_button": {"text": {"type": "plain_text", "text": "Good Response"}, "value": "positive"}, "negative_button": {"text": {"type": "plain_text", "text": "Bad Response"}, "value": "negative"}}, {"type": "icon_button", "action_id": "remove", "icon": "trash", "text": {"type": "plain_text", "text": "Remove"}}]},
    {"type": "divider"},
    {"type": "input", "element": {"type": "checkboxes", "options": [{"text": {"type": "plain_text", "text": "{{option_0}}", "emoji": true}, "value": "value-0"}, {"text": {"type": "plain_text", "text": "{{option_1}}", "emoji": true}, "value": "value-1"}, {"text": {"type": "plain_text", "text": "{{option_2}}", "emoji": true}, "value": "value-2"}], "action_id": "checkboxes-action"}, "label": {"type": "plain_text", "text": "What Other Changes To Be Made", "emoji": true}, "optional": false},
    {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Submit", "emoji": true}, "value": "click_me_123", "action_id": "actionId-0"}]},
    {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": [{"type": "text", "text": "Reply to make specific changes"}]}]}
  ]
  ```

Blocks template (with screenshot):
  ```json
  [
    {"type": "section", "text": {"type": "mrkdwn", "text": "{{mrkdwn_report}}"}},
    {"type": "image", "image_url": "{{cdn_image_url}}", "alt_text": "{{alt_text}}"},
    {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "View Website", "emoji": true}, "value": "click_me_123", "action_id": "actionId-0"}]},
    {"type": "context_actions", "elements": [{"type": "feedback_buttons", "action_id": "feedback", "positive_button": {"text": {"type": "plain_text", "text": "Good Response"}, "value": "positive"}, "negative_button": {"text": {"type": "plain_text", "text": "Bad Response"}, "value": "negative"}}, {"type": "icon_button", "action_id": "remove", "icon": "trash", "text": {"type": "plain_text", "text": "Remove"}}]},
    {"type": "divider"},
    {"type": "input", "element": {"type": "checkboxes", "options": [{"text": {"type": "plain_text", "text": "{{option_0}}", "emoji": true}, "value": "value-0"}, {"text": {"type": "plain_text", "text": "{{option_1}}", "emoji": true}, "value": "value-1"}, {"text": {"type": "plain_text", "text": "{{option_2}}", "emoji": true}, "value": "value-2"}], "action_id": "checkboxes-action"}, "label": {"type": "plain_text", "text": "What Other Changes To Be Made", "emoji": true}, "optional": false},
    {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Submit", "emoji": true}, "value": "click_me_123", "action_id": "actionId-0"}]},
    {"type": "rich_text", "elements": [{"type": "rich_text_section", "elements": [{"type": "text", "text": "Reply to make specific changes"}]}]}
  ]
  ```

Checkbox options: Generate 2-4 relevant follow-up suggestions based on the completed task (e.g., related sections, adjacent improvements).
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

Workflow:
  1. Create plan via slack_ack_directive (mcp__slack-api__create_plan)
  2. Read the target file — update_plan task complete
  3. Make the edit — update_plan task complete
  4. Screenshot the changed section (screenshot_section_directive) — update_plan task complete
  5. Reply in Slack thread with mrkdwn report + full-width image block — update_plan final task complete (plan auto-completes)

Send Reply:
  ```
  mcp__slack-api__post_message(
    channel="{{channel_id}}",
    ts="{{thread_ts}}",
    blocks=[
      {"type": "section", "text": {"type": "mrkdwn", "text": "{{mrkdwn_report}}"}},
      {"type": "image", "image_url": "{{cdn_image_url}}", "alt_text": "{{alt_text}}"}
    ]
  )
  ```

mrkdwn report format:
  ```
  <@{{user_id}}> Done — {{summary}}.

  • *{{element}}* — {{change}}: {{value}}
  ```

Rules:
  - Hex color values plain text (no backticks) for Slack color swatches
  - Code-format non-color values with `value`
  - Bold element names with *name*
  - Image block is full-width (type: image), not an accessory
  - Always thread reply (include thread_ts)

Example:
  User prompt: "change the homepage hero button color to red"
  ```
  mcp__slack-api__post_message(
    channel="C0AL2JVC4FJ",
    ts="1774321226.889049",
    blocks=[
      {"type": "section", "text": {"type": "mrkdwn", "text": "<@U0AJST20W95> Done — hero buttons updated to red.\n\n• *Get Started* — border + text: #dc2626\n• *Chat to Sophiie* — bg: #dc2626, hover: #b91c1c"}},
      {"type": "image", "image_url": "https://sophiie-screenshots.b-cdn.net/hero-buttons.png", "alt_text": "Hero section with red buttons"}
    ]
  )
  ```
</website_edit_directive>
