"""Structural comparisons for the Python package audit. Never execute workflow code."""

import hashlib
import json
import re
from collections import Counter
from itertools import zip_longest

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version, InvalidVersion
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError


def parse(text):
    # YAML 1.2 keeps the Actions "on" key distinct from boolean true.
    try:
        return YAML(typ="safe", pure=True).load(text)
    except YAMLError as error:
        raise ValueError("Invalid YAML") from error


def direction(package, template):
    try:
        a, b = Version(package), Version(template)
    except InvalidVersion:
        return "unknown"
    if a == b:
        return "unknown"
    return "package behind" if a < b else "template behind"


def dev_drift(tools, defaults):
    def exact(req):
        spec = list(req.specifier)
        if len(spec) == 1 and spec[0].operator == "==" and not req.marker:
            return spec[0].version
        return ""

    installed = {}
    for value in tools:
        if isinstance(value, str):
            req = Requirement(value)
            installed.setdefault(canonicalize_name(req.name), []).append(req)
    for expected in map(Requirement, defaults):
        name = canonicalize_name(expected.name)
        matches = installed.get(name, [])
        if expected in matches:
            continue
        result = "unknown"
        if len(matches) == 1 and matches[0].extras == expected.extras:
            result = direction(exact(matches[0]), exact(expected))
        yield f"dev {name} {result}"


def display(label):
    if label.startswith("changed "):
        _, file, *reasons = label.split()
        if not reasons:
            return label
        detail = " ".join(reasons)
        labels = []
        for phrase, description in (
            ("extra read access", "additional read access"),
            ("pin unknown", "action pin (direction unknown)"),
            ("pin package behind", "older package pin"),
            ("pin template behind", "older template pin"),
        ):
            if phrase in detail:
                labels.append(description)
                detail = detail.replace(phrase, "")
        if "pin" in reasons:
            detail = detail.replace("steps", "")
        return file + " · " + ", ".join(labels + detail.split())
    if label.startswith("dev "):
        return "Dev dependency · " + label[4:]
    return label


def priority(label):
    if label.startswith("PR ") or (
        label.startswith("changed ")
        and " ".join(label.split()[2:])
        in {"extra read access", "verbosity", "extra read access verbosity"}
    ):
        return "Info"
    if (
        label in ("data unavailable", "Python differs", "coverage differs")
        or label.startswith("missing ")
        or any(word in label.split() for word in ("triggers", "permissions", "pin"))
    ):
        return "High"
    return "Review"


def exceptions(doc, name, notes):
    """Normalize narrow, reviewed variations without ignoring an entire job."""
    if name == ".pre-commit-config.yaml":
        for source in doc.get("repos", []):
            for hook in source.get("hooks", []):
                if (
                    hook.get("id") == "zizmor"
                    and hook.get("files") == r"^\.github/workflows/.*\.ya?ml$"
                    and "types" not in hook
                ):
                    hook.update(files=r"^\.github/workflows/", types=["yaml"])
                    notes.add("workflow YAML filter")
                if hook.get("id") in ("end-of-file-fixer", "trailing-whitespace") and hook.get(
                    "exclude"
                ) in (r"^tests/__snapshots__/.*\.ambr$", r"\.ambr$"):
                    notes.add("snapshot exclusions")
                    del hook["exclude"]
        return
    for job_id, job in doc.get("jobs", {}).items():
        if not isinstance(job, dict):
            raise ValueError("Invalid job")
        if "permissions" in job and job["permissions"] == doc.get("permissions"):
            del job["permissions"]
        if (
            name == "scoreboard.yaml"
            and job_id == "analysis"
            and isinstance(doc.get("on"), dict)
            and "pull_request" not in doc["on"]
            and job.get("if")
            == "github.event.repository.default_branch == github.ref_name || github.event_name == 'pull_request'"
        ):
            job["if"] = "github.event.repository.default_branch == github.ref_name"
            notes.add("inactive PR condition")
        if name == "tests.yaml" and job_id == "coverage" and job.get("environment") == "testing":
            notes.add("testing environment")
            del job["environment"]
        for step in job.get("steps", []):
            step.pop("name", None)  # Step labels are not job/check names.
            uses = step.get("uses", "").split("@")[0]
            options = step.get("with", {})
            if (
                name == "release.yaml"
                and uses == "pypa/gh-action-pypi-publish"
                and options == {"verbose": True, "print-hash": True}
            ):
                del step["with"]
                notes.add("publish logging")
            if (
                name == "release.yaml"
                and job_id == "bluesky"
                and uses == "myConsciousness/bluesky-post"
                and isinstance(options.get("text"), str)
            ):
                options["text"] = "local release text"
                notes.add("release text")
            if name == "tests.yaml" and job_id == "coverage" and uses == "codecov/codecov-action":
                # The pinned action defaults to false. A strict upload is a policy change.
                if options.get("fail_ci_if_error") in (False, "false"):
                    del options["fail_ci_if_error"]
                    if not options:
                        del step["with"]


