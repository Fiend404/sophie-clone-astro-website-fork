import argparse
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta

PAGES = [
    ("https://www.sophiie.ai/services/ai-phone-answering", "/services/ai-phone-answering"),
    ("https://www.sophiie.ai/services/ai-email-responder", "/services/ai-email-responder"),
    ("https://www.sophiie.ai/services/ai-text-messaging", "/services/ai-text-messaging"),
    ("https://www.sophiie.ai/services/smart-scheduling", "/services/smart-scheduling"),
    ("https://www.sophiie.ai/services/ai-chatbot", "/services/ai-chatbot"),
    ("https://www.sophiie.ai/services/customer-crm", "/services/customer-crm"),
    ("https://www.sophiie.ai/services/jobs-manager", "/services/jobs-manager"),
    ("https://www.sophiie.ai/services/train-sophiie", "/services/train-sophiie"),
    ("https://www.sophiie.ai/services/invoicing", "/services/invoicing"),
    ("https://www.sophiie.ai/services/quoting", "/services/quoting"),
    ("https://www.sophiie.ai/free-demo-alt", "/free-demo-alt"),
]


def main():
    parser = argparse.ArgumentParser(description="Clone & compare all service pages via Claude session")
    parser.add_argument("session", help="Claude session ID to resume")
    parser.add_argument("--start", type=int, default=0, help="Start from page index (0-based, default: 0)")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without executing")
    parser.add_argument("--delay", type=int, default=0, help="Minutes to wait before starting (e.g. --delay 30)")
    args = parser.parse_args()

    if args.delay > 0:
        start_at = datetime.now() + timedelta(minutes=args.delay)
        print(f"Waiting {args.delay} minutes... will start at {start_at.strftime('%H:%M:%S')}")
        time.sleep(args.delay * 60)
        print("Starting now.")

    pages = PAGES[args.start:]

    for i, (source_url, local_path) in enumerate(pages, start=args.start):
        prompt = f"/clone-compare {source_url} {local_path}"
        print(f"\n{'='*60}")
        print(f"[{i+1}/{len(PAGES)}] {source_url}")
        print(f"{'='*60}\n")

        if args.dry_run:
            print(f"  claude --dangerously-skip-permissions -r {args.session} --fork-session -p \"{prompt}\"")
            continue

        cmd = [
            "claude",
            "--dangerously-skip-permissions",
            "-r", args.session,
            "--fork-session",
            "-p", prompt,
        ]

        proc = subprocess.Popen(
            cmd,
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
            print(f"\nFailed on page {i+1} ({local_path}) with exit code {proc.returncode}")
            print(f"Resume with: uv run clone-services.py {args.session} --start {i}")
            sys.exit(proc.returncode)

    print(f"\nDone. {len(pages)} pages processed.")


if __name__ == "__main__":
    main()
