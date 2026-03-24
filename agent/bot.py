import argparse
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from urllib.request import Request, urlopen

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

BOT_CHANNEL = "C0AL2JVC4FJ"  # #new-channel
CLAUDE_CWD = "/Users/jasper/Desktop/sophie/webflow-migration/website"
CLAUDE_TIMEOUT = 300  # 5 minutes
DEBUG_MODE = False

SESSIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sessions")
os.makedirs(SESSIONS_DIR, exist_ok=True)

# Track active threads: {thread_ts: True} — first message uses -p, replies use -c
active_threads = {}
# Track running Claude processes: {thread_ts: subprocess.Popen}
active_procs = {}
# Threads killed by user — suppress post-kill responses
killed_threads = set()

SLACK_CONTEXT = """<slack_context>
bot_token: {bot_token}
channel: {channel}
thread_ts: {thread_ts}
user: <@{user_id}>
</slack_context>"""


def slack_env(bot_token, channel, thread_ts):
    env = os.environ.copy()
    env["SLACK_BOT_TOKEN"] = bot_token
    env["SLACK_CHANNEL"] = channel
    env["SLACK_THREAD_TS"] = thread_ts
    env["SESSION_LOG_FILE"] = f"/tmp/mcp_session_{thread_ts}.jsonl"
    return env


def run_claude(prompt, env, continue_conv=False, thread_ts=None):
    """Run claude CLI. Returns (stdout, exit_code, timed_out)."""
    cmd = ["claude", "--dangerously-skip-permissions", "--print"]
    if continue_conv:
        cmd.append("-c")
    cmd.extend(["-p", prompt])
    proc = subprocess.Popen(
        cmd,
        cwd=CLAUDE_CWD,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        preexec_fn=os.setsid,
    )
    if thread_ts:
        active_procs[thread_ts] = proc
    try:
        stdout, _ = proc.communicate(timeout=CLAUDE_TIMEOUT)
        return stdout.strip(), proc.returncode, False
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        return None, None, True
    finally:
        active_procs.pop(thread_ts, None)
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass


BOT_USER_ID = "U0AJSTMV615"


def fetch_thread_context(bot_token, channel, thread_ts, exclude_ts=None):
    """Fetch thread messages and format as context block."""
    from slack_sdk import WebClient
    client = WebClient(token=bot_token)
    resp = client.conversations_replies(channel=channel, ts=thread_ts)
    messages = resp.get("messages", [])

    lines = []
    for msg in messages:
        # Skip the current mention message
        if exclude_ts and msg["ts"] == exclude_ts:
            continue
        # Skip bot transient messages
        user = msg.get("user", "")
        text = msg.get("text", "")
        if user == BOT_USER_ID and text.startswith(":robot_face:"):
            continue
        if user == BOT_USER_ID and text.startswith("askquestion_response:"):
            continue
        if user == BOT_USER_ID and text.startswith("plan_response:"):
            continue

        name = "bot" if user == BOT_USER_ID else f"<@{user}>"
        parts = [text] if text else []

        # Download file attachments (images saved to /tmp)
        for f in msg.get("files", []):
            mime = f.get("mimetype", "")
            fname = f.get("name", "unknown")
            url = f.get("url_private", "")
            if not url:
                continue
            if mime.startswith("image/"):
                try:
                    ext = f.get("filetype", "png")
                    dl_req = Request(url, headers={"Authorization": f"Bearer {bot_token}"})
                    with urlopen(dl_req) as resp:
                        img_bytes = resp.read()
                    path = os.path.join(tempfile.gettempdir(), f"slack_thread_{f['id']}.{ext}")
                    with open(path, "wb") as out:
                        out.write(img_bytes)
                    parts.append(f"[image: {fname}] {path}")
                except Exception:
                    parts.append(f"[image: {fname}] {url}")
            else:
                parts.append(f"[file: {fname}] {url}")

        if not parts:
            continue
        lines.append(f"[{name}] {' '.join(parts)}")

    if not lines:
        return ""
    return "<thread_context>\n" + "\n\n".join(lines) + "\n</thread_context>"


def post_reply(bot_token, channel, thread_ts, text):
    from slack_sdk import WebClient
    client = WebClient(token=bot_token)
    if len(text) > 3900:
        text = text[:3900] + "\n...(truncated)"
    client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)


# --- Session tracking ---


def _read_mcp_log(log_file):
    """Read JSONL tool log, return list of dicts."""
    entries = []
    try:
        with open(log_file) as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return entries


