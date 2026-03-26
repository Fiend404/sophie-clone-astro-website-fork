import argparse
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta


def load_prompts(path):
    with open(path, "r") as f:
        content = f.read()
    blocks = [b.strip() for b in content.split("---") if b.strip()]
    return blocks


def main():
    parser = argparse.ArgumentParser(description="Loop over clone-and-compare prompts via claude -p")
    parser.add_argument("session", help="Claude session ID to resume/fork")
    parser.add_argument("--fork", action="store_true", help="Use --fork-session instead of -r (resume)")
    parser.add_argument("--start", type=int, default=0, help="Start from prompt index (0-based, default: 0)")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without executing")
    parser.add_argument("--delay", type=int, default=0, help="Minutes to wait before starting")
    parser.add_argument("--prompts", default="list-of-clone-and-compare-prompts.txt", help="Path to prompts file")
    args = parser.parse_args()

    prompts = load_prompts(args.prompts)
    total = len(prompts)
    print(f"Loaded {total} prompts from {args.prompts}")

    if args.delay > 0:
        start_at = datetime.now() + timedelta(minutes=args.delay)
        print(f"Waiting {args.delay} minutes... will start at {start_at.strftime('%H:%M:%S')}")
        time.sleep(args.delay * 60)
        print("Starting now.")

    prompts_to_run = prompts[args.start:]

    for i, prompt in enumerate(prompts_to_run, start=args.start):
        first_line = prompt.splitlines()[0]
        print(f"\n{'='*60}")
        print(f"[{i+1}/{total}] {first_line}")
        print(f"{'='*60}\n")

        if args.dry_run:
            fork_flag = " --fork-session" if args.fork else ""
            print(f"  claude --dangerously-skip-permissions -r {args.session}{fork_flag} -p \"...\"")
            continue

        session_args = ["-r", args.session]
        if args.fork:
            session_args.append("--fork-session")
        proc = subprocess.Popen(
            [
                "claude",
                "--dangerously-skip-permissions",
                *session_args,
                "-p", prompt,
            ],
            text=True,
            preexec_fn=os.setsid,
        )

        try:
            proc.wait()
        finally:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass

        if proc.returncode != 0:
            print(f"\nFailed on prompt {i+1} with exit code {proc.returncode}")
            print(f"Resume with: uv run clone-all-pages.py {args.session} --start {i}")
            sys.exit(proc.returncode)

    print(f"\nDone. {len(prompts_to_run)} pages processed.")


if __name__ == "__main__":
    main()
