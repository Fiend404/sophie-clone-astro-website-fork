"""Run /write-page-content slash command via Kimi-k2.5 for one or many rows.

Usage:
  uv run --with claude-agent-sdk python3 run_kimi_write_page.py --row N
  uv run --with claude-agent-sdk python3 run_kimi_write_page.py --rows 3-191
  uv run --with claude-agent-sdk python3 run_kimi_write_page.py --all

Defaults: --all runs rows 3..191 (rows 1 and 2 already generated).

Env (set before running):
  export ANTHROPIC_BASE_URL=https://api.moonshot.ai/anthropic
  export ANTHROPIC_AUTH_TOKEN=sk-CVqVOMdjfgIsQeyPibqPrGUpgUrFZrHUkstkEStk8POKu5WD
  export ANTHROPIC_API_KEY=""
  export ANTHROPIC_MODEL=kimi-k2.5
"""
import argparse
import asyncio
import time

from claude_agent_sdk import ClaudeAgentOptions, query
from claude_agent_sdk.types import (
    AssistantMessage,
    ResultMessage,
    ThinkingConfigDisabled,
    ToolUseBlock,
)

START_ROW = 3
END_ROW = 191


async def run_row(row: int) -> dict:
    start = time.time()
    result = {"row": row, "is_error": False, "result": "", "cost_usd": 0.0, "turns": 0}
    async for message in query(
        prompt=f"/write-page-content {row}",
        options=ClaudeAgentOptions(
            allowed_tools=["Bash", "Write"],
            permission_mode="bypassPermissions",
            setting_sources=["project"],
            max_turns=3,
            thinking=ThinkingConfigDisabled(type="disabled"),
        ),
    ):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    summary = ""
                    if block.name == "Bash":
                        summary = block.input.get("command", "")
                    elif block.name == "Write":
                        summary = block.input.get("file_path", "")
                    print(f"  tool: {block.name}  {summary[:120]}", flush=True)
        elif isinstance(message, ResultMessage):
            result["is_error"] = message.is_error
            result["result"] = message.result or ""
            result["cost_usd"] = round(message.total_cost_usd, 4)
            result["turns"] = message.num_turns
    result["duration_s"] = round(time.time() - start, 1)
    return result


def parse_rows(args: argparse.Namespace) -> list[int]:
    if args.all:
        return list(range(START_ROW, END_ROW + 1))
    if args.row is not None:
        return [args.row]
    if args.rows:
        a, b = args.rows.split("-", 1)
        return list(range(int(a), int(b) + 1))
    raise SystemExit("Must pass --row, --rows N-M, or --all")


async def main_async(rows: list[int]) -> None:
    total_cost = 0.0
    errors = 0
    for i, row in enumerate(rows, 1):
        print(f"\n[{i}/{len(rows)}] row {row} →", flush=True)
        try:
            r = await run_row(row)
        except Exception as e:
            print(f"  EXCEPTION: {e}", flush=True)
            errors += 1
            continue
        total_cost += r["cost_usd"]
        status = "ERROR" if r["is_error"] else "OK"
        print(f"  {status} | turns={r['turns']} | {r['duration_s']}s | ${r['cost_usd']}", flush=True)
        if r["is_error"]:
            errors += 1

    print("\n── summary ──")
    print(f"rows:   {len(rows)}")
    print(f"errors: {errors}")
    print(f"cost:   ${round(total_cost, 4)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--row", type=int, help="Single cluster row (1-indexed)")
    g.add_argument("--rows", type=str, help="Row range, e.g. '3-191'")
    g.add_argument("--all", action="store_true", help=f"All rows from {START_ROW} to {END_ROW}")
    args = parser.parse_args()
    if not (args.row or args.rows or args.all):
        parser.print_help()
        return
    rows = parse_rows(args)
    asyncio.run(main_async(rows))


if __name__ == "__main__":
    main()
