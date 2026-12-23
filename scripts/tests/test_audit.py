import io
import json
import subprocess
import tarfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

from scripts import audit


def archive(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for path, content in files.items():
            entry = tarfile.TarInfo("checkout/" + path)
            entry.size = len(content.encode())
            tar.addfile(entry, io.BytesIO(content.encode()))
    return stream.getvalue()


REPO = "klaasnicolaas/python-gridnet"
CARD = {"item kind": "Repository", "lifecycle": "Active", "repository name": REPO}
FILES = {
    ".python-version": "3.15",
    audit.TESTS: 'jobs:\n  pytest:\n    strategy:\n      matrix:\n        python: ["3.13", "3.14", "3.15"]',
    "pyproject.toml": """[project]
requires-python = ">=3.13"
dependencies = ["aiohttp>=3.10.5", "yarl>=1.9.3"]
[project.optional-dependencies]
cli = ["rich>=13"]
[dependency-groups]
dev = ["pytest-cov==7"]
[tool.coverage.report]
fail_under = 90""",
}
TEMPLATE = {
    "template/.python-version": "3.15",
    "template/" + audit.TESTS: FILES[audit.TESTS],
    "template/pyproject.toml.j2": FILES["pyproject.toml"],
    "template/codecov.yml": "optional",
    "template/.yamllint": "rules",
    "versions.json": json.dumps(
        {
            "versions": {
                "main": {"aiohttp": ">=3.14.0", "yarl": ">=1.25.0"},
                "dev": {"pytest_cov": "7"},
            }
        }
    ),
}


class AuditTest(unittest.TestCase):
    def run_report(self, package=FILES, pulls=None):
        def read(cmd, **kwargs):
            if cmd[1] == "project":
                self.assertEqual(
                    cmd,
                    [
                        "gh",
                        "project",
                        "item-list",
                        "3",
                        "--owner",
                        "klaasnicolaas",
                        "--limit",
                        "1000",
                        "--format",
                        "json",
                    ],
                )
                cards = [
                    CARD,
                    dict(CARD, lifecycle="Retire", **{"repository name": "other"}),
                    {"item kind": "Task", "lifecycle": "Active"},
                ]
                return json.dumps({"items": cards, "totalCount": len(cards)})
            self.assertEqual(cmd[:4], ["gh", "api", "--method", "GET"])
            path = cmd[4]
            self.assertIn(path.split("/")[2], ["pypackage-template", "python-gridnet"])
            if path.endswith("/commits/HEAD"):
                return b'{"sha":"abc"}'
            if path.endswith("/tarball/abc"):
                return archive(TEMPLATE if audit.TEMPLATE in path else package)
            self.assertIn("/pulls?state=open", path)
            self.assertEqual(cmd[5:], ["--paginate", "--slurp"])
            if pulls is None:
                raise subprocess.CalledProcessError(1, cmd)
            return json.dumps(pulls)

        out = io.StringIO()
        with patch.object(subprocess, "check_output", side_effect=read), redirect_stdout(out):
            result = audit.main()
        return result, out.getvalue()

    def test_read_only_report(self):
        def pr(login, number):
            return {
                "user": {"login": login},
                "head": {"ref": "update"},
                "number": number,
                "html_url": f"https://github.com/{REPO}/pull/{number}",
            }

        code, report = self.run_report(pulls=[[pr("alice", 1)], [pr("renovate[bot]", 2)]])
        self.assertEqual(code, 0)
        for value in (
            "1 active",
            "blob/abc/",
            "optional [codecov.yml]",
            "missing [.yamllint]",
            "reviewed client bounds",
            "cli: rich>=13",
            "Dev only here: none",
            "[#2](https://github.com/klaasnicolaas/python-gridnet/pull/2)",
        ):
            self.assertIn(value, report)
        self.assertNotIn("[#1]", report)

    def test_pull_failure_keeps_package_results(self):
        code, report = self.run_report()
        self.assertEqual(code, 1)
        self.assertIn("Open update PRs: unavailable", report)
        self.assertIn("coverage 90%", report)

    def test_invalid_metadata_is_not_drift(self):
        code, report = self.run_report({**FILES, "pyproject.toml": "["}, [[]])
        self.assertEqual(code, 1)
        self.assertIn("Package data unavailable", report)
        self.assertIn("Open update PRs: none", report)
        self.assertNotIn("missing [", report)

    def test_python_and_workflow_drift(self):
        code, report = self.run_report(
            {**FILES, audit.TESTS: 'jobs: {pytest: {strategy: {matrix: {python: ["3.14"]}}}}'}, [[]]
        )
        self.assertEqual(code, 0)
        self.assertIn("Python differs", report)
        self.assertIn("[tests.yaml]", report)

    def test_truncated_inventory_stops_before_api_calls(self):
        with (
            patch.object(
                subprocess, "check_output", return_value='{"items":[],"totalCount":2}'
            ) as gh,
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(audit.main(), 2)
            gh.assert_called_once()

    def test_optional_bluesky(self):
        source = "main\n{%- if bluesky_on_release %}\npost\n{%- endif %}"
        self.assertEqual(
            audit.variants(audit.WORKFLOWS + "release.yaml.j2", source), {"main", "main\npost"}
        )

    def test_only_normalize_distribution_names(self):
        self.assertEqual(audit.normalized(["Foo_bar (>=1.2.3,<2.0)"]), {"foo-bar>=1.2.3,<2.0"})

    def test_intentional_cap_and_threshold(self):
        files = {
            **FILES,
            "pyproject.toml": FILES["pyproject.toml"]
            .replace("3.13", "3.13,<4.0")
            .replace("90", "95"),
        }
        lines, partial = audit.describe(
            "klaasnicolaas/python-easyenergy", "url/", files, FILES, "ref/", (">=3.13", 90, [], [])
        )
        self.assertFalse(partial)
        self.assertIn("intentional stricter coverage", str(lines))
        self.assertIn("local Python <4 cap", str(lines))

    def test_missing_file_vs_unavailable_snapshot(self):
        code, report = self.run_report({audit.TESTS: FILES[audit.TESTS]}, [[]])
        self.assertEqual(code, 1)
        self.assertIn("Missing pyproject.toml", report)
        code, report = self.run_report({}, [[]])
        self.assertEqual(code, 1)
        self.assertIn("Package data unavailable", report)