def _build_session(
    thread_ts, channel, user_id, prompt_raw, prompt_full,
    images, is_continue, is_in_thread,
    start_ts, end_ts, timed_out,
    stdout, exit_code, killed_by_user,
    mcp_tools,
):
    """Build session JSON dict."""
    duration_s = round(end_ts - start_ts, 3)

    if killed_by_user:
        status = "killed"
    elif timed_out:
        status = "timeout"
    elif exit_code is not None and exit_code != 0:
        status = "error"
    else:
        status = "success"

    stdout_str = stdout or ""
    truncated = len(stdout_str) > 10000
    stdout_stored = stdout_str[:10000] if truncated else stdout_str

    tools_called = list(dict.fromkeys(t["tool"] for t in mcp_tools))
    plan_creates = sum(1 for t in mcp_tools if t["tool"] == "create_plan")
    plan_updates = sum(1 for t in mcp_tools if t["tool"] == "update_plan")
    plan_completes = sum(
        1 for t in mcp_tools
        if t["tool"] == "update_plan" and t.get("params", {}).get("status") == "complete"
    )

    return {
        "session_id": f"{int(start_ts)}_{thread_ts}",
        "input": {
            "user_id": user_id,
            "channel": channel,
            "thread_ts": thread_ts,
            "prompt_raw": prompt_raw,
            "prompt_full": prompt_full,
            "images": images,
            "is_continue": is_continue,
            "is_in_thread": is_in_thread,
        },
        "timing": {
            "start_ts": start_ts,
            "end_ts": end_ts,
            "duration_s": duration_s,
            "timed_out": timed_out,
        },
        "output": {
            "exit_code": exit_code,
            "stdout": stdout_stored,
            "stdout_length": len(stdout_str),
            "truncated": truncated,
        },
        "mcp_tools": mcp_tools,
        "outcome": {
            "status": status,
            "killed_by_user": killed_by_user,
            "plan_creates": plan_creates,
            "plan_updates": plan_updates,
            "plan_completes": plan_completes,
            "tools_called": tools_called,
        },
    }


def _save_session(session):
    """Write session JSON to sessions/ directory."""
    try:
        filename = f"{session['session_id']}.json"
        path = os.path.join(SESSIONS_DIR, filename)
        with open(path, "w") as f:
            json.dump(session, f, indent=2)
    except Exception:
        pass


def handle_claude(prompt, channel, thread_ts, user_id, bot_token,
                  continue_conv=False, images=None, is_in_thread=False):
    if images is None:
        images = []

    if DEBUG_MODE:
        payload = {
            "channel": channel,
            "thread_ts": thread_ts,
            "user_id": user_id,
            "continue_conv": continue_conv,
            "prompt": prompt,
        }
        print(json.dumps(payload, indent=2))
        return

    ctx = SLACK_CONTEXT.format(bot_token=bot_token, channel=channel, thread_ts=thread_ts, user_id=user_id)
    full_prompt = f"{ctx}\n\n{prompt}"
    env = slack_env(bot_token, channel, thread_ts)
    log_file = env["SESSION_LOG_FILE"]

    start_ts = time.time()
    stdout, exit_code, timed_out = run_claude(full_prompt, env, continue_conv=continue_conv, thread_ts=thread_ts)
    end_ts = time.time()

    killed = thread_ts in killed_threads

    mcp_tools = _read_mcp_log(log_file)
    try:
        os.unlink(log_file)
    except OSError:
        pass

    session = _build_session(
        thread_ts=thread_ts, channel=channel, user_id=user_id,
        prompt_raw=prompt, prompt_full=full_prompt,
        images=images, is_continue=continue_conv, is_in_thread=is_in_thread,
        start_ts=start_ts, end_ts=end_ts, timed_out=timed_out,
        stdout=stdout, exit_code=exit_code, killed_by_user=killed,
        mcp_tools=mcp_tools,
    )
    _save_session(session)

    if killed:
        killed_threads.discard(thread_ts)
        return

    if timed_out:
        post_reply(bot_token, channel, thread_ts, ":warning: Claude timed out after 5 minutes.")
    elif stdout:
        post_reply(bot_token, channel, thread_ts, stdout)
    else:
        post_reply(bot_token, channel, thread_ts, ":white_check_mark: Done.")


