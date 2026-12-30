# The Brief

A personal newspaper that arrives on your Kindle every morning. A computer at home collects your news, weather, calendar,
email and stocks, Claude edits them into six short pages, and the result is emailed to the Kindle as a PDF.

![Six sample pages](preview/pages.png)

*Everything in these sample pages is made up.*

## What's in it

| Page | Contents |
|---|---|
| Front | Lead story, headlines, your day to scale, stocks, emails that need a reply |
| Today | Full schedule, replies, hourly weather, tomorrow |
| World | The lead as what happened, why it matters and what's next, plus three short stories |
| Security | Three stories, each with who is affected and what to do |
| Markets | The four holdings with the biggest news. Facts only, never advice |
| Back | A quote, a goal and a curious fact |

## How it works

```
4:30 am
  collect.py, stocks.py   news feeds, weather, prices       plain code
  accounts.py             Google Calendar, Gmail            Claude session with four read tools
  edit.py                 picks and rewrites the stories    Claude session with no tools
  render.py               HTML -> six 1072 x 1448 pages     headless Chromium
  send.py                 emails the PDF to the Kindle      Gmail app password
```

A run takes about 30 seconds. If a source fails, the paper is printed without it and says so. If the AI fails twice, you
get plain headlines.

## What you need

- Python 3.11 or newer, on a computer that is on every morning
- [Claude Code](https://claude.com/claude-code), installed and signed in. Editing uses your Claude plan
- A Kindle with a Send to Kindle address. The pages are sized for a 1072 x 1448 screen (Paperwhite 3)
- For the calendar and replies: the Google Calendar and Gmail connectors turned on in your Claude account

I run it on Windows 11 and developed it on macOS. Linux and the cron script are untested.

## Set up

```
git clone https://github.com/Zayanh1/kindle-newspaper
cd kindle-newspaper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install --only-shell chromium
cp config.example.toml config.toml
```

On Windows use `python` and `.venv\Scripts\` instead of `python3` and `.venv/bin/`. On Linux add `--with-deps` to the
Playwright line.

1. **Try the design** with no accounts: `.venv/bin/python render.py sample/edition.json --out out`
2. **Edit `config.toml`**: location, time zone, tickers, feeds and Kindle address.
3. **Make a real paper**: `.venv/bin/python make_paper.py`. It is saved in `papers/<date>/paper.pdf`.
4. **Add your calendar and mail**: run `claude mcp list` and check that Google Calendar and Gmail show as connected. Then
   remove `"calendar"` and `"gmail"` from `not_connected`.
5. **Set up delivery**: approve the sending address on Amazon (Manage Your Content and Devices > Preferences > Personal
   Document Settings). Create a [Gmail app password](https://myaccount.google.com/apppasswords), which needs 2-step
   verification. Then run `.venv/bin/python send.py --setup`, and `send.py` to send today's paper.
6. **Run it every morning**: on Windows run `install_task.ps1` as administrator. Elsewhere, call `run_daily.sh` from cron.

## Privacy and safety

- **Email and news are untrusted text.** The sessions that read them to write the paper have no tools, so an instruction
  hidden in an email has nothing to act with. Mail and news are edited in separate sessions.
- **Accounts are read-only here, but the connectors are not.** Claude's Gmail connector can also send and delete.
  `accounts.py` allows four read tools, removes every other tool, and stops the session if an unexpected one appears.
  That limit lives in this code, not at Google.
- **What leaves your computer:** email previews and event titles go to Claude, tickers go to Yahoo Finance, and your
  location goes to the National Weather Service. The finished paper passes through Gmail and Amazon.
- **The app password can open the whole mailbox it belongs to.** Use a separate Gmail account just for sending. It is
  stored in `secrets.json`, readable only by you (and administrators on Windows).
- **AI makes mistakes.** Code checks that every story cites collected items and that the lead has three outlets. It can't
  check every sentence, so open the original before acting on something.

## Good to know

- Weather covers the US only.
- Stock data comes from Yahoo Finance's public pages, which are unofficial and may change.
- To-dos have a place on the page but no source yet.
- In the PDF, the tick boxes, page buttons and Resume button don't do anything. `render.py` also writes `taps.json`, which
  maps every button, for a future KOReader plugin on a jailbroken Kindle.
- Add your own quotes to `quotes.json`. The first one is used, and the AI never writes or changes quotes.

## Files

| File | Purpose |
|---|---|
| `make_paper.py` | Runs everything. `--reuse` redraws the latest paper |
| `config.example.toml` | Settings to copy to `config.toml` |
| `templates/` | The six pages |
| `make_schema.py`, `edition.schema.json` | The shape of an edition |
| `tests/` | `python -m unittest discover tests` |

## License

The code and page designs are under the [MIT License](LICENSE). The font is [Inter](https://rsms.me/inter/), under the SIL Open Font License in `templates/fonts/LICENSE`.
