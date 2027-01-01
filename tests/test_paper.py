"""Run with:  python -m unittest discover tests      No network, accounts or AI needed."""
import contextlib, copy, io, json, re, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import jsonschema
from PIL import Image

import edit
import render

SAMPLE = json.loads((ROOT / "sample/edition.json").read_text(encoding="utf-8"))
LONG = "Extraordinarily complicated international negotiations " * 7


class Pages(unittest.TestCase):
    def paper(self, change=lambda e: None, **options):
        edition = copy.deepcopy(SAMPLE)
        change(edition)
        with tempfile.TemporaryDirectory() as out:
            words, notes = render.render(edition, out, **options)
            sizes = set()
            for p in Path(out).glob("*.png"):
                with Image.open(p) as image:
                    sizes.add(image.size)
            self.assertEqual(sizes, {(1072, 1448)})
            self.assertEqual(len(list(Path(out).glob("*.png"))), 7)
            return words, notes

    def test_sample_fits_without_trimming(self):
        words, notes = self.paper()
        self.assertEqual(notes, [])
        self.assertLess(words, render.MAX_WORDS)

    def test_long_text_and_busy_day(self):
        def change(e):
            e["lead"].update(title=LONG[:70], summary=LONG[:330], what_happened=LONG[:170])
            for x in e["world"]:
                x.update(title=LONG[:60], text=LONG[:220])
            for x in e["tech"]:
                x.update(title=LONG[:60], front=LONG[:24], text=LONG[:360], why_it_matters=LONG[:170])
            e["projects"] = [{"id": f"p{i}", "title": LONG[:80]} for i in range(6)]
            e["focus"] = None
            for x, c in zip(e["markets"]["holdings"], (-12.4, -3.1, 0, 8.7)):
                x["change_pct"] = c
            e["schedule"]["events"] = [{"title": LONG[:60], "start": f"{h:02d}:00", "end": f"{h:02d}:45"} for h in range(5, 23)]
        self.assertTrue(self.paper(change)[1])

    def test_nothing_loaded(self):
        def change(e):
            e.update(weather=None, focus=None, lead=None, markets=None, projects=[], replies=[], world=[], tech=[], security=[],
                     notices=["Gmail did not load"], missing={"gmail": "Did not load today."})
            e["schedule"] = {"events": [], "free_block_use": None, "tomorrow": [], "due_soon": None}
        self.paper(change)

    def test_larger_text(self):
        self.paper(text_scale=1.1)

    def test_bad_id_is_refused(self):
        with self.assertRaises(jsonschema.ValidationError):
            self.paper(lambda e: e["projects"][0].update(id="../etc"))


class Editing(unittest.TestCase):
    def test_lead_needs_three_outlets_and_known_ids(self):
        items = {f"n{i}": {"topic": "tech" if i == 5 else "security" if i > 5 else "world", "outlet": f"Outlet {i}", "configured": True} for i in range(1, 9)}
        draft = {"lead_is_security": False, "lead": {"source_ids": ["n1", "n2", "n3"]},
                 "world": [{"source_ids": ["n4"]}], "tech": [{"source_ids": ["n5"]}], "security": [{"source_ids": ["n6"]}]}
        self.assertEqual(edit.problems(draft, items), [])
        draft["lead"]["source_ids"] = ["n1", "n2"]
        self.assertTrue(edit.problems(draft, items))
        draft["lead"]["source_ids"] = ["n1", "n2", "n99"]
        self.assertTrue(edit.problems(draft, items))

    def test_no_news_skips_the_ai(self):
        stories, note = edit.edit([], None, "no-such-model")
        self.assertEqual((stories["lead"], stories["world"], note), (None, [], "No news loaded"))


