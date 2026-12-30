#!/bin/sh
# For cron on macOS or Linux, for example:  30 4 * * * /path/to/run_daily.sh
cd "$(dirname "$0")" || exit 1
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
{ echo "== $(date)"; .venv/bin/python make_paper.py && .venv/bin/python send.py; echo "exit $?"; } >> daily.log 2>&1
