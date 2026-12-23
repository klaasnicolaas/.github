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
        self.assertIn("Dev dependency · ty", second)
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
    @patch.object(d, "tracking", return_value={})
    def test_publish_scope(self, tracking, collect, get, write):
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

    def test_one_recommendation_per_problem(self):
        old = {"a": [d.TESTS + " verbosity", d.LABELS], "b": [d.TESTS]}
        body, alert = d.render(
            old,
            {name: set(items) for name, items in old.items()},
            "run",
            {43: "0/4 complete", 38: "Completed"},
        )
        self.assertFalse(alert)
        self.assertIn("2 recommended improvements", body)
        self.assertIn("Test workflows** · 2 affected", body)
        self.assertIn("PR labels** · 1 affected", body)
        self.assertIn("issues/43", body)
        self.assertIn("Recently completed", body)
        self.assertIn("compact pytest output in 1", body)
        self.assertIn("a/blob/HEAD/.github/workflows/tests.yaml", body)
        self.assertNotIn("New in", body)
        self.assertEqual(d.previous(body)["a"], sorted(old["a"]))

    def test_verbosity_does_not_create_new_or_resolved_work(self):
        old = {"a": [d.TESTS + " verbosity"], "b": ["changed tests.yaml scripts"]}
        body, alert = d.render(
            old, {"a": {d.TESTS}, "b": {"changed tests.yaml scripts verbosity"}}, "run"
        )
        self.assertFalse(alert)
        self.assertNotIn("Resolved", body)
        self.assertNotIn("New in", body)
        body, alert = d.render(d.previous(body), {"a": {d.VERBOSE}, "b": set()}, "run")
        self.assertIn("Everything is up to date", body)
        self.assertIn("Resolved since last run", body)
        self.assertFalse(alert)

    def test_new_permission_regression_and_access_loss(self):
        old = {"a": [d.TESTS], "b": [d.LABELS]}
        body, alert = d.render(
            old, {"a": {"changed tests.yaml permissions verbosity"}, "b": None}, "run"
        )
        self.assertIn("2 urgent issues", body)
        self.assertIn("permissions", alert)
        self.assertIn(d.UNKNOWN, alert)
        self.assertNotIn("verbosity", alert)
        self.assertIn(d.LABELS, d.previous(body)["b"])
        self.assertIn("last known", body)

    def test_only_reviewed_extra_permissions_get_specific_advice(self):
        def workflow(extra):
            return json.dumps({"jobs": {"pytest": {"permissions": {"contents": "read", **extra}}}})

        for scope, kind in [("actions", "extra read access"), ("issues", "permissions")]:
            kinds, _ = d.audit.comparison.compare_yaml(
                "tests.yaml", workflow({scope: "read"}), workflow({}), "other/client"
            )
            self.assertEqual(kinds, {kind})

    @patch.object(d.audit, "get")
    def test_progress_uses_only_public_counts_and_handles_outages(self, get):
        get.side_effect = [
            json.dumps({"state": "open", "body": "- [x] @somebody\n- [ ] second"}),
            ValueError(),
            json.dumps({"state": "closed", "state_reason": "completed", "body": ""}),
        ]
        self.assertEqual(
            d.tracking(), {43: "1/2 complete", 41: "Status unavailable", 38: "Completed"}
        )

    def test_partial_fix_does_not_repeat_alert(self):
        old = {"a": ["changed tests.yaml configuration scripts verbosity"]}
        body, alert = d.render(old, {"a": {"changed tests.yaml scripts"}}, "run")
        self.assertFalse(alert)
        self.assertNotIn("New in", body)
        self.assertNotIn("Resolved since", body)
        _, alert = d.render(
            d.previous(body), {"a": {"changed tests.yaml permissions scripts"}}, "run"
        )
        self.assertIn("permissions", alert)
