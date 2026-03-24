#!/bin/bash
# Post-edit hook: notify Slack thread with edited file info

INPUT=$(cat)
TOOL=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null)

if [ "$TOOL" != "Edit" ] && [ "$TOOL" != "Write" ]; then
    exit 0
fi

FILE_PATH=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_input',{}).get('file_path',''))" 2>/dev/null)

if [ -z "$SLACK_BOT_TOKEN" ] || [ -z "$SLACK_CHANNEL" ] || [ -z "$SLACK_THREAD_TS" ]; then
    exit 0
fi

SHORT_PATH=$(echo "$FILE_PATH" | sed 's|/Users/jasper/Desktop/sophie/webflow-migration/website/||')

curl -s -X POST https://slack.com/api/chat.postMessage \
  -H "Authorization: Bearer $SLACK_BOT_TOKEN" \
  -H "Content-Type: application/json; charset=utf-8" \
  -d "{\"channel\": \"$SLACK_CHANNEL\", \"thread_ts\": \"$SLACK_THREAD_TS\", \"text\": \":pencil2: Edited: \`$SHORT_PATH\`\"}" > /dev/null 2>&1

exit 0
