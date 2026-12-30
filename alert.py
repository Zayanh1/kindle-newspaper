"""Phone alerts through ntfy.sh.   python alert.py --test   sends a test notification and sets the first alarm.

After every run, tomorrow's alarm is left with ntfy, to go off at alert_at. The next good run cancels it. So the alarm
also goes off when this computer is off or offline and cannot report anything itself.
"""
import sys, tomllib, urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from collect import TLS

HERE = Path(__file__).resolve().parent


def call(method, topic, name, text=None, **headers):
    req = urllib.request.Request(f"https://ntfy.sh/{topic}/{name}", method=method, headers=headers,
                                 data=text.encode() if text else None)
    with urllib.request.urlopen(req, timeout=15, context=TLS) as r:
        return r.read()


def set_alarm(cfg, day):
    hour, minute = map(int, cfg.get("alert_at", "05:00").split(":"))
    due = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    call("POST", cfg["alert_topic"], f"brief-{due:%Y-%m-%d}", "No paper went out this morning. Check that the computer is on and online.",
         Title="The Brief is late", Priority="high", At=str(int(due.timestamp())))
    return due


def report(cfg, problem=None, now=None):
    """Call once after each run. problem is None when the paper went out. Returns False if tomorrow's alarm is not set."""
    topic = cfg.get("alert_topic")
    if not topic:
        return True
    now = now or datetime.now(ZoneInfo(cfg["timezone"]))
    armed = False
    steps = [("tomorrow's alarm", lambda: set_alarm(cfg, now + timedelta(days=1)))]
    today = f"brief-{now:%Y-%m-%d}"
    if problem:
        steps.append(("the alert", lambda: call("POST", topic, today, problem, Title="The Brief did not go out", Priority="high")))
    else:
        steps.append(("cancelling today's alarm", lambda: call("DELETE", topic, today)))
    for name, step in steps:
        for last in (False, True):
            try:
                step()
                armed = armed or name == "tomorrow's alarm"
                break
            except OSError as err:
                if last:
                    print(f"  ntfy, {name}: {type(err).__name__}: {err}")
    return armed


if __name__ == "__main__":
    if sys.argv[1:] != ["--test"]:
        sys.exit(__doc__)
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    if not cfg.get("alert_topic"):
        sys.exit("Set alert_topic in config.toml first.")
    call("POST", cfg["alert_topic"], "brief-test", "Alerts from The Brief work.", Title="The Brief")
    due = set_alarm(cfg, datetime.now(ZoneInfo(cfg["timezone"])) + timedelta(days=1))
    print(f"Sent a test notification. The alarm is set for {due:%A at %H:%M}, unless a paper goes out first.")
