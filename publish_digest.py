#!/usr/bin/env python3
"""Email the datasets a reviewer has approved with an X, then mark them as sent.

In the Google Sheet, a reviewer puts an X in the "Publish to mailing list?" column.
This script finds every row with an X that has not been sent yet, emails them as
one message to the mailing list, and writes "Sent <date>" in a "Sent to list"
column (created on first use) so the same row is never emailed twice.

Columns are found by their header names, so moving columns around is fine.
Needed headers: Name, Link, Category, Access, Details, Publish to mailing list?

Setup (the same Google service account and Gmail app password as the other scripts)
  export GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/key.json
  export SHEET_ID=...                      # optional, defaults to the review sheet
  export SMTP_USER='sender@gmail.com'      # Gmail account that sends
  export SMTP_PASS='gmail app password'
  export LIST_TO='a@x.org, b@y.edu'        # the mailing list; sent as Bcc so nobody sees the others

Usage
  python publish_digest.py --dry-run   # show the email and the rows, send nothing
  python publish_digest.py             # send it and mark the rows
"""
import argparse
import datetime
import os
import smtplib
import sys
from email.message import EmailMessage

DEFAULT_SHEET_ID = "1nbTdAMphc_MhrRNcTyN9YDU22vcXM3roOytFp9NgDXo"
FLAG = "publish to mailing list?"
SENT = "Sent to list"
NEEDED = ["name", "link", "category", "access", "details", FLAG]


def header_map(header):
    """Header cell text (lowercased, trimmed) -> 0-based column index."""
    return {str(h).strip().lower(): i for i, h in enumerate(header) if str(h).strip()}


def cell(row, idx):
    return row[idx].strip() if idx is not None and idx < len(row) else ""


def parse(values):
    """values: all rows of the sheet, header first. Returns (cols, items).
    Each item is a dict for a row marked X and not yet sent."""
    if not values:
        sys.exit("The sheet is empty.")
    cols = header_map(values[0])
    missing = [h for h in NEEDED if h not in cols]
    if missing:
        sys.exit("Missing column header(s) in the sheet: %s" % ", ".join(missing))
    sent = cols.get(SENT.lower())
    items = []
    for n, row in enumerate(values[1:], start=2):  # n = 1-based sheet row number
        if cell(row, cols[FLAG]).lower() != "x" or cell(row, sent):
            continue
        items.append({"row": n, "name": cell(row, cols["name"]), "url": cell(row, cols["link"]),
                      "category": cell(row, cols["category"]), "access": cell(row, cols["access"]),
                      "bullets": [b.strip() for b in cell(row, cols["details"]).split("•") if b.strip()]})
    return cols, [i for i in items if i["name"]]


def build_email(items):
    n = len(items)
    subject = "New public laparoscopic dataset%s: %s" % (
        "" if n == 1 else "s", items[0]["name"] if n == 1 else "%d added" % n)
    lines = ["%d new public laparoscopic dataset%s added to our list:" % (n, "" if n == 1 else "s"), ""]
    for it in items:
        lines.append("%s (%s)" % (it["name"], it["category"]))
        if it["access"]:
            lines.append("Access: " + it["access"])
        if it["url"]:
            lines.append(it["url"])
        lines += ["  - " + b for b in it["bullets"]]
        lines.append("")
    lines.append("Check each dataset's license and access terms at its source before use.")
    return subject, "\n".join(lines)


def build_html(items, brand="SurgAI Forge", color="#1f4e79", site="https://surgaiforge.org"):
    """Branded HTML issue. Change brand/color to match the site; paste into the newsletter tool."""
    from html import escape as e
    cards = ""
    for it in items:
        bl = "".join("<li>%s</li>" % e(b) for b in it["bullets"])
        link = '<p><a href="%s" style="color:%s">View dataset &rarr;</a></p>' % (e(it["url"]), color) if it["url"] else ""
        cards += ('<div style="border:1px solid #ddd;border-radius:8px;padding:16px;margin:16px 0">'
                  '<h3 style="margin:0 0 4px">%s</h3><div style="color:#666;font-size:13px">%s &middot; %s</div>'
                  '<ul>%s</ul>%s</div>') % (e(it["name"]), e(it["category"]), e(it["access"]), bl, link)
    return ('<html><body style="font-family:Arial,sans-serif;max-width:600px;margin:auto">'
            '<div style="background:%s;color:#fff;padding:20px;font-size:22px;font-weight:bold">%s</div>'
            '<p>New public surgical video datasets this week:</p>%s'
            '<p style="color:#666;font-size:12px">Datasets are released by their authors; check each license and access terms. '
            '<a href="%s">%s</a></p></body></html>') % (color, e(brand), cards, site, site)


def send_digest(user, password, bcc, subject, body, server="smtp.gmail.com", port=465, html=None):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Bcc"], msg["Subject"] = user, user, bcc, subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL(server, port, timeout=30) as s:
        s.login(user, password)
        s.send_message(msg)  # Bcc recipients get the mail; the header is stripped from the message


def a1(row, col):  # row 1-based, col 0-based -> "C7"
    letters, c = "", col + 1
    while c:
        c, r = divmod(c - 1, 26)
        letters = chr(65 + r) + letters
    return "%s%d" % (letters, row)


def mark_sent(ws, cols, header, items, today):
    """Write 'Sent <date>' next to each emailed row; create the header if needed."""
    idx = cols.get(SENT.lower())
    if idx is None:
        idx = len(header)
        if idx >= ws.col_count:
            ws.add_cols(1)
        ws.update(range_name=a1(1, idx), values=[[SENT]])
    for it in items:
        ws.update(range_name=a1(it["row"], idx), values=[["Sent " + today]])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    keyfile = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")
    if not keyfile:
        sys.exit("GOOGLE_SERVICE_ACCOUNT_FILE is not set. See the setup steps at the top of this file.")
    try:
        import gspread
    except ImportError:
        sys.exit("gspread is not installed. Run: pip install gspread")
    ws = gspread.service_account(filename=keyfile).open_by_key(
        os.environ.get("SHEET_ID", DEFAULT_SHEET_ID)).sheet1
    values = ws.get_all_values()
    cols, items = parse(values)
    if not items:
        print("No rows are marked X and unsent. Nothing to email.")
        return
    subject, body = build_email(items)
    with open("newsletter.html", "w", encoding="utf-8") as f:
        f.write(build_html(items))
    if a.dry_run:
        print("Rows to send: %s\n\nSubject: %s\n\n%s" % ([i["row"] for i in items], subject, body))
        return
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    bcc = os.environ.get("LIST_TO") or os.environ.get("EMAIL_TO")  # no list yet -> send the issue to the reviewers
    if not (user and pw and bcc):
        sys.exit("Set SMTP_USER, SMTP_PASS and LIST_TO. See the setup steps at the top of this file.")
    try:
        send_digest(user, pw, bcc, subject, body, html=build_html(items))
    except smtplib.SMTPAuthenticationError:
        sys.exit("Gmail refused the login. Use an App Password and check SMTP_USER.")
    except (smtplib.SMTPException, OSError) as exc:
        sys.exit("Could not send the email: %s" % exc)
    try:
        mark_sent(ws, cols, values[0], items, datetime.date.today().isoformat())
    except Exception as exc:  # the email already went out; say so loudly
        sys.exit("EMAIL SENT, BUT COULD NOT MARK ROWS %s AS SENT (%s). Mark them by hand to avoid duplicates."
                 % ([i["row"] for i in items], exc))
    print("Emailed %d dataset(s) and marked them as sent." % len(items))


if __name__ == "__main__":
    main()
