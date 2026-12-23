import hashlib
import json
import unittest
from unittest.mock import patch

from scripts import audit, comparison as c


def workflow(key, steps, **options):
    return json.dumps({"jobs": {key: {"steps": steps, **options}}})


def compare(package, name, actual, expected, **kwargs):
    return c.compare_yaml(name, actual, expected, "klaasnicolaas/python-" + package, **kwargs)[0]


class ReviewedVariants(unittest.TestCase):
    def test_codespell_requires_absent_file_and_exact_args(self):
        name = ".pre-commit-config.yaml"

        def config(*args):
            hook = {"id": "codespell"}
            if args:
                hook["args"] = list(args)
            return json.dumps({"repos": [{"hooks": [hook]}]})

        expected = config("--ignore-words=.codespell-ignore")

        def changed(actual, present=False, repo="klaasnicolaas/python-autarco"):
            files = {name: actual}
            if present:
                files[".codespell-ignore"] = ""
            findings = set()
            audit.compare(files, {name: expected}, "", "", findings, repo)
            return any(f.startswith("changed " + name) for f in findings)

        self.assertFalse(changed(config()))
        self.assertTrue(changed(config(), True))
        self.assertTrue(changed(expected))
        self.assertFalse(changed(expected, True))
        self.assertTrue(changed(config("--skip=src")))
        self.assertTrue(changed(config(), repo="other/python-autarco"))

    def test_setup_uv_must_select_the_same_python(self):
        setup = {
            "uses": "astral-sh/setup-uv@v7",
            "with": {"python-version": "${{ matrix.python }}"},
        }
        install = {"run": "uv python install"}
        test = {"run": "uv run pytest"}

        def changed(
            first=setup, step=test, package="namur", key="pytest", name="tests.yaml", ref=setup
        ):
            return compare(
                package, name, workflow(key, [first, step]), workflow(key, [ref, install, test])
            )

        self.assertFalse(changed())
        self.assertTrue(changed(step={"run": "true"}))
        self.assertTrue(changed(first={**setup, "uses": "astral-sh/setup-uv@v6"}))
        missing = {"uses": setup["uses"]}
        self.assertTrue(changed(first=missing, ref=missing))
        self.assertTrue(changed(package="gridnet", name="typing.yaml", key="ty"))
        self.assertTrue(changed(key="other"))
        self.assertTrue(changed(package="omnikinverter", key="release", name="release.yaml"))

    def test_short_prek_only_for_reviewed_commands(self):
        def lint(cmd):
            return workflow("prek-hooks", [{"run": "uv run prek " + cmd}])

        for hook in ("check-ast", "check-case-conflict", "check-json"):
            cmd = hook + " --all-files"
            differences = compare("nednl", "linting.yaml", lint(cmd), lint("run " + cmd))
            self.assertEqual(bool(differences), hook == "check-json")
            self.assertTrue(compare("nednl", "linting.yaml", lint(hook), lint("run " + cmd)))

    def test_combined_hooks_require_exact_skip_and_reference(self):
        combined = workflow(
            "prek-hooks",
            [
                {
                    "env": {
                        "SKIP": "codespell,no-commit-to-branch,pytest,ruff-check,ruff-format,ty,yamllint,zizmor"
                    },
                    "run": "uv run prek run --all-files --show-diff-on-failure",
                }
            ],
        )
        steps = [{"run": f"uv run prek run {hook} --all-files"} for hook in c.OMNIK_HOOKS]
        expected = workflow("prek-hooks", steps)

        def changed(actual, ref=expected):
            return compare("omnikinverter", "linting.yaml", actual, ref)

        self.assertFalse(changed(combined))
        self.assertTrue(changed(combined.replace("codespell", "check-ast,codespell")))
        self.assertTrue(changed(combined, workflow("prek-hooks", steps[:-1])))
        self.assertTrue(changed(expected))

    def test_matrix_requires_all_versions_and_fail_fast_disabled(self):
        def tests(**options):
            return workflow(
                "pytest", [], strategy={"matrix": {"python": ["3.14", "3.15"]}, **options}
            )

        def changed(actual):
            return compare("eindhoven", "tests.yaml", actual, tests())

        self.assertFalse(changed(tests(**{"fail-fast": False})))
        self.assertTrue(changed(tests()))
        self.assertTrue(changed(tests(**{"fail-fast": True})))
        self.assertTrue(changed(tests(matrix={}, **{"fail-fast": False})))

    def test_wheel_checks_require_both_reviewed_steps(self):
        def digest(step):
            return hashlib.sha256(json.dumps(step, sort_keys=True).encode()).hexdigest()

        build = {"run": "uv build --no-sources"}
        standard = {"run": "install wheel"}
        cli = {"run": "install wheel && cli --help"}
        reference = workflow(
            "pytest", [{**build, "if": "matrix.python == env.DEFAULT_PYTHON"}, standard]
        )
        actual = workflow("pytest", [build, cli])

        def changed(value, ref=reference):
            return compare("gridnet", "tests.yaml", value, ref)

        with (
            patch.object(c, "STANDARD_WHEEL", digest(standard)),
            patch.dict(c.CLI_WHEELS, {"python-gridnet": digest(cli)}),
        ):
            self.assertFalse(changed(actual))
            self.assertTrue(changed(reference))
            self.assertTrue(changed(workflow("pytest", [build])))
            self.assertTrue(changed(actual.replace("--help", "--version")))
            self.assertTrue(changed(actual, reference.replace("install wheel", "new check")))
            self.assertTrue(
                changed(workflow("pytest", [build, cli], permissions={"contents": "write"}))
            )
