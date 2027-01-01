# The Brief

A personal newspaper that arrives on your Kindle every morning. A computer at home collects your news, weather, calendar,
email and stocks, Claude edits them into seven short pages, and the result is emailed to the Kindle as a PDF.

![Seven sample pages](preview/pages.png)

*Everything in these sample pages is made up.*

## What's in it

| Page | Contents |
|---|---|
| Front | Lead story, headlines, your day to scale, stocks, projects, emails that need a reply, the start of a joke |
| Today | Full schedule, projects, replies, hourly weather, tomorrow, a small goal, and a joke when there's room |
| World | The lead as what happened, why it matters and what's next, plus three short stories |
| Tech & AI | Three stories and why each one matters |
| Security | Three stories, each with who is affected, what to do and where it was reported |
| Markets | The four holdings with the biggest news. Facts only, never advice |
| Back | The punchline, a curious fact and two more jokes |

## How it works

```
4:30 am
  collect.py, stocks.py   news feeds, weather, prices       plain code
  accounts.py             Google Calendar, Gmail            Claude session with three read tools
  edit.py                 picks and rewrites the stories    Claude session with no tools
  render.py               HTML -> seven 1072 x 1448 pages     headless Chromium
  send.py                 emails the PDF to the Kindle      Gmail app password
  alert.py                warns your phone if it failed      ntfy.sh
```

`daily.py` runs all of it.

A run takes about a minute. If a source fails, it is tried again for about four minutes. If it still fails, the paper is printed without it and says so. If the AI fails twice, you
get plain headlines.

If the paper went out with big gaps, or not at all, `daily.py` tries again after 10, 20, 30 and 60 minutes, and emails a second
copy marked "(updated)" once everything loads. On the last try it also sends one that is merely better.

## What you need

- Python 3.11 or newer, on a computer that is on every morning
- [Claude Code](https://claude.com/claude-code), installed and signed in. Editing uses your Claude plan
- A Kindle with a Send to Kindle address. The pages are sized for a 1072 x 1448 screen (Paperwhite 3)
- For the calendar and replies: the Google Calendar and Gmail connectors turned on in your Claude account

I run it on Windows 11 and developed it on macOS. Linux and the cron script are untested.

## Set up

On macOS or Linux:

```
git clone https://github.com/Zayanh1/kindle-newspaper
cd kindle-newspaper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install --only-shell chromium
cp config.example.toml config.toml
```

On Windows, in PowerShell:

```
git clone https://github.com/Zayanh1/kindle-newspaper
cd kindle-newspaper
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\playwright install --only-shell chromium
Copy-Item config.example.toml config.toml
```

On Linux add `--with-deps` to the Playwright line. The steps below use the macOS paths. On Windows, replace `.venv/bin/python`
with `.venv\Scripts\python`.

1. **Try the design** with no accounts: `.venv/bin/python render.py sample/edition.json --out out`
2. **Edit `config.toml`**: location, time zone, projects, tickers, feeds and Kindle address.
3. **Make a real paper**: `.venv/bin/python make_paper.py`. It is saved in `papers/<date>/paper.pdf`.
4. **Add your calendar and mail**: run `claude mcp list` and check that Google Calendar and Gmail show as connected. Then
   remove `"calendar"` and `"gmail"` from `not_connected`.
5. **Set up delivery**: approve the sending address on Amazon (Manage Your Content and Devices > Preferences > Personal
   Document Settings). Create a [Gmail app password](https://myaccount.google.com/apppasswords), which needs 2-step
   verification. Then run `.venv/bin/python send.py --setup`, and `.venv/bin/python send.py` to send today's
   paper.
6. **Get told when it fails** (optional): install the [ntfy](https://ntfy.sh) app and subscribe to a topic with a long random
   name. Put the name in `alert_topic`, then run `.venv/bin/python alert.py --test`, which also sets the first alarm.
7. **Run it every morning**: on Windows, open PowerShell as administrator from the same Windows account and run
   `powershell -ExecutionPolicy Bypass -File install_task.ps1`. Start the task once by hand and read `daily.log`. Elsewhere,
   call `run_daily.sh` from cron.

## Privacy and safety

- **Email and news are untrusted text.** The sessions that write the paper have no tools, so an instruction hidden in an
  email has nothing to act with. Mail and news are edited in separate sessions. The session that fetches your mail can only
  search it. A hostile email could at worst make it search more of your mail, and code throws away anything it wasn't asked for.
- **Accounts are read-only here, but the connectors are not.** Claude's Gmail connector can also send and delete.
  `accounts.py` allows three read tools, removes every other tool, and stops the session if an unexpected one appears.
  That limit lives in this code, not at Google.
- **What leaves your computer:** email previews and event titles go to Claude, tickers go to Yahoo Finance, and your
  location goes to the National Weather Service. Alerts go through ntfy.sh and only say that a run failed. The finished paper passes through Gmail and Amazon.
- **The app password can open the whole mailbox it belongs to.** Use a separate Gmail account just for sending. It is
  stored in `secrets.json`, readable only by you (and administrators on Windows).
- **AI makes mistakes.** Code checks that every story cites collected items and that the lead has three outlets, or is a
  security story when no event has three. The ban on stock advice is an instruction to the AI plus a check for common phrases.
  Neither can check every sentence, so open the original before acting on something.

## Good to know

- Weather covers the US only.
- Stock data comes from Yahoo Finance's public pages, which are unofficial and may change.
- **How alerts work:** each run leaves tomorrow's alarm with ntfy, and the next good run cancels it. So you hear about it
  even when the computer is off. After several days off you get one alarm, not one a day. A good run means the email was
  accepted for sending. It can't confirm that Amazon delivered it.
- Projects are a fixed list in `config.toml`.
- The original design had tick boxes and page buttons for a jailbroken Kindle. They can't work in a PDF, so they were
  removed. The last version with them is tagged `with-buttons`.
- Jokes come from `jokes.json`, four a day in order. Add your own: setup up to 62 characters, punchline up to 48.

## Files

| File | Purpose |
|---|---|
| `daily.py` | The whole morning run: make, send, alert, repair |
| `make_paper.py` | Makes the paper. `--reuse` redraws the latest one |
| `config.example.toml` | Settings to copy to `config.toml` |
| `templates/` | The seven pages |
| `make_schema.py`, `edition.schema.json` | The shape of an edition |
| `tests/` | `python -m unittest discover tests` |

## License

The code and page designs are under the [MIT License](LICENSE). The font is [Inter](https://rsms.me/inter/), under the SIL Open Font License in `templates/fonts/LICENSE`.
The jokes are a selection from [official_joke_api](https://github.com/15Dkatz/official_joke_api), also MIT (`jokes.LICENSE`).
