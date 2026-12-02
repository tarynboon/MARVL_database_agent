#!/usr/bin/env python3
"""Weekly newsletter with an approval step.

How it works
  1. Reviewers put an X in the "Publish to mailing list?" column of the Google Sheet.
  2. `python publish_digest.py` (the Monday run) builds the issue and emails a PREVIEW only to the approver
     (APPROVER_EMAIL, e.g. Alan). It lists the chosen rows on a tab called "Approval" in the same Sheet.
  3. The approver reads the preview, then types APPROVED in cell B2 of the "Approval" tab.
  4. `python publish_digest.py --send` (runs every day) checks that cell. If it says APPROVED, it emails the
     issue to the mailing list (Bcc), writes "Sent <date>" on each row, and resets the Approval tab.
     If it does not say APPROVED, nothing is sent.

Columns are found by header name. Needed headers: Name, Link, Category, Access, Details, Publish to mailing list?

Setup (same Google service account and Gmail app password as the other scripts)
  export GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/key.json
  export SHEET_ID=...                      # optional, defaults to the review sheet
  export SMTP_USER='sender@gmail.com'      # Gmail account that sends
  export SMTP_PASS='gmail app password'
  export APPROVER_EMAIL='alan@x.edu'       # gets the preview (falls back to EMAIL_TO)
  export LIST_TO='a@x.org, b@y.edu'        # the mailing list, sent as Bcc so nobody sees the others

Usage
  python publish_digest.py --dry-run   # show the issue and rows, send nothing
  python publish_digest.py             # email the preview to the approver
  python publish_digest.py --send      # send to the list if the Approval cell says APPROVED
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


def build_email(items, unsubscribe_url=None):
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
    lines += ["", "To unsubscribe: " + (unsubscribe_url or "reply to this email with the word 'unsubscribe'.")]
    return subject, "\n".join(lines)


def build_html(items, brand="SurgAI Forge", site="https://surgaiforge.org", assets=None, issue_date=None,
               contact="surgaiforge@gmail.com", preview_note=None, unsubscribe_url=None):
    """Newsletter issue in the look of the website's Public Datasets page: serif headings, red uppercase
    eyebrows, pill tags, outlined link buttons, a soft call-to-action card. Navy #1A2744, cardinal #8C1515.
    Images load from the live site's /assets folder (email needs absolute URLs); `assets` overrides that base
    for local previews. `preview_note` adds a yellow banner on top (used for the approval copy only)."""
    from html import escape as e
    NAVY, RED, GREY, MUTED, LINE = "#1A2744", "#8C1515", "#4A5568", "#6B7385", "#E6E8EC"
    SERIF = "'Source Serif 4',Georgia,serif"
    SANS = "'Public Sans',Arial,sans-serif"
    assets = (assets or site.rstrip("/") + "/assets").rstrip("/")
    when = e(issue_date or datetime.date.today().strftime("%B %-d, %Y"))
    n = len(items)
    cards = ""
    for it in items:
        pills = "".join(
            '<span style="display:inline-block;margin:0 6px 6px 0;padding:3px 10px;border:1px solid #DCE0E6;'
            'border-radius:999px;font-size:12px;font-weight:600;color:%s;background:#FAFAFB">%s</span>' % (GREY, e(x))
            for x in (it["category"], it["access"]) if x)
        bl = "".join('<li style="margin:3px 0">%s</li>' % e(b) for b in it["bullets"])
        link = ('<a href="%s" style="display:inline-block;margin-top:12px;padding:9px 14px;border:1px solid %s;'
                'border-radius:8px;color:%s;font-weight:600;font-size:14px;text-decoration:none">View dataset &rarr;</a>'
                ) % (e(it["url"]), RED, RED) if it["url"] else ""
        cards += ('<div style="padding:22px 0;border-bottom:1px solid %s">'
                  '<div style="font-size:11px;letter-spacing:.16em;text-transform:uppercase;font-weight:700;color:%s">%s</div>'
                  '<h3 style="font-family:%s;font-size:22px;font-weight:600;line-height:1.25;color:%s;margin:6px 0 10px">%s</h3>'
                  '<div>%s</div>'
                  '<ul style="color:%s;font-size:14.5px;line-height:1.55;padding-left:20px;margin:6px 0 0">%s</ul>%s</div>'
                  ) % (LINE, RED, e(it["category"] or "Dataset"), SERIF, NAVY, e(it["name"]), pills, GREY, bl, link)
    banner = ('<div style="background:#FFF4CC;border-bottom:1px solid #E8D48A;padding:12px 24px;font-size:13px;'
              'line-height:1.5;color:#5C4A00"><b>Preview, not sent yet.</b> %s</div>' % preview_note) if preview_note else ""
    return (
        '<html><body style="margin:0;background:#F3F4F7;font-family:%(sans)s"><div style="max-width:620px;margin:auto;background:#fff">'
        '%(banner)s'
        '<table width="100%%" cellpadding="0" cellspacing="0" style="padding:18px 24px;border-bottom:1px solid %(line)s"><tr>'
        '<td width="30" valign="middle"><img src="%(a)s/flame.png" alt="" height="32" style="display:block;height:32px;width:auto"></td>'
        '<td valign="middle" style="padding-left:10px;font-family:%(serif)s;font-size:24px;font-weight:600;color:%(navy)s">SurgAI <span style="color:%(red)s">Forge</span></td>'
        '<td align="right" valign="middle" style="font-size:12px;color:%(muted)s">%(when)s</td></tr></table>'
        '<img src="%(a)s/hero-surgery.jpg" alt="" width="620" style="display:block;width:100%%;height:140px;object-fit:cover">'
        '<div style="padding:26px 24px 8px">'
        '<div style="font-size:12px;letter-spacing:.18em;text-transform:uppercase;color:%(red)s;font-weight:700">Public datasets</div>'
        '<h1 style="font-family:%(serif)s;font-weight:600;font-size:32px;line-height:1.1;letter-spacing:-0.015em;color:%(navy)s;margin:8px 0 10px">%(headline)s</h1>'
        '<p style="color:#3D4A63;font-size:15.5px;line-height:1.55;margin:0">Reviewed by the SurgAI Forge team. Each entry links to its source so you can check fit, license and access.</p>'
        '%(cards)s'
        '<div style="margin:26px 0 8px;padding:22px;border:1px solid #DCE0E6;border-radius:14px;background:#F7F8FA">'
        '<div style="font-family:%(serif)s;font-size:20px;font-weight:600;color:%(navy)s;margin:0 0 6px">Every dataset, newest first.</div>'
        '<div style="font-size:14.5px;line-height:1.55;color:%(grey)s">Search and filter the full list on the website.</div>'
        '<a href="%(site)s/public-datasets" style="display:inline-block;margin-top:12px;padding:10px 16px;border-radius:8px;background:%(navy)s;color:#fff;font-weight:600;font-size:14px;text-decoration:none">Browse all datasets &rarr;</a></div>'
        '</div>'
        '<div style="padding:18px 24px 26px;border-top:1px solid %(line)s;font-size:12.5px;line-height:1.6;color:%(muted)s">'
        '<a href="%(site)s" style="color:%(navy)s;font-weight:600;text-decoration:none">%(host)s</a><br>'
        'Datasets are released by their authors; %(brand)s links to them and does not host them. Check each license and access terms before use.<br><br>'
        'You are receiving this because you joined the %(brand)s mailing list. '
        '<a href="%(unsub)s" style="color:%(red)s;text-decoration:underline">Unsubscribe</a>%(unsub_tail)s</div>'
        '</div></body></html>'
    ) % dict(sans=SANS, serif=SERIF, red=RED, navy=NAVY, grey=GREY, muted=MUTED, line=LINE, a=e(assets), brand=e(brand),
             when=when, cards=cards, site=site, host=site.replace("https://", ""), contact=e(contact), banner=banner,
             unsub=e(unsubscribe_url or "mailto:%s?subject=Unsubscribe" % contact),
             unsub_tail=(" (takes a few seconds, no login)." if unsubscribe_url
                         else " (or reply with the word &ldquo;unsubscribe&rdquo;) and we will remove you."),
             headline=("A new public surgical dataset" if n == 1 else "%d new public surgical datasets" % n))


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


import re

EMAIL_RE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
DIGEST = "public datasets weekly digest"


def emails_in(text):
    return [m.lower() for m in EMAIL_RE.findall(text or "")]


def subscribers_from(values):
    """Signup responses (Google Form tab): emails of people who ticked the weekly datasets digest."""
    if not values:
        return []
    head = [str(h).strip().lower() for h in values[0]]
    em = next((i for i, h in enumerate(head) if "email" in h), None)
    it = next((i for i, h in enumerate(head) if "receive" in h or "interest" in h), None)
    if em is None or it is None:
        return []
    return [e for r in values[1:] if DIGEST in cell(r, it).lower() for e in emails_in(cell(r, em))]


def unsubscribed_from(values):
    """Unsubscribe responses: every email address typed into the unsubscribe form."""
    return {e for r in values[1:] for c in r for e in emails_in(c)} if values else set()


def resolve_recipients(subscribers, unsubscribed, extra=""):
    """Subscribers plus any manual extras, minus anyone who unsubscribed. No duplicates, order kept."""
    seen, out = set(), []
    for e in subscribers + emails_in(extra):
        if e not in unsubscribed and e not in seen:
            seen.add(e)
            out.append(e)
    return out


def load_recipients(client):
    """Build the list from the signup Form's Sheet (SIGNUPS_SHEET_ID). Without it, use LIST_TO or EMAIL_TO as before."""
    extra = os.environ.get("LIST_TO", "")
    sid = os.environ.get("SIGNUPS_SHEET_ID")
    if not sid:
        return emails_in(extra or os.environ.get("EMAIL_TO", ""))
    subs, unsubs = [], set()
    for w in client.open_by_key(sid).worksheets():
        vals = w.get_all_values()
        if "unsub" in w.title.lower():  # unsubscribe Form linked into the same spreadsheet
            unsubs |= unsubscribed_from(vals)
        else:
            subs += subscribers_from(vals)
    uid = os.environ.get("UNSUBSCRIBE_SHEET_ID")  # unsubscribe Form with its own spreadsheet
    if uid:
        for w in client.open_by_key(uid).worksheets():
            unsubs |= unsubscribed_from(w.get_all_values())
    return resolve_recipients(subs, unsubs, extra)


