#!/usr/bin/env python3
"""The morning run: make the paper, email it, and raise an alert if either fails."""
import subprocess, sys, tomllib
from pathlib import Path

from alert import report

HERE = Path(__file__).resolve().parent


def run(script):
    return subprocess.run([sys.executable, str(HERE / script)], cwd=HERE).returncode == 0


def main():
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    problem = None
    if not run("make_paper.py"):
        problem = "The paper could not be made. See daily.log."
    elif not run("send.py"):
        problem = "The paper was made but could not be emailed. See daily.log."
    report(cfg, problem)
    sys.exit(1 if problem else 0)


if __name__ == "__main__":
    main()