class Jokes(unittest.TestCase):
    def test_every_joke_fits(self):
        from playwright.sync_api import sync_playwright
        jokes = json.loads((ROOT / "jokes.json").read_text(encoding="utf-8"))
        back = render.Environment(loader=render.FileSystemLoader(ROOT / "templates"), autoescape=True, trim_blocks=True)
        with sync_playwright() as p, tempfile.TemporaryDirectory() as out:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": render.W, "height": render.H})
            for joke in jokes:
                html = back.get_template("back.html").render(e={**SAMPLE, "joke": joke, "more_jokes": [joke] * 3}, day=1, short_date="Monday, Jan 1",
                                                             text_scale=1, font_url=(ROOT / "templates/fonts/Inter.woff2").as_uri())
                file = Path(out) / "back.html"
                small = back.from_string("{% import 'macros.html' as m %}{{ m.joke(0, 0, 494, 265, j) }}").render(j=joke, text_scale=1)
                file.write_text(html + small, encoding="utf-8")
                page.goto(file.as_uri())
                page.evaluate("document.fonts.load('700 30px Inter')")
                self.assertEqual([n for n in page.evaluate(render.FIT_JS) if joke["setup"] in n], [], joke)
            browser.close()


class Alerts(unittest.TestCase):
    def calls(self, problem):
        import alert
        seen, real = [], alert.call
        alert.call = lambda method, topic, name, text=None, **h: seen.append((method, name, h.get("At")))
        try:
            now = datetime(2026, 3, 7, 4, 31, tzinfo=ZoneInfo("America/New_York"))      # the clocks change that night
            alert.report({"timezone": "America/New_York", "alert_topic": "t", "alert_at": "05:00"}, problem, now)
        finally:
            alert.call = real
        return seen

    def test_alarm_is_set_for_tomorrow_and_cancelled_today(self):
        five = str(int(datetime(2026, 3, 8, 5, tzinfo=ZoneInfo("America/New_York")).timestamp()))
        self.assertEqual(self.calls(None), [("POST", "brief-2026-03-08", five), ("DELETE", "brief-2026-03-07", None)])
        self.assertEqual(self.calls("broken"), [("POST", "brief-2026-03-08", five), ("POST", "brief-2026-03-07", None)])

    def test_unreachable_ntfy_is_a_failed_run(self):
        import alert
        with mock.patch.object(alert, "call", side_effect=OSError("down")), contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(alert.report({"timezone": "America/New_York", "alert_topic": "t"}))
        self.assertTrue(alert.report({"timezone": "America/New_York"}))         # alerts are optional


