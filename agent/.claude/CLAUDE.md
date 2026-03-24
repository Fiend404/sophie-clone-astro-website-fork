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
    -d '{"channel":"C0AL2JVC4FJ","thread_ts":"1774321226.889049","text":"<@U0AJST20W95> Done — hero buttons updated to red.\n\n• *Get Started* — border + text: `#dc2626`\n• *Chat to Sophiie* — bg: `#dc2626`, hover: `#b91c1c`"}'
  ```
</slack_response_directive>
