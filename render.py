#!/usr/bin/env python3
"""Turn edition.json into the paper: six grayscale PNGs, taps.json, paper.pdf and paper.zip.

    python render.py sample/edition.json --out out
"""
import argparse, io, json, math, sys, zipfile
from datetime import date
from pathlib import Path

import jsonschema
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PAGES = ["front", "today", "world", "security", "markets", "back"]
W, H = 1072, 1448
MAX_WORDS = 1400
MIN_TAP = 82


def half_up(x):
    return math.floor(x + 0.5)


def mins(clock):
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def span(a, b):
    return f"{hhmm(a)}–{hhmm(b)}"


def length(m):
    h, r = divmod(m, 60)
    return " ".join(x for x in (f"{h}h" if h else "", f"{r}m" if r else "") if x)


# ---------- schedule ----------

FRONT = dict(y0=659, height=484, title_off=-2.2, step=2, first_tick_off=-13.5, always_connect=True,
             pitch=78, before_free=73, after_free=8, free_sizes=[84], free_nudge=0, last=1087, bottom=1157)
TODAY = dict(y0=226, height=814, title_off=-1.2, step=1, first_tick_off=-4.5, always_connect=False,
             pitch=74, before_free=74, after_free=6, free_sizes=[158, 84], free_nudge=-8, last=982, bottom=1052)


def longest_free(events, lo, hi):
    if not events:
        return lo, hi
    best, end = None, events[0]["b"]
    for e in events[1:]:
        if e["a"] - end > (best[1] - best[0] if best else 0):
            best = (end, e["a"])
        end = max(end, e["b"])
    return best


def place(items, cfg):
    """Slide labels down until none collide, then back up from the bottom. False if they cannot fit."""
    def gap(a, b):
        if a["free"]:
            return a["size"] + cfg["after_free"]
        return cfg["before_free"] if b["free"] else cfg["pitch"]
    floor = cfg["y0"]
    for i, it in enumerate(items):
        it["y"] = max(it["want"], floor if i == 0 else items[i - 1]["y"] + gap(items[i - 1], it))
    for i in range(len(items) - 1, -1, -1):
        it = items[i]
        cap = cfg["bottom"] - it["size"] if it["free"] else cfg["last"]
        if i + 1 < len(items):
            cap = min(cap, items[i + 1]["y"] - gap(it, items[i + 1]))
        it["y"] = min(it["y"], cap)
    return not items or items[0]["y"] >= floor


