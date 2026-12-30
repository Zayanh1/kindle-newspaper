"""Writes edition.schema.json. Edit the shapes here, then run: python make_schema.py"""
import json
from pathlib import Path

def obj(optional=(), **p):
    return {"type": "object", "additionalProperties": False,
            "required": [k for k in p if k not in optional], "properties": p}
def s(n, **kw): return {"type": "string", "minLength": 1, "maxLength": n, **kw}
def arr(item, lo, hi): return {"type": "array", "items": item, "minItems": lo, "maxItems": hi}
def orNull(x): return {"anyOf": [x, {"type": "null"}]}
num = {"type": "number"}
ident = s(64, pattern="^[A-Za-z0-9_-]+$")
clock = s(5, pattern="^([01][0-9]|2[0-3]):[0-5][0-9]$")
end_clock = s(5, pattern="^(([01][0-9]|2[0-3]):[0-5][0-9]|24:00)$")
source = obj(name=s(40), url=s(2000, pattern="^https?://"))

schema = obj(
    date=s(10, pattern="^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
    issue={"type": "integer", "minimum": 1},
    minutes={"type": "integer", "minimum": 1, "maximum": 30},
    label=s(24),
    notices={**arr(s(90), 0, 8), "description": "One line per collector that failed."},
    missing={**obj(optional=("calendar", "gmail", "markets"),
                   **{k: s(24) for k in ("calendar", "gmail", "markets")}),
             "description": "Sections with no data today, and the words to print in them."},
    joke={**obj(setup=s(62), punchline=s(48)), "description": "From jokes.json, never from the AI."},
    more_jokes={**arr(obj(setup=s(62), punchline=s(48)), 0, 3), "description": "One for Today when it has room, two for the back page."},
    weather=orNull(obj(
        now_f=num, high_f=num, low_f=num,
        rain_pct={"type": "integer", "minimum": 0, "maximum": 100},
        sky=s(24), sunrise=s(8), sunset=s(8),
        hours=arr(obj(hour={"type": "integer", "minimum": 0, "maximum": 23}, temp_f=num), 1, 5))),
    schedule=obj(
        events=arr(obj(title=s(60), start=clock, end=end_clock), 0, 60),
        free_block_use=orNull(s(30)),
        tomorrow=arr(obj(time=clock, title=s(60)), 0, 3),
        due_soon=orNull(obj(title=s(40), when=s(16)))),
    focus=orNull(obj(id=ident, front=s(60), today=s(60))),
    projects={**arr(obj(id=ident, title=s(80)), 0, 20), "description": "Ranked. The front page prints three, Today prints four."},
    replies={**arr(obj(id=ident, **{"from": s(40)}, topic=s(40), due=orNull(s(16)), detail=s(140)), 0, 5),
             "description": "Ranked. The first two are printed."},
    lead=orNull(obj(kicker=s(40), title=s(70), summary=s(330), what_happened=s(170),
                    why_it_matters=s(170), whats_next=s(170), sources=arr(source, 1, 8))),
    world=arr(obj(title=s(60), front=s(24), text=s(220), source=source, also=source, optional=("also", "front")), 0, 3),
    security=arr(obj(title=s(60), kind={"enum": ["patch", "know"]}, front=s(24), who=s(110),
                     do_this=s(110), why_it_matters=s(120), source=source, also=source, optional=("also", "front")), 0, 3),
    tech=arr(obj(title=s(60), front=s(24), text=s(360), why_it_matters=s(170), source=source, also=source, optional=("also", "front")), 0, 3),
    markets=orNull(obj(
        session=s(24), note=s(30), summary=s(50),
        holdings=arr(obj(ticker=s(6, pattern="^[A-Z0-9.-]+$"), change_pct=num,
                         trend=arr(num, 2, 30), reason=s(60)), 1, 4),
        list_title=s(20),
        coming_up=arr(obj(when=s(6), what=s(50)), 0, 3),
        worth_knowing=s(200))),
    back=obj(goal=s(90), curious=s(300)),
)
schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "The Brief edition", **schema}
Path(__file__).with_name("edition.schema.json").write_text(json.dumps(schema, indent=2) + "\n")
