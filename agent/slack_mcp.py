"""Slack MCP Server — thread management via Slack API."""

import json
import os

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


@mcp.tool()
def post_message(channel: str, ts: str, blocks: list[dict]):
    """Post a blocks-formatted message to a Slack thread.

    Args:
        channel: Slack channel ID
        ts: Thread timestamp to reply to
        blocks: Slack blocks payload (list of block objects)
    """
    resp = httpx.post(
        f"{SLACK_API}/chat.postMessage",
        headers=_headers(),
        json={"channel": channel, "thread_ts": ts, "blocks": blocks},
    )
    return TextContent(type="text", text=json.dumps(resp.json(), indent=2))


@mcp.tool()
def update_message(channel: str, ts: str, blocks: list[dict]):
    """Update an existing Slack message.

    Args:
        channel: Slack channel ID
        ts: Timestamp of the message to update
        blocks: Updated Slack blocks payload
    """
    resp = httpx.post(
        f"{SLACK_API}/chat.update",
        headers=_headers(),
        json={"channel": channel, "ts": ts, "blocks": blocks},
    )
    return TextContent(type="text", text=json.dumps(resp.json(), indent=2))


@mcp.tool()
def delete_message(channel: str, ts: str):
    """Delete a Slack message.

    Args:
        channel: Slack channel ID
        ts: Timestamp of the message to delete
    """
    resp = httpx.post(
        f"{SLACK_API}/chat.delete",
        headers=_headers(),
        json={"channel": channel, "ts": ts},
    )
    return TextContent(type="text", text=json.dumps(resp.json(), indent=2))


@mcp.tool()
def get_replies(channel: str, ts: str):
    """Read all replies in a Slack thread.

    Args:
        channel: Slack channel ID
        ts: Thread parent timestamp
    """
    resp = httpx.get(
        f"{SLACK_API}/conversations.replies",
        headers=_headers(),
        params={"channel": channel, "ts": ts},
    )
    return TextContent(type="text", text=json.dumps(resp.json(), indent=2))


if __name__ == "__main__":
    mcp.run()
