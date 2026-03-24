import argparse
import os
import re
import signal
import subprocess
import threading

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

BOT_CHANNEL = "C0AL2JVC4FJ"  # #new-channel
CLAUDE_CWD = "/Users/jasper/Desktop/sophie/webflow-migration/website"
CLAUDE_TIMEOUT = 300  # 5 minutes

# Track active threads: {thread_ts: True} — first message uses -p, replies use -c
active_threads = {}

SLACK_CONTEXT = """<slack_context>
bot_token: {bot_token}
channel: {channel}
thread_ts: {thread_ts}
user: <@{user_id}>
reply: curl -s -X POST https://slack.com/api/chat.postMessage -H "Authorization: Bearer {bot_token}" -H "Content-Type: application/json; charset=utf-8" -d '{{"channel":"{channel}","thread_ts":"{thread_ts}","text":"your message"}}'
scope: Edit only src/pages/ and src/data/. Run npx astro build after edits.
</slack_context>"""


def slack_env(bot_token, channel, thread_ts):
    env = os.environ.copy()
    env["SLACK_BOT_TOKEN"] = bot_token
    env["SLACK_CHANNEL"] = channel
    env["SLACK_THREAD_TS"] = thread_ts
    return env


def run_claude(prompt, env, continue_conv=False):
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
    try:
        stdout, _ = proc.communicate(timeout=CLAUDE_TIMEOUT)
        return stdout.strip()
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        return None
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass


def post_reply(bot_token, channel, thread_ts, text):
    from slack_sdk import WebClient
    client = WebClient(token=bot_token)
    if len(text) > 3900:
        text = text[:3900] + "\n...(truncated)"
    client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)


def handle_claude(prompt, channel, thread_ts, user_id, bot_token, continue_conv=False):
    ctx = SLACK_CONTEXT.format(bot_token=bot_token, channel=channel, thread_ts=thread_ts, user_id=user_id)
    full_prompt = f"{ctx}\n\n{prompt}"
    env = slack_env(bot_token, channel, thread_ts)
    output = run_claude(full_prompt, env, continue_conv=continue_conv)

    if output is None:
        post_reply(bot_token, channel, thread_ts, ":warning: Claude timed out after 5 minutes.")
    elif output:
        post_reply(bot_token, channel, thread_ts, output)
    else:
        post_reply(bot_token, channel, thread_ts, ":white_check_mark: Done.")


def create_app(bot_token: str) -> App:
    app = App(token=bot_token)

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

        # Determine if this is a new conversation or a follow-up
        is_continue = thread_ts in active_threads
        active_threads[thread_ts] = True

        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=":robot_face: Working on it..." if not is_continue else ":robot_face: Continuing...",
        )

        threading.Thread(
            target=handle_claude,
            args=(text, channel, thread_ts, user_id, bot_token, is_continue),
            daemon=True,
        ).start()

    return app


def main():
    parser = argparse.ArgumentParser(description="Sophie Site Bot")
    parser.add_argument("--bot-token", default=os.environ.get("SLACK_BOT_TOKEN"))
    parser.add_argument("--app-token", default=os.environ.get("SLACK_APP_TOKEN"))
    args = parser.parse_args()

    if not args.bot_token or not args.app_token:
        parser.print_help()
        raise SystemExit(1)

    app = create_app(args.bot_token)
    print("Sophie bot is running!")
    SocketModeHandler(app, args.app_token).start()


if __name__ == "__main__":
    main()
