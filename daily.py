#!/usr/bin/env python3
"""The morning run: make the paper, email it, and raise an alert if either fails.

If the paper went out with big gaps, or not at all, it keeps trying for two hours and sends a complete one.
"""
import json, subprocess, sys, time, tomllib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from alert import report

HERE = Path(__file__).resolve().parent
REPAIRS = (10, 20, 30, 60)       # minutes to wait before each new try


def run(script, limit, *options):
    """All the tries and waits add up to less than the 4 hours Windows allows."""
    try:
        return subprocess.run([sys.executable, str(HERE / script), *options], cwd=HERE, timeout=limit).returncode == 0
    except subprocess.TimeoutExpired:
        print(f"{script} was stopped after {limit} seconds")
        return False


def gaps(cfg):
    """The big things today's paper is missing. One quiet news site is not a gap."""
    today = datetime.now(ZoneInfo(cfg["timezone"])).date().isoformat()
    e = json.loads((HERE / "papers" / today / "edition.json").read_text(encoding="utf-8"))
    found = {name for name, why in e["missing"].items() if why == "Did not load today."}
    found |= {k for k in ("weather", "lead", "world", "tech", "security") if not e[k]}
    if sum(n.endswith(" did not load") for n in e["notices"]) >= 4:
        found.add("news")
    return found


def main():
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    sent = None             # what the emailed paper was missing. None means nothing was emailed yet
    for wait in (0, *REPAIRS):
        if wait:
            what = f"today's paper is missing {', '.join(sorted(sent))}" if sent is not None else "no paper went out"
            print(f"Trying again in {wait} minutes, because {what}")
            time.sleep(wait * 60)
        problem, missing = None, None
        if not run("make_paper.py", 840):
            problem = "The paper could not be made. See daily.log."
        else:
            missing = gaps(cfg)
            # A second copy is only worth sending when it is complete, or when it is the last chance and better.
            better = sent is not None and (not missing or wait == REPAIRS[-1] and len(missing) < len(sent))
            if sent is None or better:
                if run("send.py", 240, *(["--again"] if better else [])):
                    sent = missing
                else:
                    problem = "The paper was made but could not be emailed. See daily.log."
        if not wait or not armed or (sent is not None and not reported):        # one alert, cleared if a later try works
            reported = sent is not None
            armed = report(cfg, problem if sent is None else None)
        if sent is not None and not sent:
            break
    if not armed:
        print("Tomorrow's alarm could not be set")
    sys.exit(0 if sent is not None and armed else 1)


if __name__ == "__main__":
    main()