def create_app(bot_token: str) -> App:
    app = App(token=bot_token)

    @app.action("askq_single")
    def handle_askq_single_select(ack):
        ack()

    @app.action("askq_multi")
    def handle_askq_multi_select(ack):
        ack()

    def _edit_plan_message(body, client, status_text: str):
        """Edit plan message: remove divider + actions, append status."""
        channel = body["channel"]["id"]
        message = body["message"]
        updated_blocks = [b for b in message.get("blocks", []) if b["type"] not in ("divider", "actions")]
        updated_blocks.append({"type": "divider"})
        updated_blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": status_text}})
        try:
            client.chat_update(channel=channel, ts=message["ts"], blocks=updated_blocks, text=status_text)
        except Exception:
            pass

    @app.action("plan_proceed")
    def handle_plan_proceed(ack, body, client):
        ack()
        channel = body["channel"]["id"]
        message = body["message"]
        thread_ts = message.get("thread_ts", message["ts"])
        user_id = body["user"]["id"]

        _edit_plan_message(body, client, f":white_check_mark: <@{user_id}> approved this plan.")

        result = {"user": user_id, "action": "proceed"}
        client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"plan_response:{json.dumps(result)}")

    @app.action("plan_revise")
    def handle_plan_revise(ack, body, client):
        ack()
        channel = body["channel"]["id"]
        message = body["message"]
        thread_ts = message.get("thread_ts", message["ts"])
        user_id = body["user"]["id"]

        _edit_plan_message(body, client, f":memo: <@{user_id}> requested changes.")

        # Post text input form for revision notes
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text="Describe your changes",
            blocks=[
                {
                    "type": "input",
                    "block_id": "plan_revise_input",
                    "element": {
                        "type": "plain_text_input",
                        "multiline": True,
                        "action_id": "plan_revise_text",
                    },
                    "label": {"type": "plain_text", "text": "Describe your changes", "emoji": True},
                    "optional": False,
                },
                {
                    "type": "actions",
                    "elements": [{
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Submit", "emoji": True},
                        "value": "plan_revise_submit",
                        "action_id": "plan_revise_submit",
                        "style": "primary",
                    }],
                },
            ],
        )

    @app.action("plan_revise_text")
    def handle_plan_revise_text(ack):
        ack()

    @app.action("plan_revise_submit")
    def handle_plan_revise_submit(ack, body, client):
        ack()
        channel = body["channel"]["id"]
        message = body["message"]
        thread_ts = message.get("thread_ts", message["ts"])
        user_id = body["user"]["id"]

        # Extract text from input
        revision_text = ""
        for block_data in body.get("state", {}).get("values", {}).values():
            for element in block_data.values():
                if element.get("type") == "plain_text_input":
                    revision_text = element.get("value", "")

        # Edit the form message to show submitted text
        answered_blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": f":memo: <@{user_id}>:\n>{revision_text}"}},
        ]
        try:
            client.chat_update(channel=channel, ts=message["ts"], blocks=answered_blocks, text=revision_text)
        except Exception:
            pass

        # Post marker for MCP tool to poll and delete
        result = {"user": user_id, "action": "revise", "text": revision_text}
        client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"plan_response:{json.dumps(result)}")

    @app.action("stop_agent")
    def handle_stop_agent(ack, body, client):
        ack()
        channel = body["channel"]["id"]
        message = body["message"]
        thread_ts = message.get("thread_ts", message["ts"])
        user_id = body["user"]["id"]

        # Kill the Claude process for this thread
        proc = active_procs.pop(thread_ts, None)
        if proc:
            killed_threads.add(thread_ts)
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass

        # Edit the status message to show stopped
        try:
            client.chat_update(
                channel=channel,
                ts=message["ts"],
                blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": f":octagonal_sign: Stopped by <@{user_id}>"}}],
                text=f"Stopped by <@{user_id}>",
            )
        except Exception:
            pass

    @app.action("view_website")
    def handle_view_website(ack):
        ack()

    @app.action("result_proceed")
    def handle_result_proceed(ack):
        ack()

    @app.action("checkboxes-action")
    def handle_checkboxes(ack):
        ack()

    @app.event("message")
    def handle_message(event):
        pass

    def _handle_askq(body, client):
        channel = body["channel"]["id"]
        message = body["message"]
        thread_ts = message.get("thread_ts", message["ts"])
        user_id = body["user"]["id"]
        state_values = body.get("state", {}).get("values", {})

        values = []
        labels = []
        for block_id, block_data in state_values.items():
            for action_id, element in block_data.items():
                etype = element.get("type", "")
                if etype == "radio_buttons" and element.get("selected_option"):
                    values.append(element["selected_option"]["value"])
                    labels.append(element["selected_option"]["text"]["text"])
                elif etype == "checkboxes" and element.get("selected_options"):
                    for opt in element["selected_options"]:
                        values.append(opt["value"])
                        labels.append(opt["text"]["text"])

        result = {"user": user_id, "values": values, "labels": labels}

        # Build natural language confirmation
        if len(labels) == 1:
            selection_text = f"*{labels[0]}*"
        elif len(labels) == 2:
            selection_text = f"*{labels[0]}* and *{labels[1]}*"
        else:
            selection_text = ", ".join(f"*{l}*" for l in labels[:-1]) + f", and *{labels[-1]}*"

        # Extract original question from the message blocks
        question_text = ""
        for block in message.get("blocks", []):
            if block.get("type") == "section":
                question_text = block.get("text", {}).get("text", "")
                break

        # Edit the question message to show the final answer
        answered_blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"{question_text}\n\n<@{user_id}> selected {selection_text}"}},
        ]
        try:
            client.chat_update(channel=channel, ts=message["ts"], blocks=answered_blocks)
        except Exception:
            pass

        # Post response for MCP tool to poll and delete
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=f"askquestion_response:{json.dumps(result)}",
        )

    @app.action("askq_submit")
    def handle_askq_submit(ack, body, client):
        ack()
        _handle_askq(body, client)

    @app.event("app_mention")
    def handle_mention(event, client):
        channel = event["channel"]
        if channel != BOT_CHANNEL:
            return

        thread_ts = event.get("thread_ts", event["ts"])
        user_id = event["user"]
        text = re.sub(r"<@[A-Z0-9]+>", "", event.get("text", "")).strip()

        if not text:
            client.chat_postMessage(
                channel=channel,
                thread_ts=thread_ts,
                text="Send me a prompt and I'll work on the site.",
            )
            return

        # Fetch thread context if mentioned inside a thread
        is_in_thread = "thread_ts" in event
        if is_in_thread:
            thread_ctx = fetch_thread_context(bot_token, channel, thread_ts, exclude_ts=event["ts"])
            if thread_ctx:
                text = f"{thread_ctx}\n\n{text}"

        # Download any attached images and append paths to prompt
        image_paths = []
        for f in event.get("files", []):
            if not f.get("mimetype", "").startswith("image/"):
                continue
            url = f.get("url_private")
            if not url:
                continue
            try:
                ext = f.get("filetype", "png")
                dl_req = Request(url, headers={"Authorization": f"Bearer {bot_token}"})
                with urlopen(dl_req) as resp:
                    img_bytes = resp.read()
                path = os.path.join(tempfile.gettempdir(), f"slack_img_{f['id']}.{ext}")
                with open(path, "wb") as out:
                    out.write(img_bytes)
                text += f"\n\n{path}"
                image_paths.append(path)
            except Exception:
                pass

        # Determine if this is a new conversation or a follow-up
        is_continue = thread_ts in active_threads
        active_threads[thread_ts] = True

        status_text = ":robot_face: Working on it..." if not is_continue else ":robot_face: Continuing..."
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=status_text,
            blocks=[
                {"type": "section", "text": {"type": "mrkdwn", "text": status_text}},
                {"type": "actions", "elements": [{
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Stop", "emoji": True},
                    "value": "stop_agent",
                    "action_id": "stop_agent",
                    "style": "danger",
                }]},
            ],
        )

        threading.Thread(
            target=handle_claude,
            args=(text, channel, thread_ts, user_id, bot_token, is_continue),
            kwargs={"images": image_paths, "is_in_thread": is_in_thread},
            daemon=True,
        ).start()

    return app


def main():
    global DEBUG_MODE
    parser = argparse.ArgumentParser(description="Sophie Site Bot")
    parser.add_argument("--bot-token", default=os.environ.get("SLACK_BOT_TOKEN"))
    parser.add_argument("--app-token", default=os.environ.get("SLACK_APP_TOKEN"))
    parser.add_argument("--debug", action="store_true", help="Print events as JSON instead of spawning Claude")
    args = parser.parse_args()

    if not args.bot_token or not args.app_token:
        parser.print_help()
        raise SystemExit(1)

    DEBUG_MODE = args.debug
    app = create_app(args.bot_token)
    print(f"Sophie bot is running!{' (DEBUG MODE)' if DEBUG_MODE else ''}")
    SocketModeHandler(app, args.app_token).start()


if __name__ == "__main__":
    main()
