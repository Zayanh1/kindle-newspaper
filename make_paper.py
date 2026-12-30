#!/usr/bin/env python3
"""Make today's paper: collect, edit, render.   python make_paper.py [--reuse]

--reuse skips collecting and editing, and renders today's saved edition again.
"""
import argparse, json, re, shutil, time, tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from accounts import read_calendar, read_mail
from collect import collect
from edit import edit, personal
from lock import only_one
from render import render
from stocks import session_label, stocks

HERE = Path(__file__).resolve().parent
KEEP = 7


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def markets(market, picks):
    """Prices come from the quotes. Only the headlines come from the edit."""
    quotes = {q["ticker"]: q for q in market["quotes"]}
    if not picks or not picks["stocks"]:
        top = sorted(quotes.values(), key=lambda q: -abs(q["change_pct"]))[:4]
        picks = {"stocks": [{"ticker": q["ticker"], "headline": "No headline today."} for q in top],
                 "more_headlines": [], "stocks_summary": "Biggest moves today.", "worth_knowing": "No stock headlines today."}
    return {"session": session_label(market["quotes"]), "note": "Yahoo Finance", "summary": picks["stocks_summary"],
            "holdings": [{"ticker": x["ticker"], "change_pct": quotes[x["ticker"]]["change_pct"],
                          "trend": quotes[x["ticker"]]["trend"], "reason": x["headline"]} for x in picks["stocks"]],
            "list_title": "MORE HEADLINES",
            "coming_up": [{"when": x["ticker"], "what": x["text"]} for x in picks["more_headlines"]],
            "worth_knowing": picks["worth_knowing"]}


def make(cfg, tz, state, papers, start):
    today = datetime.now(tz).date()
    # Skip stories from earlier papers, but only papers that were really sent (if sending is set up at all).
    sent = (HERE / "sent.txt").read_text().split() if (HERE / "sent.txt").exists() else list(state["printed"])
    printed = [u for day, urls in state["printed"].items() if day != today.isoformat() and day in sent for u in urls]
    off = {k: "Not connected yet." for k in cfg["not_connected"]}
    notices = []

    def attempt(key, name, job, empty):
        if key in off:
            return empty
        try:
            return job.result()
        except Exception as err:
            print(f"  {name}: {type(err).__name__}: {err}")
            off[key] = "Did not load today."
            notices.append(f"{name} did not load")
            return empty

    with ThreadPoolExecutor(4) as pool:
        news_job = pool.submit(collect, cfg, tz, printed)
        stock_job = pool.submit(stocks, cfg["tickers"], printed)
        day_job = pool.submit(read_calendar, today, tz) if "calendar" not in off else None
        mail_job = pool.submit(read_mail) if "gmail" not in off else None
        raw = news_job.result()
        market, stock_notes = attempt("markets", "Stocks", stock_job, (None, []))
        if not market and "markets" not in off:
            off["markets"] = "Did not load today."
        print(f"Collected {len(raw['news'])} news items and {len(market['news']) if market else 0} stock items "
              f"in {time.monotonic() - start:.0f}s")
        edit_job = pool.submit(edit, raw["news"], market, cfg["model"])
        events, tomorrow = attempt("calendar", "Calendar", day_job, ([], []))
        mail, more = attempt("gmail", "Gmail", mail_job, ([], False))
        if more:
            notices.append("Only the newest 50 emails were read")
        longs = [x for x in events + tomorrow if len(x["title"]) > 16]
        replies = []
        try:
            replies, short = personal(mail, [x["title"] for x in longs], cfg["model"])
            for x, title in zip(longs, short):
                x["title"] = title
        except RuntimeError as err:
            print(f"  personal edit: {err}")
            if mail:
                off["gmail"] = "Did not load today."
                notices.append("Mail was not sorted")
        stories, note = edit_job.result()

    folder = papers / raw["date"]
    folder.mkdir(exist_ok=True)
    save(folder / "raw.json", {**raw, "market": market})        # news and prices only, never mail or events
    jokes = json.loads((HERE / "jokes.json").read_text(encoding="utf-8"))
    first = datetime.fromisoformat(raw["date"]).toordinal() * 4       # four a day, in order
    joke, *more_jokes = [jokes[(first + i) % len(jokes)] for i in range(4)]
    issue = state["issues"].get(raw["date"]) or max(state["issues"].values(), default=0) + 1
    edition = {
        "date": raw["date"], "issue": issue, "minutes": 1, "label": "Morning edition",
        "notices": (raw["notices"] + stock_notes + notices + ([note] if note else []))[:8], "missing": off,
        "joke": joke, "more_jokes": more_jokes,
        "weather": raw["weather"],
        "schedule": {"events": events, "free_block_use": None, "tomorrow": tomorrow, "due_soon": None},
        "focus": None, "projects": [{"id": f"project-{i}", "title": x} for i, x in enumerate(cfg.get("projects", [])[:20], 1)], "replies": replies,
        "lead": stories["lead"], "world": stories["world"], "tech": stories["tech"], "security": stories["security"],
        "markets": markets(market, stories["stocks"]) if market else None,
        "back": {"goal": stories["goal"], "curious": stories["curious"]}}
    parts = [edition[k] for k in ("lead", "world", "tech", "security", "markets", "replies", "back")]
    edition["minutes"] = max(1, round(len(json.dumps(parts, ensure_ascii=False).split()) / 200))
    save(folder / "edition.json", edition)
    print(f"Edited at {time.monotonic() - start:.0f}s")
    links = {x["id"]: x["url"] for x in market["news"]} if market else {}
    picks = stories["stocks"] or {"stocks": [], "more_headlines": []}
    cited = [i for x in picks["stocks"] for i in x["source_ids"]] + [x["source_id"] for x in picks["more_headlines"]]
    return folder, edition, [links[i] for i in cited]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    with only_one():
        paper(a)


def paper(a):
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    tz = ZoneInfo(cfg["timezone"])
    papers = HERE / "papers"
    papers.mkdir(exist_ok=True)
    state_file = HERE / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {"issues": {}, "printed": {}}
    start = time.monotonic()
    if a.reuse:
        folder = max(p for p in papers.iterdir() if (p / "edition.json").exists())
        stock_links = []
        edition = json.loads((folder / "edition.json").read_text(encoding="utf-8"))
    else:
        folder, edition, stock_links = make(cfg, tz, state, papers, start)
    count, notes = render(edition, folder)

    used = [x["url"] for x in (edition["lead"] or {"sources": []})["sources"]]
    used += [x[k]["url"] for x in edition["world"] + edition["tech"] + edition["security"] for k in ("source", "also") if k in x]
    state["issues"][edition["date"]] = edition["issue"]
    if not a.reuse:
        # Today's paper may already have gone out with other stories, so remember both.
        state["printed"][edition["date"]] = sorted({*state["printed"].get(edition["date"], []), *used, *stock_links})
    for k in state:
        state[k] = {d: state[k][d] for d in sorted(state[k])[-KEEP * 2:]}
    save(state_file, state)
    dated = sorted(p for p in papers.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d", p.name))
    for old in dated[:-KEEP]:
        shutil.rmtree(old)
    print(f"Paper ready in {folder} ({count} words, {time.monotonic() - start:.0f}s)")
    for n in notes:
        print("  note:", re.sub(r"(shortened|no room): .*", r"\1", n, flags=re.S))      # no titles or email text in the log


if __name__ == "__main__":
    main()
