#!/bin/bash
# Git auto-commit hook: commit after file edits

INPUT=$(cat)
TOOL=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null)

if [ "$TOOL" != "Edit" ] && [ "$TOOL" != "Write" ]; then
    exit 0
fi

WEBSITE_DIR="/Users/jasper/Desktop/sophie/webflow-migration/website"

cd "$WEBSITE_DIR" || exit 0
CHANGES=$(git diff --name-only 2>/dev/null)
STAGED=$(git diff --cached --name-only 2>/dev/null)

if [ -z "$CHANGES" ] && [ -z "$STAGED" ]; then
    exit 0
fi

git add -A
git commit -m "slack-bot: auto-commit" > /dev/null 2>&1

if [ -n "$SLACK_BOT_TOKEN" ] && [ -n "$SLACK_CHANNEL" ] && [ -n "$SLACK_THREAD_TS" ]; then
    FILES_CHANGED=$(git diff --name-only HEAD~1 2>/dev/null | head -5 | tr '\n' ', ' | sed 's/,$//')
    curl -s -X POST https://slack.com/api/chat.postMessage \
      -H "Authorization: Bearer $SLACK_BOT_TOKEN" \
      -H "Content-Type: application/json; charset=utf-8" \
      -d "{\"channel\": \"$SLACK_CHANNEL\", \"thread_ts\": \"$SLACK_THREAD_TS\", \"text\": \":white_check_mark: Committed ($FILES_CHANGED)\"}" > /dev/null 2>&1
fi

exit 0
