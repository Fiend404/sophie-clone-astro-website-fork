#!/bin/bash

START_FROM="ai-appointment-scheduling-for-electricians.json"
reached=false

for file in *.json; do
    if [ "$file" = "$START_FROM" ]; then
        reached=true
    fi

    if [ "$reached" = false ]; then
        continue
    fi

    echo "Processing: $file"
    claude --dangerously-skip-permissions --resume 22bca071-1238-4b27-808e-d7983a84c2bf --fork-session -p "edit $file"
done
