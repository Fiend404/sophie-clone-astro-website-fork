#!/bin/bash
# Pre-command hook: block dangerous commands
# Reads the command from stdin as JSON: {"tool_name": "Bash", "tool_input": {"command": "..."}}

INPUT=$(cat)
TOOL=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null)
CMD=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tool_input',{}).get('command',''))" 2>/dev/null)

# Only check Bash commands
if [ "$TOOL" != "Bash" ]; then
    exit 0
fi

# Block dangerous patterns
BLOCKED_PATTERNS=(
    "rm -rf"
    "rm -fr"
    "git push --force"
    "git push -f"
    "git reset --hard"
    "DROP TABLE"
    "DROP DATABASE"
    "truncate table"
    "git clean -fd"
    "git checkout -- ."
    "> /dev/sda"
    "mkfs"
    "dd if="
)

for pattern in "${BLOCKED_PATTERNS[@]}"; do
    if echo "$CMD" | grep -qi "$pattern"; then
        echo "BLOCKED: Command contains dangerous pattern: $pattern" >&2
        exit 1
    fi
done

exit 0