class Calendar(unittest.TestCase):
    def read(self, day, *events):
        """Runs the real reader on made-up connector replies. Each event is (title, start, end)."""
        import accounts
        tz = ZoneInfo("America/New_York")
        def fetch(kind, instruction, stop):
            window = dict(re.findall(r"(startTime|endTime) (\S+?),", instruction))
            items = [{"summary": t, "start": {"dateTime": a}, "end": {"dateTime": b}} for t, a, b in events]
            return [{"tool": "list_calendars", "input": {}, "error": False, "reply": json.dumps({"calendars": [{"id": "me"}]})},
                    {"tool": "list_events", "input": {"calendarId": "me", **window}, "error": False,
                     "reply": json.dumps({"accessRole": "owner", "events": items, **self.extra})}], ""
        with mock.patch.object(accounts, "fetch", fetch):
            return accounts.read_calendar(date.fromisoformat(day), tz)
    extra = {}

    def test_times_are_exact(self):
        today, tomorrow = self.read("2026-12-30", ("Short", "2026-12-30T09:00:00-05:00", "2026-12-30T09:05:00-05:00"),
                                    ("Late", "2026-12-30T23:55:00-05:00", "2026-12-31T00:00:00-05:00"),
                                    ("  ", "2026-12-30T10:00:00-05:00", "2026-12-30T11:00:00-05:00"),
                                    ("Same", "2026-12-30T12:00:00-05:00", "2026-12-30T12:30:00-05:00"),
                                    ("Same", "2026-12-30T12:00:00-05:00", "2026-12-30T13:00:00-05:00"))
        self.assertEqual([(e["title"], e["start"], e["end"]) for e in today],
                         [("Short", "09:00", "09:05"), ("Busy", "10:00", "11:00"), ("Same", "12:00", "12:30"), ("Same", "12:00", "13:00"), ("Late", "23:55", "24:00")])
        self.assertEqual(tomorrow, [])

    def test_the_hour_that_happens_twice(self):
        today, _ = self.read("2026-11-01", ("Across", "2026-11-01T01:50:00-04:00", "2026-11-01T01:10:00-05:00"),
                             ("Meet", "2026-11-01T01:15:00-04:00", "2026-11-01T01:30:00-04:00"),
                             ("Meet", "2026-11-01T01:15:00-05:00", "2026-11-01T01:30:00-05:00"))
        self.assertEqual(sorted((e["title"], e["start"], e["end"]) for e in today),
                         [("Across", "01:50", "02:10"), ("Meet", "01:15", "01:30"), ("Meet", "01:15", "01:30")])

    def test_more_pages_are_not_ignored(self):
        self.extra = {"nextPageToken": "x"}
        with self.assertRaises(RuntimeError):
            self.read("2026-12-30")

    def test_longest_free_counts_the_whole_day(self):
        self.assertEqual(render.longest_free([{"a": 600, "b": 630}], 480, 1140), (630, 1140))
        self.assertEqual(render.longest_free([{"a": 960, "b": 1140}], 480, 1140), (480, 960))
        self.assertIsNone(render.longest_free([{"a": 480, "b": 1140}], 480, 1140))


class AccountSession(unittest.TestCase):
    def run_session(self, *lines):
        import accounts
        tools = accounts.READ["gmail"]
        code = "import sys\nsys.stdin.read()\nfor l in " + repr([json.dumps(x) for x in (
            {"type": "system", "subtype": "init", "tools": tools}, *lines)]) + ": print(l, flush=True)"
        real = subprocess.Popen
        with mock.patch.object(accounts.shutil, "which", return_value="claude"), \
             mock.patch.object(accounts.subprocess, "Popen", lambda cmd, **k: real([sys.executable, "-c", code], **k)):
            return accounts.session("gmail", "x", "m", 20)

    def use(self, name):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": name, "input": {}}]}}

    def test_only_finished_sessions_with_known_tools_count(self):
        import accounts
        good, done = self.use(accounts.READ["gmail"][0]), {"type": "result", "result": "DONE", "is_error": False}
        self.assertEqual(len(self.run_session(good, done)[0]), 1)
        for lines in ((good,), (good, {**done, "is_error": True}), (self.use("mcp__other__search_threads"), done)):
            with self.assertRaises(RuntimeError):
                self.run_session(*lines)

    def test_two_readers_can_add_tools_at_once(self):
        import accounts
        with tempfile.TemporaryDirectory() as d, mock.patch.object(accounts, "DENY", Path(d) / "deny.json"):
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda i: accounts.denied_tools([f"t{i}"]), range(40)))
            self.assertEqual(len(accounts.denied_tools()), 40)


