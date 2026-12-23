import json
import unittest
from unittest.mock import patch

from scripts import activity as a
from scripts import dashboard as d


def epic(number, day, **changes):
    date = f"2026-12-{day:02d}T23:15:00Z"
    return (
        dict(
            number=number,
            title="Example",
            body="<!-- maintenance:test:epic:klaasnicolaas/.github -->",
            user={"login": "klaasnicolaas"},
            state="closed",
            state_reason="completed",
            closed_at=date,
            updated_at=date,
            sub_issues_summary={"completed": 2, "total": 3},
        )
        | changes
    )


class ActivityTest(unittest.TestCase):
    @patch.object(a.audit, "get")
    def test_paginated_history_and_progress(self, get):
        get.return_value = json.dumps(
            [
                [epic(i, i) for i in range(1, 6)],
                [epic(46, 8), epic(45, 9), epic(50, 10, state="open")],
            ]
        )
        result = a.tracking()
        self.assertIn("--paginate", get.call_args.args)
        visible, archive = result.split("<details>")
        self.assertLess(visible.index("#45 "), visible.index("#46 "))
        self.assertIn("10 Dec 2026", visible)
        self.assertIn("#50 ", visible.split("Recently completed")[0])
        self.assertIn("2/3 tasks", visible)
        self.assertEqual(visible.count("/issues/"), 6)
        self.assertEqual(archive.count("/issues/"), 2)

    def test_exclude_tasks_pull_requests_and_untrusted_markers(self):
        rows = [
            epic(1, 1, pull_request={}),
            epic(2, 2, state_reason="not_planned"),
            epic(3, 3, user={"login": "other"}),
            epic(4, 4, body="<!-- maintenance:test:task:klaasnicolaas/.github -->"),
            epic(5, 5, body=None),
            epic(6, 6, closed_at=None),
        ]
        self.assertNotIn("/issues/", a.overview([rows]))

    def test_titles_are_plain_text_and_checklists_are_a_fallback(self):
        row = epic(
            47,
            1,
            state="open",
            title="Review | @all ](url)\n<!-- html -->",
            sub_issues_summary=None,
        )
        row["body"] += "\n- [x] A\n- [ ] B"
        result = a.overview([[row]])
        self.assertIn("1/2 steps", result)
        for value in ("@all", "](url)", "<!--", "Review |"):
            self.assertNotIn(value, result)

    @patch.object(d, "write")
    @patch.object(d.audit, "get")
    @patch.object(d, "collect")
    @patch.object(a, "tracking", return_value="new activity")
    def test_refresh_only_replaces_activity(self, tracking, collect, get, write):
        before, _ = d.render({"client": ["dev ty"]}, {"client": set()}, "run", "old activity")
        issue = dict(id=7215560527, state="open", body=before)
        get.return_value = json.dumps(issue)
        with patch("sys.argv", ["audit", "--refresh-activity"]):
            d.main()
            write.assert_called_once_with(
                "PATCH", d.ISSUE, before.replace("old activity", "new activity")
            )
            collect.assert_not_called()
            write.reset_mock()
            tracking.return_value = "old activity"
            d.main()
            write.assert_not_called()
            tracking.return_value = "new activity"
            get.side_effect = [json.dumps(issue), json.dumps(issue | {"body": "edited"})]
            with self.assertRaises(ValueError):
                d.main()
            write.assert_not_called()
        for bad in (before + a.START, before.replace(a.END, "")):
            with self.assertRaises(ValueError):
                a.refresh(bad, "x")

    def test_update_links_have_titles_and_no_alerts(self):
        values = {"client": {f"PR {n}" for n in range(1, 8)}, d.TEMPLATE: set()}
        body, alerts = d.render(
            {}, values, "run", titles={("client", "PR 1"): "Update dependencies"}
        )
        self.assertIn("Update dependencies", body)
        self.assertIn("More updates (2)", body)
        self.assertIn("1/1 | Checked", body)
        self.assertIn("Epic activity unavailable", body)
        self.assertFalse(alerts)
