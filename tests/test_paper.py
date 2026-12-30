"""Run with:  python -m unittest discover tests      No network, accounts or AI needed."""
import copy, json, sys, tempfile, unittest
from pathlib import Path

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
            sizes = {Image.open(p).size for p in Path(out).glob("*.png")}
            self.assertEqual(sizes, {(1072, 1448)})
            self.assertEqual(len(list(Path(out).glob("*.png"))), 6)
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
            for x, c in zip(e["markets"]["holdings"], (-12.4, -3.1, 0, 8.7)):
                x["change_pct"] = c
            e["schedule"]["events"] = [{"title": LONG[:60], "start": f"{h:02d}:00", "end": f"{h:02d}:45"} for h in range(5, 23)]
        self.assertTrue(self.paper(change)[1])

    def test_nothing_loaded(self):
        def change(e):
            e.update(weather=None, focus=None, lead=None, markets=None, todos=[], replies=[], world=[], security=[],
                     notices=["Gmail did not load"], missing={"gmail": "Did not load today."})
            e["schedule"] = {"events": [], "free_block_use": None, "tomorrow": [], "due_soon": None}
            e["back"]["book"] = None
        self.paper(change)

    def test_larger_text(self):
        self.paper(text_scale=1.1)

    def test_bad_id_is_refused(self):
        with self.assertRaises(jsonschema.ValidationError):
            self.paper(lambda e: e["todos"][0].update(id="../etc"))


class Editing(unittest.TestCase):
    def test_lead_needs_three_outlets_and_known_ids(self):
        items = {f"n{i}": {"topic": "security" if i > 5 else "world", "outlet": f"Outlet {i}", "configured": True} for i in range(1, 9)}
        draft = {"lead_is_security": False, "lead": {"source_ids": ["n1", "n2", "n3"]},
                 "world": [{"source_ids": ["n4"]}], "security": [{"source_ids": ["n6"]}]}
        self.assertEqual(edit.problems(draft, items, None), [])
        draft["lead"]["source_ids"] = ["n1", "n2"]
        self.assertTrue(edit.problems(draft, items, None))
        draft["lead"]["source_ids"] = ["n1", "n2", "n99"]
        self.assertTrue(edit.problems(draft, items, None))

    def test_no_news_skips_the_ai(self):
        stories, note = edit.edit([], None, "no-such-model")
        self.assertEqual((stories["lead"], stories["world"], note), (None, [], "No news loaded"))


if __name__ == "__main__":
    unittest.main()