class Retries(unittest.TestCase):
    def fetch(self, *results, until=1e12):
        import collect
        with mock.patch.object(collect.urllib.request, "urlopen", side_effect=results) as opened, \
             mock.patch.object(collect.time, "sleep"), mock.patch.object(collect, "RETRY_UNTIL", until):
            try:
                return collect.fetch("https://example.com"), opened.call_count
            except OSError:
                return None, opened.call_count

    def test_network_trouble_is_tried_again(self):
        from urllib.error import HTTPError, URLError
        down, good = URLError("getaddrinfo failed"), mock.MagicMock()
        good.__enter__.return_value.read.return_value = b"ok"
        status = lambda code: HTTPError("u", code, "x", {}, None)
        self.assertEqual(self.fetch(down, down, good), (b"ok", 3))
        self.assertEqual(self.fetch(status(429), status(503), good), (b"ok", 3))
        self.assertEqual(self.fetch(status(404), good), (None, 1))
        self.assertEqual(self.fetch(*[down] * 9), (None, 6))
        self.assertEqual(self.fetch(down, good, until=0), (None, 1))

    def test_account_connection_is_tried_again_but_a_wrong_tool_is_not(self):
        import accounts, time
        ok = (["call"], "DONE", [])
        with mock.patch.object(accounts.time, "sleep"):
            with mock.patch.object(accounts, "session", side_effect=[accounts.NotReady("x"), ok]):
                self.assertEqual(accounts.fetch("gmail", "x", time.monotonic() + 99), (["call"], "DONE"))
            with mock.patch.object(accounts, "session", side_effect=[RuntimeError("another tool"), ok]) as s:
                with self.assertRaises(RuntimeError):
                    accounts.fetch("gmail", "x", time.monotonic() + 99)
                self.assertEqual(s.call_count, 1)


class Repairs(unittest.TestCase):
    def morning(self, *tries):
        """Each try is the set of gaps, "no paper" or "no email". Returns (emails, alerts, exit code)."""
        import daily
        tries, now, emails, alerts = list(tries), [None], [], []
        def run(script, limit, *options):
            if script == "make_paper.py":
                now[0] = tries.pop(0)
                return now[0] != "no paper"
            emails.append("--again" in options)
            return now[0] != "no email"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "config.toml").write_text("")
            with mock.patch.multiple(daily, HERE=Path(d), run=run, gaps=lambda cfg: set() if now[0] == "no email" else now[0],
                                     report=lambda cfg, problem=None: alerts.append(bool(problem)) or True), \
                 mock.patch.object(daily.time, "sleep"), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as end:
                daily.main()
        return emails, alerts, end.exception.code

    def test_runs_until_complete(self):
        gap, big = {"weather"}, {"weather", "calendar"}
        self.assertEqual(self.morning(set()), ([False], [False], 0))
        self.assertEqual(self.morning(gap, gap, set()), ([False, True], [False], 0))
        self.assertEqual(self.morning(big, big, "no paper", big, gap), ([False, True], [False], 0))
        self.assertEqual(self.morning(gap, gap, gap, gap, gap), ([False], [False], 0))
        self.assertEqual(self.morning("no paper", "no email", set()), ([False, False], [True, False], 0))
        self.assertEqual(self.morning(*["no paper"] * 5), ([], [True], 1))

    def test_what_counts_as_a_gap(self):
        import daily
        today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        def gaps(**change):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(daily, "HERE", Path(d)):
                (Path(d) / "papers" / today).mkdir(parents=True)
                (Path(d) / "papers" / today / "edition.json").write_text(json.dumps({**SAMPLE, "missing": {}, "notices": [], **change}))
                return daily.gaps({"timezone": "America/New_York"})
        self.assertEqual(gaps(), set())
        self.assertEqual(gaps(notices=["BBC did not load"], missing={"gmail": "Not connected yet."}), set())
        self.assertEqual(gaps(weather=None, missing={"gmail": "Did not load today."}), {"weather", "gmail"})
        self.assertEqual(gaps(notices=[f"{i} did not load" for i in range(8)]), {"news"})


class Sending(unittest.TestCase):
    def test_trouble_after_acceptance_does_not_send_again(self):
        import send
        server = mock.Mock()
        server.quit.side_effect = send.smtplib.SMTPServerDisconnected("gone")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "config.toml").write_text('timezone = "America/New_York"\nkindle_email = "a@example.com"\n')
            (d / "secrets.json").write_text('{"from": "b@example.com", "app_password": "x"}')
            today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
            (d / "papers" / today).mkdir(parents=True)
            (d / "papers" / today / "paper.pdf").write_bytes(b"%PDF")
            with mock.patch.multiple(send, HERE=d, SENT=d / "sent.txt", SECRETS=d / "secrets.json", connect=lambda login: server), \
                 contextlib.redirect_stdout(io.StringIO()):
                for _ in range(2):
                    send.send(mock.Mock(again=False, dry_run=False))
            self.assertEqual(server.send_message.call_count, 1)
            self.assertEqual((d / "sent.txt").read_text().split(), [today])


