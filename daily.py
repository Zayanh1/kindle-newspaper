#!/usr/bin/env python3
"""The morning run: make the paper, email it, and raise an alert if either fails."""
import subprocess, sys, tomllib
from pathlib import Path

from alert import report

HERE = Path(__file__).resolve().parent


def run(script, limit):
    """The limits add up to less than the 20 minutes Windows allows, so there is always time left to raise the alert."""
    try:
        return subprocess.run([sys.executable, str(HERE / script)], cwd=HERE, timeout=limit).returncode == 0
    except subprocess.TimeoutExpired:
        print(f"{script} was stopped after {limit} seconds")
        return False


def main():
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    problem = None
    if not run("make_paper.py", 840):
        problem = "The paper could not be made. See daily.log."
    elif not run("send.py", 240):
        problem = "The paper was made but could not be emailed. See daily.log."
    armed = report(cfg, problem)
    if not armed:
        print("Tomorrow's alarm could not be set")
    sys.exit(1 if problem or not armed else 0)


if __name__ == "__main__":
    main()
