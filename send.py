#!/usr/bin/env python3
"""Email today's paper to the Kindle.

    python send.py --setup    ask for the sending address and its app password, check them, and save them here
    python send.py            send today's paper once (run every morning after the paper is made)
    python send.py --again    send it even if it was already sent
    python send.py --dry-run  build the email and show it without sending
"""
import argparse, getpass, json, os, smtplib, ssl, subprocess, sys, time, tomllib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

import certifi

HERE = Path(__file__).resolve().parent
SECRETS, SENT = HERE / "secrets.json", HERE / "sent.txt"
HOST = ("smtp.gmail.com", 465)


def lock(path):
    """Only this user, administrators and Windows itself may read the file."""
    if os.name == "nt":
        user = subprocess.run(["whoami.exe"], check=True, capture_output=True, text=True).stdout.strip()
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F", "*S-1-5-18:F", "*S-1-5-32-544:F"],
                       check=True, capture_output=True)
    else:
        path.chmod(0o600)


def connect(login):
    s = smtplib.SMTP_SSL(*HOST, timeout=30, context=ssl.create_default_context(cafile=certifi.where()))
    s.login(login["from"], login["app_password"])
    return s


def setup():
    address = input("Gmail address to send from: ").strip()
    secret = "".join(getpass.getpass("App password (16 letters, nothing shows as you type): ").split())
    login = {"from": address, "app_password": secret}
    try:
        connect(login).quit()
    except smtplib.SMTPAuthenticationError:
        sys.exit("Google refused that address or app password. Nothing was saved.")
    except (OSError, smtplib.SMTPException) as err:
        sys.exit(f"Could not sign in ({err}). Check the address and app password. Nothing was saved.")
    SECRETS.touch()
    lock(SECRETS)
    SECRETS.write_text(json.dumps(login), encoding="utf-8")
    print("It works, and is saved for the morning run. No email was sent.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("--setup", "--again", "--dry-run"):
        ap.add_argument(flag, action="store_true")
    a = ap.parse_args()
    if a.setup:
        return setup()
    cfg = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    today = datetime.now(ZoneInfo(cfg["timezone"])).date().isoformat()
    pdf = HERE / "papers" / today / "paper.pdf"
    if not pdf.exists():
        sys.exit("Not sent: there is no paper for today.")
    if SENT.exists() and SENT.read_text().strip() == today and not (a.again or a.dry_run):
        return print("Not sent: today's paper was already sent.")
    login = json.loads(SECRETS.read_text(encoding="utf-8")) if SECRETS.exists() else None
    if not login and not a.dry_run:
        return print("Not sent: email is not set up yet (send.py --setup).")

    msg = EmailMessage()
    msg["From"] = login["from"] if login else "not-set-up@example.com"
    msg["To"] = cfg["kindle_email"]
    msg["Subject"] = f"The Brief {today}"
    msg.set_content("Today's paper is attached.")
    msg.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf", filename=f"The Brief - {today}.pdf")
    if a.dry_run:
        part = next(msg.iter_attachments())
        return print(f"Would send {part.get_filename()} ({pdf.stat().st_size // 1024} KB) to {msg['To']}")
    for attempt in range(3):
        try:
            with connect(login) as s:
                s.send_message(msg)
            break
        except smtplib.SMTPAuthenticationError:
            sys.exit("Not sent: Google refused the app password. Run send.py --setup again.")
        except (OSError, smtplib.SMTPException) as err:
            if attempt == 2:
                sys.exit(f"Not sent: {type(err).__name__}: {err}")
            time.sleep(20)
    SENT.write_text(today)
    print(f"Sent to {msg['To']}")


if __name__ == "__main__":
    main()