class Fallbacks(unittest.TestCase):
    news = [{"id": f"n{i}", "topic": t, "outlet": f"Outlet {i}", "configured": True, "title": f"Title {i}", "summary": "",
             "url": f"https://example.com/{i}", "published": "x"} for i, t in enumerate(["world"] * 4 + ["tech"] * 3 + ["security"] * 3)]
    quotes = [{"ticker": t, "name": t, "change_pct": 1, "week_pct": 1} for t in "ABCD"]

    def draft(self, **stock):
        story = dict(title="T", front="F", text="X", why_it_matters="Y")
        return {"lead_is_security": False, "lead": dict(kicker="K", title="T", summary="S", what_happened="W", why_it_matters="Y", whats_next="N", source_ids=["n0", "n1", "n2"]),
                "world": [{k: v for k, v in story.items() if k != "why_it_matters"} | {"source_ids": ["n3"]}] * 3,
                "tech": [story | {"source_ids": [f"n{i}"]} for i in (4, 5, 6)],
                "security": [dict(title="T", kind="know", front="F", who="W", do_this="D", why_it_matters="Y", source_ids=[f"n{i}"]) for i in (7, 8, 9)],
                "stocks": [], "more_headlines": [], "stocks_summary": "None.", "worth_knowing": "None.", "worth_knowing_source": "none", "goal": "G", "curious": "C", **stock}

    def run_edit(self, draft, market):
        with mock.patch.object(edit, "ask", return_value=draft), mock.patch.object(edit, "problems", return_value=[]), \
             contextlib.redirect_stdout(io.StringIO()):
            return edit.edit(self.news, market, "m")

    def test_quiet_stock_day_keeps_the_news(self):
        stories, note = self.run_edit(self.draft(), {"quotes": self.quotes, "news": []})
        self.assertEqual((stories["lead"]["title"], stories["stocks"], note), ("T", None, None))

    def test_bad_stock_text_keeps_the_news(self):
        market = {"quotes": self.quotes, "news": [{"id": "s1", "ticker": "A", "title": "x", "summary": "", "published": "x", "url": "https://example.com"}]}
        picks = [{"ticker": t, "headline": "No major headline. Buy A today.", "source_ids": []} for t in "ABCD"]
        stories, note = self.run_edit(self.draft(stocks=picks, worth_knowing_source="s1"), market)
        self.assertEqual((stories["lead"]["title"], stories["stocks"], note), ("T", None, "Stock headlines were left out"))

    def test_plain_headlines_need_no_summary(self):
        self.assertEqual([len(edit.plain(self.news)[k]) for k in ("world", "tech", "security")], [3, 3, 3])

    def test_event_titles_are_never_reworded(self):
        self.assertEqual(edit.shorter("Dentist checkup at Smile Dental", "Dentist checkup"), "Dentist checkup")
        self.assertEqual(edit.shorter("Dentist checkup at Smile Dental", "Lunch cancelled"), "Dentist checkup")

    def test_clean_keeps_to_its_limit(self):
        from collect import clean
        self.assertEqual(len(clean("x" * 90, 40)), 40)

    def test_market_label(self):
        from stocks import session_label
        q = {"last": "2026-12-28T14:00:00-05:00"}
        self.assertEqual(session_label([{**q, "open": True}]), "Monday, so far")
        self.assertEqual(session_label([{**q, "open": False}]), "Monday’s close")


if __name__ == "__main__":
    unittest.main()
