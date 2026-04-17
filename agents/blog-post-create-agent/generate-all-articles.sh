#!/bin/bash
# Loop through all plan files and generate articles via Claude Code
# Skips plans that already have a draft in draft/

SESSION_ID="30c7719b-a876-4ed1-b00d-bde0588ffd3a"
PLANS_DIR="plans"
DRAFT_DIR="draft"

for plan_file in "$PLANS_DIR"/*.md; do
  filename=$(basename "$plan_file")

  # Skip if draft already exists
  if [ -f "$DRAFT_DIR/$filename" ]; then
    echo "SKIP: $filename (draft exists)"
    continue
  fi

  echo "GENERATING: $filename"
  claude --dangerously-skip-permissions -p "/write-article $filename" --resume "$SESSION_ID" --fork-session
  echo "DONE: $filename"
  echo "---"
done

echo "ALL PLANS PROCESSED"