def schedule(events, cfg, warn, known=True):
    ev = sorted(({"title": e["title"], "a": mins(e["start"]), "b": mins(e["end"])} for e in events),
                key=lambda e: (e["a"], e["b"]))
    for e in ev:
        if e["b"] <= e["a"]:
            raise ValueError(f"event ends before it starts: {e['title']}")
    lo = min([8] + [e["a"] // 60 for e in ev])
    hi = max([19] + [math.ceil(e["b"] / 60) for e in ev])
    px, y0 = cfg["height"] / (hi - lo), cfg["y0"]
    Y = lambda m: half_up(y0 + (m - lo * 60) * px / 60)

    # Hour labels: skip hours when the scale shrinks, and always print the last one.
    step = cfg["step"]
    while step * px < 38:
        step += 1
    hours = list(range(lo, hi, step))
    if len(hours) > 1 and (hi - hours[-1]) * px < 38:
        hours.pop()
    hours.append(hi)
    ticks = [{"text": f"{h:02d}:00", "top": Y(h * 60) + (cfg["first_tick_off"] if h == lo else -13.5)} for h in hours]

    blocks = [{"y": Y(e["a"]), "h": max(Y(e["b"]) - Y(e["a"]), 4)} for e in ev]
    splits, end = [], None
    for e in ev:
        if end is not None and e["a"] <= end:
            splits.append(Y(e["a"]))
        end = max(end or 0, e["b"])

    free = longest_free(ev, lo * 60, hi * 60) if known else None
    out = {"y0": y0, "height": cfg["height"], "range": f"{lo:02d}:00–{hi:02d}:00", "ticks": ticks,
           "lines": [Y(h * 60) for h in range(lo + 1, hi)], "blocks": blocks, "splits": splits,
           "free": {"y": Y(free[0]), "h": Y(free[1]) - Y(free[0])} if free else None}

    # Labels. If they cannot all fit, the shortest events lose their label (the bar stays).
    keep = list(ev)
    while True:
        for size in cfg["free_sizes"]:
            items = [{"free": False, "e": e, "at": e["a"], "want": Y(e["a"])} for e in keep]
            if free:
                centre = y0 + ((free[0] + free[1]) / 2 - lo * 60) * px / 60
                items.append({"free": True, "size": size, "at": free[0],
                              "want": half_up(centre - size / 2 + cfg["free_nudge"])})
            items.sort(key=lambda i: (i["at"], i["free"]))
            fits = place(items, cfg)
            if fits:
                break
        if fits:
            break
        drop = min(keep, key=lambda e: (e["b"] - e["a"], -e["a"]))
        keep.remove(drop)
        warn(f"schedule label dropped, no room: {drop['title']}")

    labels, wires, free_box = [], [], None
    for it in items:
        if it["free"]:
            free_box = {"y": it["y"], "h": it["size"], "time": span(*free), "length": length(free[1] - free[0])}
            if cfg["always_connect"]:
                wires.append(f"M195 {math.floor(centre)}H213L230 {it['y'] + 37}")
            continue
        e = it["e"]
        cy = half_up((Y(e["a"]) + Y(e["b"])) / 2)
        labels.append({"title": e["title"], "time": span(e["a"], e["b"]), "top": round(it["y"] + cfg["title_off"], 1)})
        if cfg["always_connect"]:
            wires.append(f"M195 {cy}H205L220 {it['y'] + 18}H230")
        elif it["y"] != it["want"]:
            wires.append(f"M195 {min(cy, it['want'] + 18)}H199L206 {it['y'] + 18}H211")
    return {**out, "labels": labels, "connectors": wires, "free_box": free_box}


# ---------- markets and weather ----------

def points(values, x0, x_span, top, bottom):
    lo, hi = min(values), max(values)
    n = len(values) - 1
    def y(v):
        return round(bottom - (bottom - top) * (v - lo) / (hi - lo)) if hi > lo else (top + bottom) // 2
    return " ".join(f"{round(x0 + x_span * i / n)},{y(v)}" for i, v in enumerate(values))


def market_view(markets):
    """The bars share one scale, and the zero line moves so the tallest rise and deepest fall both fit."""
    if not markets:
        return [], 566, ""
    hs = [dict(h, change_pct=round(h["change_pct"], 1) + 0.0) for h in markets["holdings"]]
    up = max([h["change_pct"] for h in hs] + [0])
    down = max([-h["change_pct"] for h in hs] + [0])
    scale = 277 / (up + down) if up + down else 0
    base = 339 + half_up(up * scale)
    n = len(hs)
    width = (1012 - 12 * (n - 1)) // n
    for i, h in enumerate(hs):
        c = h["change_pct"]
        h["down"] = c < 0
        size = max(half_up(abs(c) * scale), 8)
        h.update(x=30 + i * (width + 12), w=width, bar_h=size,
                 change=("−" if c < 0 else "+" if c > 0 else "") + f"{abs(c):.1f}%",
                 small=points(h["trend"], 4, 92.4, 6, 44), big=points(h["trend"], 3, 184, 4, 52))
        if c < 0:
            h.update(bar_y=base, value_y=round(base + size + 9.1, 1), name_y=round(base - 47.4, 1))
        else:
            h.update(bar_y=base - size, value_y=round(base - size - 60.9, 1), name_y=round(base + 12.6, 1))
    word = ["No", "One", "Two", "Three", "Four"]
    counts = [(sum(h["change_pct"] > 0 for h in hs), "up"), (sum(h["change_pct"] < 0 for h in hs), "down"),
              (sum(h["change_pct"] == 0 for h in hs), "flat")]
    tally = ", ".join(f"{word[c]} {name}" for c, name in counts if c)
    return hs, base, tally[0] + tally[1:].lower()


def weather_bars(weather):
    if not weather:
        return []
    hours = weather["hours"]
    temps = [half_up(h["temp_f"]) for h in hours]
    lo, rng = min(temps), max(temps) - min(temps)
    k = min(5, 95 / rng) if rng else 0
    return [{"x": 290 + 48 * i, "h": 45 + half_up((t - lo) * k), "temp": t, "hour": h["hour"]}
            for i, (h, t) in enumerate(zip(hours, temps))]


# ---------- in the browser ----------

# Text that is too long: first use smaller type, never under the minimum, then cut whole sentences or words.
FIT_JS = r"""() => {
  const notes = [];
  const size = e => parseFloat(getComputedStyle(e).fontSize);
  const cutWords = (e, bad) => {
    let words = e.textContent.trim().split(/\s+/);
    while (bad() && words.length > 1) { words.pop(); e.textContent = words.join(' ').replace(/[\s,;:.\-–]+$/, '') + '…'; }
    while (bad() && e.textContent.length > 2) e.textContent = e.textContent.slice(0, -2) + '…';
  };
  for (const e of document.querySelectorAll('[data-w]')) {
    if (getComputedStyle(e).display === 'inline') e.style.display = 'inline-block';
    const max = +e.dataset.w, min = +e.dataset.min, full = e.textContent;
    const bad = () => e.getBoundingClientRect().width > max;
    while (bad() && size(e) - 1 >= min) e.style.fontSize = (size(e) - 1) + 'px';
    if (bad()) { cutWords(e, bad); notes.push('shortened: ' + full); }
  }
  for (const e of document.querySelectorAll('p[data-h]')) {
    const full = e.textContent, max = +e.dataset.h;
    const bad = () => e.getBoundingClientRect().height > max || e.scrollWidth > e.clientWidth;
    if (!bad()) continue;
    const parts = full.split(/(?<=[.!?]["”’)]*\s+)(?=["“‘]?[A-Z])(?<!\b(?:Dr|Mr|Mrs|Ms|St|Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec|[A-Z])\.\s+)/);
    while (bad() && parts.length > 1) { parts.pop(); e.textContent = parts.join('').trim(); }
    if (bad()) cutWords(e, bad);
    notes.push('shortened: ' + full);
  }
  const q = document.querySelector('[data-quote]');
  if (q) {
    const bad = () => q.scrollWidth > 1017 || q.getBoundingClientRect().height > 450;
    while (bad() && size(q) > 40) q.style.fontSize = (size(q) - 2) + 'px';
    if (bad()) throw new Error('quote does not fit');
  }
  return notes;
}"""

TAPS_JS = r"""() => [...document.querySelectorAll('[data-action]')].map(e => {
  const rect = n => { const r = n.getBoundingClientRect();
    return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.right) - Math.round(r.x), h: Math.round(r.bottom) - Math.round(r.y)}; };
  const box = e.querySelector('[data-box]');
  return {action: e.dataset.action, ...rect(e), ...(box ? {box: rect(box)} : {})};
})"""

WORDS_JS = r"() => document.body.innerText.split(/\s+/).filter(w => /[\p{L}\p{N}]/u.test(w)).length"


def check(edition):
    schema = json.loads((HERE / "edition.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(edition)
    ids = [x["id"] for x in edition["todos"] + ([edition["focus"]] if edition["focus"] else [])]
    if len(ids) != len(set(ids)):
        raise ValueError("two to-dos share an id")


def render(edition, out, text_scale=1.0):
    check(edition)
    if not 1.0 <= text_scale <= 1.2:
        raise ValueError("text_scale must be between 1.0 and 1.2")
    warnings = list(edition["notices"])
    def warn(msg):
        if msg not in warnings:
            warnings.append(msg)

    day = date.fromisoformat(edition["date"])
    holdings, base, tally = market_view(edition["markets"])
    quote = json.loads((HERE / "quotes.json").read_text(encoding="utf-8"))[edition["quote_id"]]
    context = dict(
        e=edition, day=day.day, weekday=day.strftime("%A"), month=day.strftime("%b"), year=day.year,
        short_date=f"{day:%A}, {day:%b} {day.day}", quote={"display": None, **quote},
        front=schedule(edition["schedule"]["events"], FRONT, warn, "calendar" not in edition["missing"]),
        today=schedule(edition["schedule"]["events"], TODAY, warn, "calendar" not in edition["missing"]),
        holdings=holdings, base=base, tally=tally, bars=weather_bars(edition["weather"]),
        text_scale=text_scale, font_url=(HERE / "templates/fonts/Inter.woff2").as_uri())
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True)

    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    images, page_taps, words = [], [], 0
    html = out / ".page.html"
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--font-render-hinting=none", "--disable-lcd-text"])
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for i, name in enumerate(PAGES, 1):
            html.write_text(env.get_template(f"{name}.html").render(context), encoding="utf-8")
            page.goto(html.as_uri())
            if not page.evaluate("document.fonts.load('700 30px Inter').then(() => document.fonts.ready).then(() => document.fonts.check('700 30px Inter'))"):
                raise RuntimeError("Inter did not load")
            for note in page.evaluate(FIT_JS):
                warn(f"{name}: {note}")
            taps = page.evaluate(TAPS_JS)
            for tap in taps:
                if tap["h"] < MIN_TAP or tap["x"] < 0 or tap["y"] < 0 or tap["x"] + tap["w"] > W or tap["y"] + tap["h"] > H:
                    raise RuntimeError(f"bad tap area on {name}: {tap}")
            words += page.evaluate(WORDS_JS)
            image = Image.open(io.BytesIO(page.screenshot())).convert("L")
            assert image.size == (W, H)
            file = f"{i}-{name}.png"
            image.save(out / file, optimize=True)
            images.append(image)
            page_taps.append({"id": name, "image": file, "taps": taps})
        browser.close()
    html.unlink()

    if words > MAX_WORDS:
        warn(f"{words} words, over the {MAX_WORDS} limit")
    (out / "taps.json").write_text(json.dumps(
        {"date": edition["date"], "width": W, "height": H, "pages": page_taps}, indent=1) + "\n")
    images[0].save(out / "paper.pdf", save_all=True, append_images=images[1:], resolution=300, quality=95,
                   title=f"The Brief {edition['date']}")
    with zipfile.ZipFile(out / "paper.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in [t["image"] for t in page_taps] + ["taps.json"]:
            z.write(out / f, f)
    return words, warnings


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("edition")
    ap.add_argument("--out", default="out")
    ap.add_argument("--text-scale", type=float, default=1.0)
    a = ap.parse_args()
    n, notes = render(json.loads(Path(a.edition).read_text(encoding="utf-8")), a.out, a.text_scale)
    print(f"Wrote six pages, taps.json, paper.pdf and paper.zip to {a.out} ({n} words)")
    for note in notes:
        print("note:", note, file=sys.stderr)
