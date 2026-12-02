import unittest
import publish_digest as pd

HEAD = ["Status", "Name", "Link", "Category", "Access", "Details", "Source", "Date found",
        "Reviewer notes", "Publish to mailing list?"]


def row(name, flag="", sent=None, details="a • b"):
    r = ["published", name, "https://x/" + name, "Gynecology", "Direct download", details,
         "arXiv", "2026-11-10", "", flag]
    if sent is not None:
        r.append(sent)
    return r


class FakeWS:
    col_count = 10

    def __init__(self):
        self.updates, self.added = [], 0

    def add_cols(self, n):
        self.added += n
        self.col_count += n

    def update(self, range_name, values):
        self.updates.append((range_name, values))


class T(unittest.TestCase):
    def test_only_x_and_unsent_rows(self):
        vals = [HEAD + ["Sent to list"], row("A", "X"), row("B", ""), row("C", " x "), row("D", "X", sent="Sent 2026-11-01"),
                row("E", "yes"), ["published"]]
        cols, items = pd.parse(vals)
        self.assertEqual([(i["name"], i["row"]) for i in items], [("A", 2), ("C", 4)])
        self.assertEqual(items[0]["bullets"], ["a", "b"])

    def test_columns_found_by_name_after_reordering(self):
        head = list(reversed(HEAD))
        vals = [head, list(reversed(row("A", "X")))]
        self.assertEqual([i["name"] for i in pd.parse(vals)[1]], ["A"])

    def test_missing_header_exits(self):
        with self.assertRaises(SystemExit):
            pd.parse([["Name", "Link"], ["A", "u"]])

    def test_email_wording(self):
        _, items = pd.parse([HEAD, row("A", "X")])
        subject, body = pd.build_email(items)
        self.assertEqual(subject, "New public surgical dataset: A")
        for s in ("A (Gynecology)", "Access: Direct download", "https://x/A", "  - a"):
            self.assertIn(s, body)
        _, two = pd.parse([HEAD, row("A", "X"), row("B", "X")])
        self.assertEqual(pd.build_email(two)[0], "New public surgical datasets: 2 added")

    def test_html_escapes_and_brands(self):
        _, items = pd.parse([HEAD, row("A<b>", "X")])
        h = pd.build_html(items)
        self.assertIn("SurgAI Forge", h)
        self.assertIn("A&lt;b&gt;", h)

    def test_unsubscribe_in_both_versions(self):
        _, items = pd.parse([HEAD, row("A", "X")])
        self.assertIn("mailto:surgaiforge@gmail.com?subject=Unsubscribe", pd.build_html(items))
        self.assertIn("unsubscribe", pd.build_email(items)[1].lower())

    def test_preview_banner_only_when_asked(self):
        _, items = pd.parse([HEAD, row("A", "X")])
        self.assertNotIn("Preview, not sent yet", pd.build_html(items))
        self.assertIn("Preview, not sent yet", pd.build_html(items, preview_note="hi"))

    def test_approval_state(self):
        self.assertEqual(pd.approval_state([["t", ""], ["x", " approved "], ["rows", "2, 4,5"]]), (True, [2, 4, 5]))
        self.assertEqual(pd.approval_state([["t", ""], ["x", ""], ["rows", "2"]]), (False, [2]))
        self.assertEqual(pd.approval_state([]), (False, []))
        self.assertEqual(pd.approval_state([["t"], ["x"]]), (False, []))

    def test_recipients_follow_form_and_unsubscribes(self):
        signups = [["Timestamp", "Email address", "What would you like to receive?"],
                   ["t", "A@x.org", "Major updates only, Public datasets weekly digest"],
                   ["t", "b@x.org", "Major updates only"],
                   ["t", "c@x.org", "Public datasets weekly digest"],
                   ["t", "a@x.org", "Public datasets weekly digest"]]
        self.assertEqual(pd.subscribers_from(signups), ["a@x.org", "c@x.org", "a@x.org"])
        unsub = [["Timestamp", "Email address"], ["t", " C@X.org "]]
        got = pd.resolve_recipients(pd.subscribers_from(signups), pd.unsubscribed_from(unsub), "d@y.edu, a@x.org")
        self.assertEqual(got, ["a@x.org", "d@y.edu"])

    def test_unsubscribe_link_uses_form_when_given(self):
        _, items = pd.parse([HEAD, row("A", "X")])
        self.assertIn("https://forms.gle/u", pd.build_html(items, unsubscribe_url="https://forms.gle/u"))
        self.assertIn("https://forms.gle/u", pd.build_email(items, "https://forms.gle/u")[1])

    def test_approval_note_says_full_newsletter_and_count(self):
        n = pd.approval_note(12, "https://script.google.com/x?token=t", "")
        self.assertIn("full newsletter", n)
        self.assertIn("12 subscribers", n)
        self.assertIn("Approve and send to 12", n)
        self.assertIn("type <b>APPROVED</b>", pd.approval_note(1, "", "https://sheet"))

    def test_a1(self):
        self.assertEqual(pd.a1(1, 0), "A1")
        self.assertEqual(pd.a1(7, 10), "K7")
        self.assertEqual(pd.a1(2, 26), "AA2")

    def test_mark_sent_creates_header_and_cells(self):
        cols, items = pd.parse([HEAD, row("A", "X"), row("B", "X")])
        ws = FakeWS()
        pd.mark_sent(ws, cols, HEAD, items, "2026-12-01")
        self.assertEqual(ws.added, 1)  # the sheet had exactly 10 columns, so one is added
        self.assertEqual(ws.updates, [("K1", [["Sent to list"]]), ("K2", [["Sent 2026-12-01"]]),
                                      ("K3", [["Sent 2026-12-01"]])])

    def test_mark_sent_reuses_existing_sent_column(self):
        head = HEAD + ["Sent to list"]
        cols, items = pd.parse([head, row("A", "X", sent="")])
        ws = FakeWS()
        ws.col_count = 11
        pd.mark_sent(ws, cols, head, items, "2026-12-01")
        self.assertEqual(ws.updates, [("K2", [["Sent 2026-12-01"]])])
        self.assertEqual(ws.added, 0)


if __name__ == "__main__":
    unittest.main()
