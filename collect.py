"""Plain-code collectors, no AI. Every source runs at the same time; one that fails is reported, not fatal."""
import html, re, ssl, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json

import certifi
from defusedxml import ElementTree

MAX_BYTES = 8_000_000
TLS = ssl.create_default_context(cafile=certifi.where())     # some Python installs have no certificates of their own


WAITS = (5, 15, 30, 60, 60)
RETRY_UNTIL = time.monotonic() + 240        # shared by every source, so a long outage cannot use up the whole run


def fetch(url, accept="*/*"):
    """Tries again after network trouble, a busy server or a rate limit. Other refusals are final."""
    req = urllib.request.Request(url, headers={"User-Agent": "the-brief/1.0", "Accept": accept})
    for wait in (*WAITS, None):
        try:
            with urllib.request.urlopen(req, timeout=15, context=TLS) as r:
                return r.read(MAX_BYTES)
        except (OSError, HTTPException) as err:
            final = isinstance(err, urllib.error.HTTPError) and err.code != 429 and err.code < 500
            if final or wait is None or time.monotonic() + wait > RETRY_UNTIL:
                raise
        time.sleep(wait)


def clean(text, limit):
    text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def when(text):
    try:
        d = parsedate_to_datetime(text.strip())
    except (TypeError, ValueError):
        d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def read_feed(feed, now):
    google = feed["outlet"] == "Google News"
    out = []
    for item in ElementTree.fromstring(fetch(feed["url"])).iter("item"):
        get = lambda tag: (item.findtext(tag) or "").strip()
        try:
            published = when(get("pubDate"))
        except ValueError:
            continue
        hours = 24 if feed["topic"] == "world" else 48
        url, title = get("link"), clean(get("title"), 200)
        if not title or len(url) > 2000 or not re.match(r"https?://", url) or not timedelta(hours=-1) < now - published < timedelta(hours=hours):
            continue
        outlet = feed["outlet"]
        if google:
            outlet = clean(get("source"), 40) or outlet
            title = title.removesuffix(f" - {outlet}")
        out.append({"topic": feed["topic"], "outlet": outlet, "title": title, "url": url,
                    "summary": "" if google else clean(get("description"), 400),
                    "published": published.astimezone(timezone.utc).isoformat(), "configured": not google})
    out.sort(key=lambda x: x["published"], reverse=True)
    return out[:15 if google else 20]


def weather(cfg, tz, today):
    point = json.loads(fetch(f"https://api.weather.gov/points/{cfg['latitude']},{cfg['longitude']}"))["properties"]
    periods = json.loads(fetch(point["forecastHourly"]))["properties"]["periods"]
    rows = [(datetime.fromisoformat(p["startTime"]).astimezone(tz), p) for p in periods]
    rows = [(t, p) for t, p in rows if t.date() == today]
    if not rows:
        raise ValueError("no forecast for today")
    temps = [p["temperature"] for _, p in rows]
    hours = [{"hour": t.hour, "temp_f": p["temperature"]} for t, p in rows if t.hour in (8, 11, 14, 17, 20)]
    midday = min(rows, key=lambda r: abs(r[0].hour - 13))[1]
    def clock(key):
        at = (point.get("astronomicalData") or {}).get(key)
        return datetime.fromisoformat(at).astimezone(tz).strftime("%I:%M %p").lstrip("0").lower() if at else "n/a"
    return {"now_f": temps[0], "high_f": max(temps), "low_f": min(temps),
            "rain_pct": max(p["probabilityOfPrecipitation"]["value"] or 0 for _, p in rows),
            "sky": clean(midday["shortForecast"], 23), "sunrise": clock("sunrise"), "sunset": clock("sunset"),
            "hours": hours or [{"hour": t.hour, "temp_f": p["temperature"]} for t, p in rows[::3][:5]]}


def collect(cfg, tz, printed):
    now = datetime.now(timezone.utc)
    today = now.astimezone(tz).date()
    notices, news, seen = [], [], set(printed)
    with ThreadPoolExecutor(16) as pool:
        sky = pool.submit(weather, cfg, tz, today)
        feeds = [(f, pool.submit(read_feed, f, now)) for f in cfg["feeds"]]
        for feed, job in feeds:
            try:
                items = job.result()
            except Exception as err:
                notices.append(f"{feed['outlet']} did not load")
                print(f"  {feed['outlet']}: {type(err).__name__}: {err}")
                continue
            for x in items:
                key = re.sub(r"\W+", "", x["title"].lower())
                if x["url"] in seen or (x["outlet"], key) in seen:
                    continue
                seen |= {x["url"], (x["outlet"], key)}
                news.append({"id": f"n{len(news) + 1}", **x})
        try:
            conditions = sky.result()
        except Exception as err:
            conditions = None
            notices.append("Weather did not load")
            print(f"  Weather: {type(err).__name__}: {err}")
    return {"date": today.isoformat(), "weather": conditions, "news": news, "notices": notices}