# Only the repositories reviewed in #38 use these local conventions.
NO_SPELLING_FILE = {
    "python-autarco",
    "python-easyenergy",
    "python-eindhoven",
    "python-eiswarnung",
    "python-gridnet",
    "python-muenster",
    "python-omnikinverter",
    "python-p1monitor",
    "python-powerfox",
    "python-weerlive",
}
IMPLICIT_PYTHON = {"python-namur", "python-odp-amsterdam", "python-omnikinverter"}
UV_JOBS = {
    "linting.yaml": {"codespell", "ruff", "prek-hooks", "yamllint", "zizmor"},
    "tests.yaml": {"pytest", "coverage"},
    "typing.yaml": {"ty"},
    "release.yaml": {"release"},
}
STANDARD_WHEEL = "624b6575f209b391678e539e6049e984977d844b50e4d0ea47c3275ad4d5a6d6"
CLI_WHEELS = {
    "python-gridnet": "115eb188eab05eb4cb69d0f3ccc052c17f7212527b512c39486de71f4653978a",
    "python-easyenergy": "cde846fca5e5c461daf4de577474103d8ce1788bbcbf56d1ac6e849a00cb404c",
}
OMNIK_HOOKS = (
    "check-ast",
    "check-case-conflict",
    "check-docstring-first",
    "check-executables-have-shebangs",
    "check-json",
    "check-merge-conflict",
    "check-symlinks",
    "check-toml",
    "check-xml",
    "check-yaml",
    "detect-private-key",
    "end-of-file-fixer",
    "trailing-whitespace",
)


def implicit_python(actual, expected, notes):
    """Allow just the redundant install between setup-uv and the next step."""
    for i, step in enumerate(expected):
        if i == 0 or i >= len(actual) or step != {"run": "uv python install"}:
            continue
        setup = expected[i - 1]
        if (
            actual[i - 1] == setup
            and setup.get("uses", "").startswith("astral-sh/setup-uv@")
            and setup.get("with", {}).get("python-version")
            in ("${{ matrix.python }}", "${{ env.DEFAULT_PYTHON }}")
            and actual[i] != step
        ):
            expected.pop(i)
            notes.add("Python selected by setup-uv")
            return


def prek_steps(package, actual, expected, notes):
    if package == "python-nednl":
        for step in actual:
            for hook in ("check-ast", "check-case-conflict"):
                if step == {"run": f"uv run prek {hook} --all-files"}:
                    step["run"] = f"uv run prek run {hook} --all-files"
                    notes.add("short prek syntax")
    if package == "python-omnikinverter":
        combined = {
            "env": {
                "SKIP": "codespell,no-commit-to-branch,pytest,ruff-check,ruff-format,ty,yamllint,zizmor"
            },
            "run": "uv run prek run --all-files --show-diff-on-failure",
        }
        individual = [{"run": f"uv run prek run {hook} --all-files"} for hook in OMNIK_HOOKS]
        if expected[-len(individual) :] == individual:
            expected[-len(individual) :] = [combined]
            notes.add("expected combined prek hooks")


def wheel_steps(package, actual, expected, notes):
    # Compare complete parsed steps after removing display names. If a reviewed
    # script disappears, restoring the template alone must not pass silently.
    def digest(step):
        return hashlib.sha256(json.dumps(step, sort_keys=True).encode()).hexdigest()

    for i, step in enumerate(expected):
        if digest(step) != STANDARD_WHEEL:
            continue
        if i == 0 or i >= len(actual) or digest(actual[i]) != CLI_WHEELS[package]:
            return False
        expected[i] = actual[i]
        if package == "python-gridnet" and expected[i - 1] == {
            "run": "uv build --no-sources",
            "if": "matrix.python == env.DEFAULT_PYTHON",
        }:
            del expected[i - 1]["if"]
        notes.add("CLI wheel check")
        return True
    return False


def reviewed_variants(name, repo, a, b, notes, kinds, has_spelling_file):
    owner, _, package = repo.partition("/")
    if owner != "klaasnicolaas":
        return
    if name == ".pre-commit-config.yaml" and package in NO_SPELLING_FILE and not has_spelling_file:
        for source in b.get("repos", []):
            for hook in source.get("hooks", []):
                if hook.get("id") == "codespell" and hook.get("args") == [
                    "--ignore-words=.codespell-ignore"
                ]:
                    del hook["args"]
                    notes.add("no local Codespell ignore file")
    for key, job in a.get("jobs", {}).items():
        other = b.get("jobs", {}).get(key)
        if not isinstance(other, dict):
            continue
        actual, expected = job.get("steps", []), other.get("steps", [])
        if (
            package in IMPLICIT_PYTHON
            and key in UV_JOBS.get(name, ())
            and (name != "release.yaml" or package != "python-omnikinverter")
        ):
            implicit_python(actual, expected, notes)
        if name == "linting.yaml" and key == "prek-hooks":
            prek_steps(package, actual, expected, notes)
        if name == "tests.yaml" and key == "pytest":
            if package == "python-eindhoven" and "strategy" in other:
                other["strategy"].setdefault("fail-fast", False)
                notes.add("expected complete test matrix")
            if package in CLI_WHEELS and not wheel_steps(package, actual, expected, notes):
                kinds.add("scripts")


