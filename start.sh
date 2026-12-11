#!/bin/bash
set -e
cd "$(dirname "$0")"

if [ ! -f /.dockerenv ] && [ -z "$DYNO" ]; then
    if [ ! -d "venv" ]; then
        python3 -m venv venv
    fi
    source venv/bin/activate
    pip install --no-cache-dir -r requirements.txt
fi

python3 -m bot.main
