import json
import unittest
from unittest.mock import patch

from scripts import audit, comparison as c, dashboard

WORKFLOW = """on: [push]
permissions: {contents: read}
jobs:
  test:
    steps:
      - uses: actions/checkout@v4
      - run: |
          echo '# keep'
"""


class ComparisonTest(unittest.TestCase):
    def compare(self, current, expected=WORKFLOW, name="tests.yaml"):
        return c.compare_yaml(name, current, expected, "owner/repo")[0]

    def test_formatting_is_ignored(self):
        changed = WORKFLOW.replace("on: [push]", "on:\n  - push # only").replace(
            "{contents: read}", "\n  contents: read"
        )
        self.assertEqual(self.compare(changed), set())
        with self.assertRaises(ValueError):
            self.compare("on: [push]\non: [issues]")

    def test_behavior_changes_are_visible(self):
        for before, after, label in [
            ("push", "pull_request", "triggers"),
            ("contents: read", "contents: write", "permissions"),
            ("# keep", "# different", "scripts"),
            ("@v4", "@v3", "pin package behind"),
            ("@v4", "@v5", "pin template behind"),
            ("@v4", "@" + "a" * 40, "pin unknown"),
        ]:
            with self.subTest(label=label):
                self.assertIn(label, self.compare(WORKFLOW.replace(before, after)))

    def test_matrix_has_a_structural_path(self):
        matrix = (
            'jobs:\n  pytest:\n    strategy:\n      matrix:\n        python:\n          - "3.15"'
        )
        self.assertEqual(audit.matrix({audit.TESTS: matrix}), ["3.15"])

    def test_direction_for_comparable_versions_only(self):
        for value, label in [
            ("1.9", "package behind"),
            ("1.11", "template behind"),
            ("1.*", "unknown"),
        ]:
            self.assertEqual(
                list(c.dev_drift(["Foo_Bar==" + value], ["foo-bar==1.10"])),
                ["dev foo-bar " + label],
            )
        self.assertEqual(list(c.dev_drift(["foo>=2"], ["foo==1"])), ["dev foo unknown"])

    def test_snapshot_exception_does_not_hide_entry_change(self):
        ref = "repos: [{hooks: [{id: trailing-whitespace, entry: check}]}]"
        changed = ref.replace("entry:", r"exclude: '\.ambr$', entry:")
        self.assertFalse(self.compare(changed, ref, ".pre-commit-config.yaml"))
        self.assertIn(
            "scripts",
            self.compare(changed.replace("check", "other"), ref, ".pre-commit-config.yaml"),
        )

    def test_release_variant_and_local_text(self):
        template = """jobs:
  release:
    steps: []
{%- if bluesky_on_release %}
  bluesky:
    steps:
      - uses: myConsciousness/bluesky-post@v6
        with:
          text: message
{%- endif %}"""
        path = audit.WORKFLOWS + "release.yaml"
        source = path + ".j2"
        for variant in audit.variants(source, template):
            self.assertFalse(
                audit.compare(
                    {path: variant.replace("message", "custom")}, {source: template}, "", ""
                )
            )
        changed = max(audit.variants(source, template), key=len).replace("@v6", "@v5")
        findings = set()
        audit.compare({path: changed}, {source: template}, "", "", findings)
        self.assertIn("pin package behind", next(iter(findings)))

    def test_coverage_policy_does_not_hide_script(self):
        ref = """jobs:
  coverage:
    steps:
      - uses: codecov/codecov-action@v7
        with: {token: example, fail_ci_if_error: true}
      - run: coverage combine"""
        local = ref.replace(", fail_ci_if_error: true", "")
        self.assertTrue(self.compare(ref, local))
        self.assertFalse(self.compare(ref.replace("true", "false"), local))
        self.assertIn("scripts", self.compare(local.replace("combine", "report"), ref))

    def test_spoolman_fork_guards(self):
        for name, reference, indent in (
            (
                "release-drafter.yaml",
                "jobs:\n  update_release_draft:\n    runs-on: ubuntu-latest",
                "    ",
            ),
            (
                "tests.yaml",
                "jobs:\n  coverage:\n    steps:\n      - uses: codecov/codecov-action@v7",
                "        ",
            ),
        ):
            path = audit.WORKFLOWS + name
            guarded = reference + "\n" + indent + "if: ${{ !github.event.repository.fork }}"

            def check(text, repo="klaasnicolaas/python-spoolman"):
                return audit.compare({path: text}, {path: reference}, "", "", repo=repo)

            self.assertFalse(check(guarded))
            self.assertTrue(check(reference))
            self.assertTrue(check(guarded.replace("!", "")))
            self.assertTrue(check(guarded, "other/client"))
            self.assertTrue(check(guarded + "\npermissions: write-all"))

    def test_bot_update_only(self):
        pr = dict(user={"login": "github-actions[bot]"}, head={"ref": "chore/update-versions"})
        self.assertTrue(audit.update_pull(pr))
        pr["head"]["ref"] = "other"
        self.assertFalse(audit.update_pull(pr))
        pr["title"] = "♻️ Update versions.json"
        self.assertTrue(audit.update_pull(pr))

    def test_priority_and_display(self):
        for label, expected in [
            ("changed tests.yaml extra read access", "Info"),
            ("changed tests.yaml extra read access scripts", "Review"),
            ("changed tests.yaml permissions scripts", "High"),
            ("changed tests.yaml pin unknown steps", "High"),
            ("changed tests.yaml scripts triggers", "High"),
        ]:
            self.assertEqual(c.priority(label), expected)
        self.assertIn("direction unknown", c.display("changed tests.yaml pin unknown steps"))

    def test_missing_and_malformed_data(self):
        with self.assertRaises(ValueError):
            self.compare("jobs: [")
        with self.assertRaises(ValueError):
            self.compare("# no content")
        self.assertEqual(
            dashboard.previous(dashboard.LEGACY + '{"a":["changed tests.yaml"]} -->'),
            {"a": ["changed tests.yaml"]},
        )

    def test_silent_complete_migration(self):
        issue = dict(
            id=7215560527,
            state="open",
            body=dashboard.LEGACY + '{"client":["changed tests.yaml"]} -->',
        )
        with (
            patch("sys.argv", ["audit", "--publish"]),
            patch.object(audit, "get", return_value=json.dumps(issue)),
            patch.object(dashboard, "collect") as collect,
            patch.object(dashboard, "write") as write,
        ):
            collect.return_value = {"client": None}
            with self.assertRaises(ValueError):
                dashboard.main()
            write.assert_not_called()
            collect.return_value = {"client": {"changed tests.yaml scripts"}}
            dashboard.main()
            write.assert_called_once()
            self.assertEqual(write.call_args.args[0], "PATCH")
            self.assertIn(dashboard.MARKER, write.call_args.args[2])
            self.assertNotIn("Resolved", write.call_args.args[2])
