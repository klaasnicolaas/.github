import json
import unittest
from unittest.mock import patch, call

from scripts import dashboard as d


class DashboardTest(unittest.TestCase):
    def test_baseline_then_delta(self):
        first, alert = d.render(None, {"client": {"dev ty", "dev ruff"}}, "run")
        self.assertFalse(alert)
        second, alert = d.render(
            d.previous(first), {"client": {"dev ty", "PR 42", "missing tests.yaml"}}, "run"
        )
        self.assertIn("client/pull/42", second)
        self.assertNotIn("client/pull/42", alert)
        self.assertIn("missing tests.yaml", alert)
        self.assertNotIn("dev", alert)
        self.assertIn("Existing", second)
        self.assertIn("Resolved since last run", second)
        third, alert = d.render(
            d.previous(second), {"client": {"dev ty", "PR 42", "missing tests.yaml"}}, "run"
        )
        self.assertFalse(alert)
        self.assertNotIn("Resolved", third)

    def test_loss_of_access_then_recovery(self):
        first, alert = d.render({"client": ["dev ty"]}, {"client": None}, "run")
        self.assertIn(d.UNKNOWN, alert)
        self.assertNotIn("Resolved", first)
        second, alert = d.render(d.previous(first), {"client": None}, "run")
        self.assertFalse(alert)
        recovered, alert = d.render(d.previous(second), {"client": {"dev ty"}}, "run")
        self.assertFalse(alert)
        self.assertIn(d.UNKNOWN, recovered.split("Resolved")[1])

    def test_dashboard_guard(self):
        for body in ("manual edits", d.MARKER + '{"repo":["@mention"]} -->'):
            with self.assertRaises(ValueError):
                d.previous(body)

    def test_exception_handling(self):
        findings = set()
        d.audit.compare({}, {"codecov.yml": "optional", ".yamllint": "required"}, "", "", findings)
        self.assertEqual(findings, {"missing .yamllint"})

    @patch.object(d, "write")
    @patch.object(d.audit, "get")
    @patch.object(d, "collect")
    def test_publish_scope(self, collect, get, write):
        issue = dict(id=7215560527, state="open", body=d.MARKER + "null -->")
        get.return_value = json.dumps(issue)
        collect.return_value = {"client": None}
        with patch("sys.argv", ["audit", "--publish"]):
            with self.assertRaises(ValueError):
                d.main()
            write.assert_not_called()
            collect.return_value = {"client": set()}
            d.main()
            self.assertEqual(write.call_count, 1)
            issue["body"] = write.call_args.args[2]
            get.return_value = json.dumps(issue)
            collect.return_value = {"client": {"missing tests.yaml"}}
            write.reset_mock()
            d.main()
            self.assertEqual(
                [c.args[:2] for c in write.call_args_list],
                [("PATCH", d.ISSUE), ("POST", d.ISSUE + "/comments")],
            )
            self.assertTrue(all(c == call(d.ISSUE) for c in get.call_args_list))

    @patch.object(d.audit, "inventory", return_value=["klaasnicolaas/python-private"])
    @patch.object(d, "public", return_value=False)
    def test_private_export_blocked(self, public, inventory):
        with self.assertRaises(ValueError):
            d.inventory()
