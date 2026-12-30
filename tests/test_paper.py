"""Run with:  python -m unittest discover tests      No network, accounts or AI needed."""
import copy, json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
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
            return words, notes, json.loads((Path(out) / "taps.json").read_text())

    def test_sample_fits_without_trimming(self):
        words, notes, taps = self.paper()
        self.assertEqual(notes, [])
        self.assertLess(words, render.MAX_WORDS)
        self.assertIn("resume", [t["action"] for t in taps["pages"][-1]["taps"]])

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
            e["back"]["book"] = None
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
        self.assertEqual(edit.problems(draft, items, None), [])
        draft["lead"]["source_ids"] = ["n1", "n2"]
        self.assertTrue(edit.problems(draft, items, None))
        draft["lead"]["source_ids"] = ["n1", "n2", "n99"]
        self.assertTrue(edit.problems(draft, items, None))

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
                html = back.get_template("back.html").render(e={**SAMPLE, "joke": joke}, day=1, short_date="Monday, Jan 1",
                                                             text_scale=1, font_url=(ROOT / "templates/fonts/Inter.woff2").as_uri())
                file = Path(out) / "back.html"
                file.write_text(html, encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()
