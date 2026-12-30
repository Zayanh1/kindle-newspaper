"""Prices and headlines for the tickers in config.toml, from Yahoo Finance's public pages. No account is used."""
import json, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from zoneinfo import ZoneInfo

from defusedxml import ElementTree

from collect import clean, fetch, when


def quote(ticker):
    r = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1mo&interval=1d"))["chart"]["result"][0]
    closes = [c for c in r["indicators"]["quote"][0]["close"] if c]
    last = datetime.fromtimestamp(r["meta"]["regularMarketTime"], ZoneInfo(r["meta"].get("exchangeTimezoneName") or "America/New_York"))
    hours = (r["meta"].get("currentTradingPeriod") or {}).get("regular") or {"start": 0, "end": 0}
    return {"ticker": ticker, "name": clean(r["meta"].get("longName") or ticker, 60),
            "change_pct": round((closes[-1] / closes[-2] - 1) * 100, 2),
            "week_pct": round((closes[-1] / closes[-6] - 1) * 100, 2) if len(closes) > 5 else None,
            "trend": [round(c, 2) for c in closes[-8:]], "last": last.isoformat(),
            "open": hours["start"] <= last.timestamp() and datetime.now().timestamp() < hours["end"]}


def headlines(ticker, now):
    out = []
    root = ElementTree.fromstring(fetch(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"))
    for item in root.iter("item"):
        get = lambda tag: (item.findtext(tag) or "").strip()
        try:
            published = when(get("pubDate"))
        except ValueError:
            continue
        if get("title") and re.match(r"https?://", get("link")) and timedelta(hours=-1) < now - published < timedelta(hours=36):
            out.append({"ticker": ticker, "title": clean(get("title"), 200), "summary": clean(get("description"), 220),
                        "url": get("link"), "published": published.astimezone(timezone.utc).isoformat()})
    return sorted(out, key=lambda x: x["published"], reverse=True)[:6]


def stocks(tickers, printed):
    """Returns ({quotes, news}, notices)."""
    now, quotes, news, bad, silent = datetime.now(timezone.utc), [], [], [], 0
    with ThreadPoolExecutor(6) as pool:
        jobs = [(t, pool.submit(quote, t), pool.submit(headlines, t, now)) for t in tickers]
        for t, q, h in jobs:
            try:
                quotes.append(q.result())
            except Exception as err:
                bad.append(t)
                print(f"  {t} price: {type(err).__name__}: {err}")
                continue
            try:
                news += [x for x in h.result() if x["url"] not in printed]
            except Exception as err:
                silent += 1
                print(f"  {t} headlines: {type(err).__name__}: {err}")
    for i, x in enumerate(news, 1):
        x["id"] = f"s{i}"
    notices = ["Stock prices did not load"] if not quotes else [f"No price for {', '.join(bad)}"] if bad else []
    if quotes and silent == len(quotes):
        notices.append("Stock headlines did not load")
    return ({"quotes": quotes, "news": news} if quotes else None), notices


def session_label(quotes):
    last = max(quotes, key=lambda q: datetime.fromisoformat(q["last"]))
    day = f"{datetime.fromisoformat(last['last']):%A}"
    return f"{day}, so far" if last["open"] else f"{day}’s close"
