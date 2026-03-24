"""Slack MCP Server — thread management via Slack API."""

import json
import os
import time

import httpx
from fastmcp import FastMCP
from mcp.types import TextContent

SLACK_API = "https://slack.com/api"
TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")

mcp = FastMCP("slack")


def _headers():
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json; charset=utf-8",
    }


def _log_tool_call(tool_name, params, start_time, result_ok):
    """Append a JSONL entry to SESSION_LOG_FILE. Fail-silent."""
    log_file = os.environ.get("SESSION_LOG_FILE")
    if not log_file:
        return
    try:
        entry = {
            "tool": tool_name,
            "ts": start_time,
            "params": params,
            "result_ok": result_ok,
            "duration_ms": round((time.time() - start_time) * 1000),
        }
        with open(log_file, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass


@mcp.tool()
def post_message(channel: str, ts: str, blocks: list[dict]):
    """Post a blocks-formatted message to a Slack thread.

    Args:
        channel: Slack channel ID
        ts: Thread timestamp to reply to
        blocks: Slack blocks payload (list of block objects)
    """
    _start, _ok = time.time(), True
    try:
        resp = httpx.post(
            f"{SLACK_API}/chat.postMessage",
            headers=_headers(),
            json={"channel": channel, "thread_ts": ts, "blocks": blocks},
        )
        return TextContent(type="text", text=json.dumps(resp.json(), indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("post_message", {"channel": channel, "ts": ts, "block_count": len(blocks)}, _start, _ok)


@mcp.tool()
def update_message(channel: str, ts: str, blocks: list[dict]):
    """Update an existing Slack message.

    Args:
        channel: Slack channel ID
        ts: Timestamp of the message to update
        blocks: Updated Slack blocks payload
    """
    _start, _ok = time.time(), True
    try:
        resp = httpx.post(
            f"{SLACK_API}/chat.update",
            headers=_headers(),
            json={"channel": channel, "ts": ts, "blocks": blocks},
        )
        return TextContent(type="text", text=json.dumps(resp.json(), indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("update_message", {"channel": channel, "ts": ts, "block_count": len(blocks)}, _start, _ok)


@mcp.tool()
def delete_message(channel: str, ts: str):
    """Delete a Slack message.

    Args:
        channel: Slack channel ID
        ts: Timestamp of the message to delete
    """
    _start, _ok = time.time(), True
    try:
        resp = httpx.post(
            f"{SLACK_API}/chat.delete",
            headers=_headers(),
            json={"channel": channel, "ts": ts},
        )
        return TextContent(type="text", text=json.dumps(resp.json(), indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("delete_message", {"channel": channel, "ts": ts}, _start, _ok)


@mcp.tool()
def get_replies(channel: str, ts: str):
    """Read all replies in a Slack thread.

    Args:
        channel: Slack channel ID
        ts: Thread parent timestamp
    """
    _start, _ok = time.time(), True
    try:
        resp = httpx.get(
            f"{SLACK_API}/conversations.replies",
            headers=_headers(),
            params={"channel": channel, "ts": ts},
        )
        return TextContent(type="text", text=json.dumps(resp.json(), indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("get_replies", {"channel": channel, "ts": ts}, _start, _ok)


# --- Plan state (in-memory per session) ---
_plans: dict[str, dict] = {}  # keyed by plan_ts


def _rich_text(text: str) -> dict:
    return {
        "type": "rich_text",
        "elements": [{"type": "rich_text_section", "elements": [{"type": "text", "text": text}]}],
    }


def _current_step(tasks: list[dict]) -> int:
    """Return 1-based index of the current in-progress task, or total if all complete."""
    for i, t in enumerate(tasks):
        if t["status"] == "in_progress":
            return i + 1
    if all(t["status"] == "complete" for t in tasks):
        return len(tasks)
    return 1


def _titled(plan: dict) -> str:
    """Build title with progress counter: 'My Plan — 2/5'."""
    step = _current_step(plan["tasks"])
    total = len(plan["tasks"])
    return f"{plan['title']} — {step}/{total}"


def _build_plan_blocks(plan: dict) -> list[dict]:
    block = {"type": "plan", "plan_id": plan["plan_id"], "title": _titled(plan), "tasks": plan["tasks"]}
    if all(t["status"] == "complete" for t in plan["tasks"]):
        block["status"] = "complete"
    return [block]


@mcp.tool()
def create_plan(channel: str, ts: str, title: str, tasks: list[str]):
    """Create a plan block with tasks and post to a Slack thread.

    First task is set to in_progress, rest to pending. Returns plan_ts and task_ids.

    Args:
        channel: Slack channel ID
        ts: Thread timestamp to reply to
        title: Plan title
        tasks: List of task title strings
    """
    _start, _ok = time.time(), True
    try:
        plan_id = f"plan_{ts.replace('.', '_')}"
        task_list = []
        for i, task_title in enumerate(tasks):
            task_list.append({
                "task_id": f"task_{i + 1}",
                "title": task_title,
                "status": "in_progress" if i == 0 else "pending",
            })

        plan = {"plan_id": plan_id, "title": title, "tasks": task_list}
        blocks = _build_plan_blocks(plan)

        resp = httpx.post(
            f"{SLACK_API}/chat.postMessage",
            headers=_headers(),
            json={"channel": channel, "thread_ts": ts, "blocks": blocks},
        )
        data = resp.json()
        plan_ts = data.get("ts", "")

        # Store plan state
        _plans[plan_ts] = {"plan_id": plan_id, "title": title, "tasks": task_list, "channel": channel}

        result = {
            "ok": data.get("ok"),
            "plan_ts": plan_ts,
            "task_ids": [t["task_id"] for t in task_list],
        }
        return TextContent(type="text", text=json.dumps(result, indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("create_plan", {"channel": channel, "ts": ts, "title": title, "task_count": len(tasks)}, _start, _ok)


@mcp.tool()
def update_plan(channel: str, plan_ts: str, task_id: str, status: str, output: str = "", title: str = ""):
    """Update a task in a plan block. Auto-advances next task to in_progress when completing.

    Args:
        channel: Slack channel ID
        plan_ts: Timestamp of the plan message (returned by create_plan)
        task_id: Task ID to update (e.g. task_1)
        status: New status (complete or in_progress)
        output: Output text describing what was done
        title: Optional new plan title (updates the plan heading)
    """
    _start, _ok = time.time(), True
    try:
        plan = _plans.get(plan_ts)
        if not plan:
            return TextContent(type="text", text=json.dumps({"ok": False, "error": "plan not found"}))

        found_idx = None
        for i, task in enumerate(plan["tasks"]):
            if task["task_id"] == task_id:
                task["status"] = status
                if output:
                    task["output"] = _rich_text(output)
                found_idx = i
                break

        if found_idx is None:
            return TextContent(type="text", text=json.dumps({"ok": False, "error": "task not found"}))

        # Update plan title if provided
        if title:
            plan["title"] = title

        # Auto-advance next pending task
        if status == "complete":
            for task in plan["tasks"][found_idx + 1:]:
                if task["status"] == "pending":
                    task["status"] = "in_progress"
                    break

        blocks = _build_plan_blocks(plan)
        resp = httpx.post(
            f"{SLACK_API}/chat.update",
            headers=_headers(),
            json={"channel": channel, "ts": plan_ts, "blocks": blocks},
        )
        data = resp.json()

        result = {
            "ok": data.get("ok"),
            "plan_ts": plan_ts,
            "tasks": [{"id": t["task_id"], "status": t["status"]} for t in plan["tasks"]],
        }
        return TextContent(type="text", text=json.dumps(result, indent=2))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("update_plan", {"channel": channel, "plan_ts": plan_ts, "task_id": task_id, "status": status}, _start, _ok)


@mcp.tool()
def ask_question(
    channel: str,
    ts: str,
    question: str,
    options: list[str],
    multi: bool = False,
    timeout: int = 120,
):
    """Post an interactive question (radio buttons or checkboxes) to a Slack thread and wait for the user's selection.

    The bot's Socket Mode handler receives the Submit click and posts a structured reply.
    This tool polls the thread for that reply and returns the user's selection.

    Args:
        channel: Slack channel ID
        ts: Thread timestamp to reply to
        question: The question text to display
        options: List of option labels
        multi: If True, use checkboxes (multi-select). If False, use radio buttons (single-select).
        timeout: Seconds to wait for a response (default 120)
    """
    _start, _ok = time.time(), True
    try:
        slack_options = [
            {"text": {"type": "plain_text", "text": opt, "emoji": True}, "value": f"option_{i}"}
            for i, opt in enumerate(options)
        ]

        element_type = "checkboxes" if multi else "radio_buttons"
        action_id = "askq_multi" if multi else "askq_single"

        blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*{question}*"}},
            {
                "type": "input",
                "block_id": "askq_input",
                "element": {"type": element_type, "options": slack_options, "action_id": action_id},
                "label": {"type": "plain_text", "text": "Select multiple" if multi else "Select one", "emoji": True},
                "optional": False,
            },
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Submit", "emoji": True},
                        "value": "askq_submit",
                        "action_id": "askq_submit",
                        "style": "primary",
                    },
                ],
            },
        ]

        resp = httpx.post(
            f"{SLACK_API}/chat.postMessage",
            headers=_headers(),
            json={"channel": channel, "thread_ts": ts, "blocks": blocks},
        )
        data = resp.json()
        if not data.get("ok"):
            return TextContent(type="text", text=json.dumps({"ok": False, "error": data.get("error", "post failed")}))

        question_ts = data["ts"]

        # Poll for the bot's askquestion_response reply
        deadline = time.time() + timeout
        poll_interval = 3
        while time.time() < deadline:
            time.sleep(poll_interval)
            replies_resp = httpx.get(
                f"{SLACK_API}/conversations.replies",
                headers=_headers(),
                params={"channel": channel, "ts": ts, "oldest": question_ts},
            )
            replies = replies_resp.json()
            if not replies.get("ok"):
                continue

            for msg in replies.get("messages", []):
                if float(msg["ts"]) <= float(question_ts):
                    continue
                text = msg.get("text", "")
                marker = "askquestion_response:"
                idx = text.find(marker)
                if idx != -1:
                    json_str = text[idx + len(marker):]
                    try:
                        result = json.loads(json_str)
                        # Delete only the response message, keep the question form
                        try:
                            httpx.post(
                                f"{SLACK_API}/chat.delete",
                                headers=_headers(),
                                json={"channel": channel, "ts": msg["ts"]},
                            )
                        except Exception:
                            pass
                        response = {
                            "ok": True,
                            "question": question,
                            "options": options,
                            "picked_value": result.get("labels", []),
                        }
                        return TextContent(type="text", text=json.dumps(response))
                    except json.JSONDecodeError:
                        continue

        return TextContent(type="text", text=json.dumps({"ok": False, "error": "timeout", "timeout": timeout}))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("ask_question", {"channel": channel, "ts": ts, "question": question, "option_count": len(options), "multi": multi}, _start, _ok)


@mcp.tool()
def send_result(
    channel: str,
    ts: str,
    report: str,
    mode: str = "result",
    suggestions: list[str] | None = None,
    image_url: str = "",
    image_alt: str = "",
    show_website: bool = False,
    show_input: bool = False,
):
    """Post a summary or proposed plan to a Slack thread.

    Two modes:
    - "result": Final summary with optional suggestions, screenshot, website link, and free-text input.
    - "plan": Proposed approach with Proceed / Request Changes actions for approval before execution.

    Args:
        channel: Slack channel ID
        ts: Thread timestamp to reply to
        report: mrkdwn formatted content (summary or plan description)
        mode: "result" (default) or "plan"
        suggestions: Optional list of 2-4 checkbox labels for suggested refinements (result mode)
        image_url: Optional CDN screenshot URL
        image_alt: Optional alt text for the screenshot image
        show_website: Show "View Website" button (default False)
        show_input: Show free-text input field (default False)
    """
    _start, _ok = time.time(), True
    try:
        blocks: list[dict] = [
            {"type": "section", "text": {"type": "mrkdwn", "text": report}},
        ]

        if image_url:
            blocks.append({"type": "image", "image_url": image_url, "alt_text": image_alt or "Screenshot"})

        if mode == "plan":
            # ── Plan mode: approve/revise actions ──
            blocks.append({"type": "divider"})
            blocks.append({
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Proceed", "emoji": True},
                        "value": "plan_proceed",
                        "action_id": "plan_proceed",
                        "style": "primary",
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Request Changes", "emoji": True},
                        "value": "plan_revise",
                        "action_id": "plan_revise",
                    },
                ],
            })
        else:
            # ── Result mode: optional interactive elements ──
            if show_website:
                blocks.append({
                    "type": "actions",
                    "elements": [{
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View Website", "emoji": True},
                        "value": "view_website",
                        "action_id": "view_website",
                    }],
                })

            if suggestions:
                checkbox_options = [
                    {"text": {"type": "plain_text", "text": label, "emoji": True}, "value": f"value-{i}"}
                    for i, label in enumerate(suggestions)
                ]
                blocks.append({
                    "type": "input",
                    "element": {"type": "checkboxes", "options": checkbox_options, "action_id": "checkboxes-action"},
                    "label": {"type": "plain_text", "text": "Suggested Refinements", "emoji": True},
                    "optional": False,
                })

            if show_input:
                blocks.append({
                    "type": "input",
                    "element": {"type": "plain_text_input", "action_id": "plain_text_input-action"},
                    "label": {"type": "plain_text", "text": "Or describe a specific change", "emoji": True},
                    "optional": False,
                })

            if suggestions or show_input:
                blocks.append({
                    "type": "actions",
                    "elements": [{
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Proceed", "emoji": True},
                        "value": "proceed",
                        "action_id": "result_proceed",
                    }],
                })

        resp = httpx.post(
            f"{SLACK_API}/chat.postMessage",
            headers=_headers(),
            json={"channel": channel, "thread_ts": ts, "blocks": blocks},
        )
        data = resp.json()

        if mode != "plan" or not data.get("ok"):
            return TextContent(type="text", text=json.dumps(data, indent=2))

        # ── Plan mode: poll for plan_response: marker from bot ──
        plan_ts = data["ts"]
        deadline = time.time() + 120
        poll_interval = 3
        while time.time() < deadline:
            time.sleep(poll_interval)
            replies_resp = httpx.get(
                f"{SLACK_API}/conversations.replies",
                headers=_headers(),
                params={"channel": channel, "ts": ts, "oldest": plan_ts},
            )
            replies = replies_resp.json()
            if not replies.get("ok"):
                continue

            for msg in replies.get("messages", []):
                if float(msg["ts"]) <= float(plan_ts):
                    continue
                text = msg.get("text", "")
                marker = "plan_response:"
                idx = text.find(marker)
                if idx != -1:
                    json_str = text[idx + len(marker):]
                    try:
                        result = json.loads(json_str)
                        # Delete the marker message
                        try:
                            httpx.post(
                                f"{SLACK_API}/chat.delete",
                                headers=_headers(),
                                json={"channel": channel, "ts": msg["ts"]},
                            )
                        except Exception:
                            pass
                        response = {
                            "ok": True,
                            "action": result.get("action"),
                            "user": result.get("user"),
                        }
                        if result.get("text"):
                            response["text"] = result["text"]
                        return TextContent(type="text", text=json.dumps(response))
                    except json.JSONDecodeError:
                        continue

        return TextContent(type="text", text=json.dumps({"ok": False, "error": "timeout"}))
    except Exception:
        _ok = False
        raise
    finally:
        _log_tool_call("send_result", {"channel": channel, "ts": ts, "mode": mode, "has_image": bool(image_url), "has_suggestions": bool(suggestions)}, _start, _ok)


if __name__ == "__main__":
    mcp.run()
