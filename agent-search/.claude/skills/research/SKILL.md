---
name: template
description: Blank skill template. Copy this folder and rename to create new skills.
disable-model-invocation: true
user-invocable: true
allowed-tools: Read, Grep, Glob, Edit, Write, Bash
argument-hint: [arguments]
---

$ARGUMENTS

Slack Context:
  channel: from slack_context
  thread_ts: from slack_context
  user: from slack_context

MCP Tools:
  mcp__slack-api__create_plan(channel, ts, title, tasks)
  mcp__slack-api__update_plan(channel, plan_ts, task_id, status, output, title)
  mcp__slack-api__post_message(channel, ts, blocks)
  mcp__slack-api__update_message(channel, ts, blocks)
  mcp__slack-api__delete_message(channel, ts)
  mcp__slack-api__get_replies(channel, ts)

Workflow:
  1. Create plan: mcp__slack-api__create_plan
  2. Do work: read, edit, run scripts
  3. Update plan per task: mcp__slack-api__update_plan
  4. Reply with report: mcp__slack-api__post_message

Blocks Reference:
  Section (mrkdwn):
    {"type": "section", "text": {"type": "mrkdwn", "text": "content"}}

  Image (full-width):
    {"type": "image", "image_url": "url", "alt_text": "alt"}

  Both:
    blocks=[
      {"type": "section", "text": {"type": "mrkdwn", "text": "report"}},
      {"type": "image", "image_url": "url", "alt_text": "alt"}}
    ]

Rules:
  - All Slack interactions via MCP (never curl)
  - Hex colors plain text for Slack color swatches
  - Bold element names with *name*
  - Code-format non-color values with `value`
  - Always thread reply