def send_in_batches(user, pw, recipients, subject, body, html, size=40):
    for i in range(0, len(recipients), size):
        send_digest(user, pw, ", ".join(recipients[i:i + size]), subject, body, html=html)


def approval_note(n_people, approve_url, sheet_url):
    from html import escape as e
    who = "<b>%d subscriber%s</b>" % (n_people, "" if n_people == 1 else "s")
    if approve_url:
        btn = ('<a href="%s" style="display:inline-block;margin-top:10px;padding:12px 20px;background:#1A5C3A;color:#fff;'
               'border-radius:8px;font-weight:700;font-size:15px;text-decoration:none">Approve and send to %d &rarr;</a>'
               '<div style="margin-top:8px;font-size:12px">Opens a page that asks you to confirm. Nothing is sent until you do.</div>'
               ) % (e(approve_url), n_people)
    else:
        btn = ('To approve, open the Sheet%s, go to the <b>Approval</b> tab and type <b>APPROVED</b> in cell B2.'
               ) % (' (<a href="%s">link</a>)' % e(sheet_url) if sheet_url else "")
    return ("Approving sends <b>this full newsletter, exactly as shown below,</b> to %s. It goes out at the next daily send "
            "(about 1 pm Pacific). If you do nothing, nothing is sent.<br>%s") % (who, btn)


