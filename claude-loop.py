import argparse
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description="Loop prompts through a Claude Code session")
    parser.add_argument("session", help="Claude session ID to resume")
    parser.add_argument("-p", "--prompts", nargs="+", required=True, help="Prompts to send sequentially")
    parser.add_argument("-n", "--repeat", type=int, default=1, help="Repeat all prompts N times (default: 1)")
    args = parser.parse_args()

    for i in range(args.repeat):
        for j, prompt in enumerate(args.prompts):
            iteration = f"[{i*len(args.prompts)+j+1}/{args.repeat*len(args.prompts)}]"
            print(f"\n{'='*60}")
            print(f"{iteration} Sending: {prompt[:80]}")
            print(f"{'='*60}\n")

            result = subprocess.run(
                [
                    "claude",
                    "--dangerously-skip-permissions",
                    "-r", args.session,
                    "-p", prompt,
                ],
                text=True,
            )

            if result.returncode != 0:
                print(f"\nFailed with exit code {result.returncode}")
                sys.exit(result.returncode)

    print(f"\nDone. {args.repeat * len(args.prompts)} prompts completed.")


if __name__ == "__main__":
    main()
