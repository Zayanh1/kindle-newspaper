#!/bin/sh
# For cron on macOS or Linux, for example:  30 4 * * * /path/to/run_daily.sh
cd "$(dirname "$0")" || exit 1
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PATH PYTHONUNBUFFERED=1
echo "== $(date)" >> daily.log
.venv/bin/python daily.py >> daily.log 2>&1
code=$?
echo "exit $code" >> daily.log
exit $code