APPROVAL_TAB = "Approval"
APPROVED = "APPROVED"


def approval_state(values):
    """values: all rows of the Approval tab. Returns (approved, rows) where rows are sheet row numbers of the issue."""
    def b(r):
        return values[r - 1][1].strip() if len(values) >= r and len(values[r - 1]) > 1 else ""
    rows = [int(x) for x in b(3).replace(" ", "").split(",") if x.isdigit()]
    return b(2).upper() == APPROVED, rows


def write_approval(tab, rows, today, n_people=0):
    tab.update(range_name="A1:B5", values=[
        ["Newsletter approval", ""],
        ["Typing APPROVED in the next cell sends the FULL newsletter (the rows below) to %d subscriber%s"
         % (n_people, "" if n_people == 1 else "s"), ""],
        ["Sheet rows in this issue", ",".join(str(r) for r in rows)],
        ["Preview prepared", today],
        ["Last sent", ""]])


def get_approval_tab(sh):
    import gspread
    try:
        return sh.worksheet(APPROVAL_TAB)
    except gspread.WorksheetNotFound:
        return sh.add_worksheet(title=APPROVAL_TAB, rows=10, cols=3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--send", action="store_true", help="send to the list if the Approval tab says APPROVED")
    a = ap.parse_args()
    keyfile = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")
    if not keyfile:
        sys.exit("GOOGLE_SERVICE_ACCOUNT_FILE is not set. See the setup steps at the top of this file.")
    try:
        import gspread
    except ImportError:
        sys.exit("gspread is not installed. Run: pip install gspread")
    client = gspread.service_account(filename=keyfile)
    sh = client.open_by_key(os.environ.get("SHEET_ID", DEFAULT_SHEET_ID))
    ws = sh.sheet1
    values = ws.get_all_values()
    cols, items = parse(values)
    today = datetime.date.today().isoformat()
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")

    if a.send:  # ---- stage 2: only after the approver typed APPROVED
        tab = get_approval_tab(sh)
        approved, rows = approval_state(tab.get_all_values())
        if not approved or not rows:
            print("Not approved yet (type APPROVED in B2 of the '%s' tab). Nothing sent." % APPROVAL_TAB)
            return
        items = [i for i in items if i["row"] in rows]  # exactly the rows the approver saw, if still unsent
        if not items:
            print("Approved, but none of the previewed rows are still waiting to be sent. Resetting.")
            write_approval(tab, [], today)
            return
        recipients = load_recipients(client)
        if not (user and pw and recipients):
            sys.exit("Need SMTP_USER, SMTP_PASS and at least one subscriber (SIGNUPS_SHEET_ID or LIST_TO).")
        unsub = os.environ.get("UNSUBSCRIBE_URL") or None
        subject, body = build_email(items, unsub)
        try:
            send_in_batches(user, pw, recipients, subject, body, build_html(items, unsubscribe_url=unsub))
        except smtplib.SMTPAuthenticationError:
            sys.exit("Gmail refused the login. Use an App Password and check SMTP_USER.")
        except (smtplib.SMTPException, OSError) as exc:
            sys.exit("Could not send the email: %s" % exc)
        try:
            mark_sent(ws, cols, values[0], items, today)
            write_approval(tab, [], today)
            tab.update(range_name="B5", values=[[today]])
        except Exception as exc:  # the email already went out; say so loudly
            sys.exit("EMAIL SENT, BUT COULD NOT MARK ROWS %s AS SENT (%s). Mark them by hand to avoid duplicates."
                     % ([i["row"] for i in items], exc))
        print("Sent %d dataset(s) to the list and marked them as sent." % len(items))
        return

    # ---- stage 1: preview for the approver
    if not items:
        print("No rows are marked X and unsent. Nothing to preview.")
        return
    subject, body = build_email(items)
    sheet_url = os.environ.get("SHEET_URL", "")
    recipients = load_recipients(client)
    unsub = os.environ.get("UNSUBSCRIBE_URL") or None
    note = approval_note(len(recipients), os.environ.get("APPROVE_URL"), sheet_url)
    with open("newsletter.html", "w", encoding="utf-8") as f:
        f.write(build_html(items, preview_note=note, unsubscribe_url=unsub))
    if a.dry_run:
        print("Rows in this issue: %s\n\nSubject: %s\n\n%s" % ([i["row"] for i in items], subject, body))
        return
    to = os.environ.get("APPROVER_EMAIL") or os.environ.get("EMAIL_TO")
    if not (user and pw and to):
        sys.exit("Set SMTP_USER, SMTP_PASS and APPROVER_EMAIL.")
    try:
        send_digest(user, pw, to, "[Approve?] " + subject, "Preview of this week's newsletter (open the HTML version).\n\n" + body,
                    html=build_html(items, preview_note=note, unsubscribe_url=unsub))
    except smtplib.SMTPAuthenticationError:
        sys.exit("Gmail refused the login. Use an App Password and check SMTP_USER.")
    except (smtplib.SMTPException, OSError) as exc:
        sys.exit("Could not send the preview: %s" % exc)
    write_approval(get_approval_tab(sh), [i["row"] for i in items], today, len(recipients))
    print("Preview of %d dataset(s) sent to %s. Waiting for APPROVED." % (len(items), to))


if __name__ == "__main__":
    main()
