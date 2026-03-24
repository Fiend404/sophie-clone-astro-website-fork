<slack_ack_directive>
Trigger: immediately after receiving a user request, before doing any work

Send a concise confirmation in the Slack thread so the user knows the request was received.

  ```bash
  curl -s -X POST https://slack.com/api/chat.postMessage \
    -H "Authorization: Bearer {{bot_token}}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d '{"channel":"{{channel_id}}","thread_ts":"{{thread_ts}}","text":"On it — {{brief summary of task}} now."}'
  ```

Rules:
  - Send BEFORE reading files, making edits, or any other work
  - One short sentence, no formatting
  - Always thread reply
</slack_ack_directive>

<slack_response_directive>
Trigger: replying to user in Slack thread after completing a task

Tone: Concise and technical
Format: mrkdwn in text field (not blocks API)
Mention: Always @mention the requesting user

Template:
```
<@{{user_id}}> Done — {{summary of change}}.

• *{{element_1}}* — {{specific change}}: {{hex_value}}
• *{{element_2}}* — {{specific change}}: {{hex_value}}
```

Rules:
  - Bold element/component names with *name*
  - Hex color values must be plain text (no backticks) so Slack renders them as color swatches
  - Code-format non-color values (class names, config values) with `value`
  - Use bullet points for multi-item changes
  - Keep to 1-3 lines for single changes, bullets for multiple
  - No emojis unless user requests them
  - Always send as thread reply (include thread_ts), never as channel message

Send Reply:
  ```bash
  curl -s -X POST https://slack.com/api/chat.postMessage \
    -H "Authorization: Bearer {{bot_token}}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d '{"channel":"{{channel_id}}","thread_ts":"{{thread_ts}}","text":"<@{{user_id}}> Done — {{summary}}.\n\n• *{{element}}* — {{change}}: {{hex_value}}"}'
  ```

Example:
  User prompt: "change the homepage hero button color to red"
  ```bash
  curl -s -X POST https://slack.com/api/chat.postMessage \
    -H "Authorization: Bearer $SLACK_BOT_TOKEN" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d '{"channel":"C0AL2JVC4FJ","thread_ts":"1774321226.889049","text":"<@U0AJST20W95> Done — hero buttons updated to red.\n\n• *Get Started* — border + text: #dc2626\n• *Chat to Sophiie* — bg: #dc2626, hover: #b91c1c"}'
  ```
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
  1. Read the target file in src/pages/
  2. Make the edit
  3. Screenshot the changed section (screenshot_section_directive)
  4. Reply in Slack thread with mrkdwn report + full-width image block (blocks API)

Send Reply:
  ```bash
  curl -s -X POST https://slack.com/api/chat.postMessage \
    -H "Authorization: Bearer {{bot_token}}" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d '{"channel":"{{channel_id}}","thread_ts":"{{thread_ts}}","blocks":[{"type":"section","text":{"type":"mrkdwn","text":"{{mrkdwn_report}}"}},{"type":"image","image_url":"{{cdn_image_url}}","alt_text":"{{alt_text}}"}]}'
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
  ```bash
  curl -s -X POST https://slack.com/api/chat.postMessage \
    -H "Authorization: Bearer $SLACK_BOT_TOKEN" \
    -H "Content-Type: application/json; charset=utf-8" \
    -d '{"channel":"C0AL2JVC4FJ","thread_ts":"1774321226.889049","blocks":[{"type":"section","text":{"type":"mrkdwn","text":"<@U0AJST20W95> Done — hero buttons updated to red.\n\n• *Get Started* — border + text: #dc2626\n• *Chat to Sophiie* — bg: #dc2626, hover: #b91c1c"}},{"type":"image","image_url":"https://sophiie-screenshots.b-cdn.net/hero-buttons.png","alt_text":"Hero section with red buttons"}]}'
  ```
</website_edit_directive>
