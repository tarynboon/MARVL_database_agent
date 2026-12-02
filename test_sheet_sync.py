import unittest
import sheet_sync as s

E = [{"name": "LapNew", "url": "https://x.org", "category": "Gynecology", "access": "direct",
      "bullets": ["a", "b"], "source": "arxiv", "found": "2026-10-19", "status": "pending_review"},
     {"name": "Already Listed", "url": "u", "category": "c", "status": "pending_review"},
     {"name": "Synced", "url": "u", "category": "c", "status": "pending_review", "synced": True},
     {"name": "Approved", "url": "u", "category": "c", "status": "published"}]


class T(unittest.TestCase):
    HEAD = ["Status", "Name", "Link", "Category", "Access", "Details", "Source", "Date found",
            "Reviewer notes", "Publish to mailing list?"]

    def test_row_follows_header_order(self):
        row = s.to_row(E[0], self.HEAD)
        self.assertEqual(row, ["pending_review", "LapNew", "https://x.org", "Gynecology",
                               "Direct download", "a • b", "arxiv", "2026-10-19", "", ""])
        self.assertEqual(len(row), len(self.HEAD))  # the mailing-list column stays blank

    def test_specialty_column_filled_wherever_it_is(self):
        e = dict(E[0], specialty="Robotic")
        head = ["Name", "Specialty", "Status"]
        self.assertEqual(s.to_row(e, head), ["LapNew", "Robotic", "pending_review"])

    def test_ensure_specialty_adds_header_once(self):
        class WS:
            col_count = 10
            def __init__(self): self.calls = []
            def add_cols(self, n): self.calls.append(("add", n)); self.col_count += n
            def update_cell(self, r, c, v): self.calls.append((r, c, v))
        ws = WS()
        h = s.ensure_specialty(ws, list(self.HEAD))
        self.assertEqual(h[-1], "Specialty")
        self.assertEqual(ws.calls, [("add", 1), (1, 11, "Specialty")])
        ws2 = WS()
        self.assertEqual(s.ensure_specialty(ws2, h), h)
        self.assertEqual(ws2.calls, [])

    def test_select_skips_synced_listed_and_non_pending(self):
        got = s.select(E, ["Cholec80", "already-listed"])
        self.assertEqual([e["name"] for e in got], ["LapNew"])

    def test_missing_fields_do_not_crash(self):
        row = s.to_row({"name": "Bare"}, self.HEAD)
        self.assertEqual(row[1], "Bare")
        self.assertEqual(row[4], "Terms not confirmed")


if __name__ == "__main__":
    unittest.main()
