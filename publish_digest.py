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
    subject = "New public surgical dataset%s: %s" % (
        "" if n == 1 else "s", items[0]["name"] if n == 1 else "%d added" % n)
    lines = ["%d new public surgical dataset%s added to our list:" % (n, "" if n == 1 else "s"), ""]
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


def build_html(items, brand="SurgAI Forge", site="https://surgaiforge.org", assets=None, issue_date=None):
    """Newsletter issue in the website's style: white header with the flame mark, hero photo, one card per
    dataset, navy footer. Colors: navy #1A2744, cardinal #8C1515. Images load from the live site's /assets
    folder (email needs absolute URLs); `assets` overrides that base for local previews."""
    from html import escape as e
    NAVY, RED, GREY, LINE = "#1A2744", "#8C1515", "#4A5568", "#E6E8EC"
    SERIF = "'Source Serif 4',Georgia,serif"
    SANS = "'Public Sans',Arial,sans-serif"
    assets = (assets or site.rstrip("/") + "/assets").rstrip("/")
    when = e(issue_date or datetime.date.today().strftime("%B %-d, %Y"))
    cards = ""
    for it in items:
        bl = "".join('<li style="margin:4px 0">%s</li>' % e(b) for b in it["bullets"])
        link = ('<a href="%s" style="display:inline-block;margin-top:14px;padding:10px 18px;background:%s;color:#fff;'
                'border-radius:8px;font-weight:600;font-size:14px;text-decoration:none">View dataset &rarr;</a>'
                ) % (e(it["url"]), NAVY) if it["url"] else ""
        meta = " &middot; ".join(e(x) for x in (it["category"], it["access"]) if x)
        cards += ('<div style="border:1px solid %s;border-left:4px solid %s;border-radius:10px;padding:20px;margin:16px 0">'
                  '<div style="font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:%s;font-weight:700">%s</div>'
                  '<h3 style="font-family:%s;font-size:21px;color:%s;margin:6px 0 10px;line-height:1.2">%s</h3>'
                  '<ul style="color:%s;font-size:14px;line-height:1.55;padding-left:20px;margin:0">%s</ul>%s</div>'
                  ) % (LINE, RED, RED, meta, SERIF, NAVY, e(it["name"]), GREY, bl, link)
    return (
        '<html><body style="margin:0;background:#F3F4F7;font-family:%(sans)s"><div style="max-width:620px;margin:auto;background:#fff">'
        '<table width="100%%" cellpadding="0" cellspacing="0" style="padding:20px 24px;border-bottom:3px solid %(red)s"><tr>'
        '<td width="34" valign="middle"><img src="%(a)s/flame.png" alt="" height="40" style="display:block;height:40px;width:auto"></td>'
        '<td valign="middle" style="padding-left:12px"><div style="font-family:%(serif)s;font-size:24px;font-weight:600;color:%(navy)s">%(brand)s</div>'
        '<div style="font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:%(grey)s">Public dataset digest</div></td>'
        '<td align="right" valign="middle" style="font-size:12px;color:#6B7385">%(when)s</td></tr></table>'
        '<img src="%(a)s/hero-surgery.jpg" alt="Surgeons operating" width="620" style="display:block;width:100%%;height:auto">'
        '<div style="padding:28px 24px 8px"><div style="font-size:12px;letter-spacing:.18em;text-transform:uppercase;color:%(red)s;font-weight:700">New this week</div>'
        '<h1 style="font-family:%(serif)s;font-size:30px;line-height:1.15;color:%(navy)s;margin:8px 0 10px">New public surgical video datasets</h1>'
        '<p style="color:%(grey)s;font-size:15px;line-height:1.55;margin:0">Reviewed by the SurgAI Forge team. Each entry links to the source so you can check fit, license and access.</p>'
        '%(cards)s</div>'
        '<div style="background:%(navy)s;padding:22px 24px;color:#C9CFDB;font-size:12px;line-height:1.6">'
        '<a href="%(site)s" style="color:#fff;font-weight:600;text-decoration:none">%(host)s</a><br>'
        'Datasets are released by their authors, not hosted by %(brand)s. Check each license and access terms before use.</div>'
        '</div></body></html>'
    ) % dict(sans=SANS, serif=SERIF, red=RED, navy=NAVY, grey=GREY, a=e(assets), brand=e(brand), when=when,
             cards=cards, site=site, host=site.replace("https://", ""))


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