def differences(a, b, path=()):
    if isinstance(a, dict) and isinstance(b, dict):
        for key in a.keys() | b.keys():
            if key not in a or key not in b:
                yield path + (key,)
            else:
                yield from differences(a[key], b[key], path + (key,))
    elif isinstance(a, list) and isinstance(b, list):
        for left, right in zip_longest(a, b, fillvalue=object()):
            yield from differences(left, right, path + ("item",))
    elif type(a) is not type(b) or a != b:
        yield path


def pins(doc):
    for job in doc.get("jobs", {}).values():
        if isinstance(job, dict):
            for entry in [job, *job.get("steps", [])]:
                if "uses" in entry:
                    yield entry["uses"]


def pin_direction(actual, expected):
    def index(values):
        return {v.partition("@")[0]: v.partition("@")[2] for v in values}

    a, b = index(actual), index(expected)
    if (
        len(a) != sum(actual.values())
        or len(b) != sum(expected.values())
        or a.keys() != b.keys()
        or any(re.fullmatch(r"[a-fA-F0-9]{40,64}", v) for v in (*a.values(), *b.values()))
    ):
        return "unknown"
    results = {direction(a[k], b[k]) for k in a if a[k] != b[k]}
    return results.pop() if len(results) == 1 else "unknown"


FORK_GUARD = "${{ !github.event.repository.fork }}"


def spoolman_defaults(name, template):
    """Apply #544 only to the reference, so removing either condition remains visible."""
    jobs = template.get("jobs", {})
    if name == "release-drafter.yaml" and "update_release_draft" in jobs:
        jobs["update_release_draft"].setdefault("if", FORK_GUARD)
    if name == "tests.yaml":
        for step in jobs.get("coverage", {}).get("steps", []):
            if step.get("uses", "").startswith("codecov/codecov-action@"):
                step.setdefault("if", FORK_GUARD)


def compare_yaml(name, package, template, repo, *, has_spelling_file=True):
    a, b = parse(package), parse(template)
    notes = set()
    if not isinstance(a, dict) or not isinstance(b, dict):
        if name.endswith((".yaml", ".yml")):
            raise ValueError("Expected a YAML mapping")
        return (set() if a == b else {"configuration"}), notes
    if repo == "klaasnicolaas/python-spoolman" and name in ("tests.yaml", "release-drafter.yaml"):
        spoolman_defaults(name, b)
        notes.add("Spoolman fork policy")
    for doc in (a, b):
        exceptions(doc, name, notes)
    kinds = set()
    reviewed_variants(name, repo, a, b, notes, kinds, has_spelling_file)
    for key, job in a.get("jobs", {}).items():
        other = b.get("jobs", {}).get(key)
        if not isinstance(job, dict) or not isinstance(other, dict):
            continue
        left = job.get("permissions", a.get("permissions"))
        right = other.get("permissions", b.get("permissions"))
        if (
            isinstance(left, dict)
            and isinstance(right, dict)
            and right
            and a.get("permissions") == b.get("permissions")
            and (name, key, frozenset(left.keys() - right.keys()))
            in {
                ("tests.yaml", "pytest", frozenset({"actions"})),
                ("tests.yaml", "coverage", frozenset({"actions"})),
                ("pr-labels.yaml", "validate", frozenset({"contents"})),
            }
            and left == {**right, **{k: "read" for k in left.keys() - right.keys()}}
        ):
            kinds.add("extra read access")
            job.pop("permissions", None)
            other.pop("permissions", None)
        if name == "tests.yaml" and key == "pytest":
            for step, ref in zip(job.get("steps", []), other.get("steps", [])):
                if (
                    step.get("run") == "uv run pytest --cov src tests"
                    and ref.get("run") == "uv run pytest -v --cov src tests"
                ):
                    kinds.add("verbosity")
                    step["run"] = ref["run"]
    for path in differences(a, b):
        if path and path[0] == "on":
            kinds.add("triggers")
        elif "permissions" in path:
            kinds.add("permissions")
        elif "run" in path or "entry" in path:
            kinds.add("scripts")
        elif "uses" in path:
            kinds.add("steps")
        else:
            kinds.add("configuration")
    actual, expected = Counter(pins(a)), Counter(pins(b))
    if actual != expected:
        kinds.add("pin " + pin_direction(actual - expected, expected - actual))
    return kinds, notes
