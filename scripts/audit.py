#!/usr/bin/env python3
"""Read-only Python package inventory report for Project 3."""

import io
import json
import re
import subprocess
import sys
import tarfile
import tomllib
from concurrent.futures import ThreadPoolExecutor

if __package__:
    from . import comparison
else:
    import comparison

OWNER = "klaasnicolaas"
TEMPLATE = f"{OWNER}/pypackage-template"
PROJECT = f"https://github.com/users/{OWNER}/projects/3"
WORKFLOWS = ".github/workflows/"
TESTS = WORKFLOWS + "tests.yaml"
CONFIG = (
    ".python-version",
    ".devcontainer/devcontainer.json",
    ".github/renovate.json",
    ".pre-commit-config.yaml",
    ".yamllint",
    "codecov.yml",
)
ERRORS = (
    OSError,
    subprocess.SubprocessError,
    tarfile.TarError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    RecursionError,
)


def get(path, *args):
    return subprocess.check_output(
        ["gh", "api", "--method", "GET", path, *args], timeout=90, stderr=subprocess.PIPE
    )


def inventory():
    data = json.loads(
        subprocess.check_output(
            [
                "gh",
                "project",
                "item-list",
                "3",
                "--owner",
                OWNER,
                "--limit",
                "1000",
                "--format",
                "json",
            ],
            timeout=90,
        )
    )
    if len(data["items"]) != data["totalCount"]:
        raise ValueError("Incomplete inventory")
    names = {
        item["repository name"]
        for item in data["items"]
        if item.get("item kind") == "Repository" and item.get("lifecycle") == "Active"
    }
    if not names or not all(re.fullmatch(r"klaasnicolaas/[\w.-]+", n) for n in names):
        raise ValueError("Check active repository names")
    return sorted(names)


def snapshot(repo):
    base = f"repos/{repo}"
    sha = json.loads(get(base + "/commits/HEAD"))["sha"]
    prefix = "template/" if repo == TEMPLATE else ""
    files = {}
    # Never extract an archive to disk or run project code.
    with tarfile.open(fileobj=io.BytesIO(get(base + "/tarball/" + sha)), mode="r:gz") as archive:
        for entry in archive:
            path = entry.name.partition("/")[2]
            relative = path.removeprefix(prefix)
            if path == prefix + ".codespell-ignore" and entry.isfile():
                files[relative] = ""  # Only presence matters.
                continue
            if entry.isfile() and (
                path == "versions.json"
                or (
                    path.startswith(prefix)
                    and (
                        relative.startswith(WORKFLOWS)
                        or relative in (*CONFIG, "pyproject.toml", "pyproject.toml.j2")
                    )
                )
            ):
                text = archive.extractfile(entry).read().decode()
                files[relative] = (
                    text if relative.endswith((".yaml", ".yml", ".j2")) else text.strip()
                )
    if not files:
        raise ValueError("Empty snapshot")
    return f"https://github.com/{repo}/blob/{sha}/{prefix}", files


def update_pull(p):
    author = (p.get("user") or {}).get("login")
    branch = p["head"]["ref"]
    if author in (
        "renovate[bot]",
        "renovate",
        "renovate-bot",
        "dependabot[bot]",
    ) or branch.startswith(("renovate/", "dependabot/")):
        return True
    return author in ("github-actions[bot]", "github-actions") and (
        branch.startswith(("chore/update-versions", "update-dependencies"))
        or bool(re.search(r"(?i)update (versions\.json|dependencies)", p.get("title", "")))
    )


def update_pulls(repo):
    pages = json.loads(get(f"repos/{repo}/pulls?state=open&per_page=100", "--paginate", "--slurp"))
    return [p for page in pages for p in page if update_pull(p)]


def updates(repo):
    return ", ".join(f"[#{p['number']}]({p['html_url']})" for p in update_pulls(repo)) or "none"


def matrix(files):
    doc = comparison.parse(files.get(TESTS, "")) or {}
    values = (
        doc.get("jobs", {}).get("pytest", {}).get("strategy", {}).get("matrix", {}).get("python")
    )
    if isinstance(values, list) and all(isinstance(v, str) for v in values):
        return values
    return None


def baseline(files):
    # Read only literal values from Copier. Never evaluate Jinja or Copier tasks.
    source = files["pyproject.toml.j2"]

    def literal(key):
        line = next((s for s in source.splitlines() if s.startswith(key + " =")), "")
        return tomllib.loads(line)[key]

    versions = json.loads(files["versions.json"])["versions"]
    deps = [k + v for k, v in versions["main"].items()]
    dev = []
    for name, spec in versions["dev"].items():
        if isinstance(spec, dict):
            if spec.get("extras"):
                name += "[" + ",".join(spec["extras"]) + "]"
            spec = spec["version"]
        dev.append(name + "==" + spec)
    return literal("requires-python"), literal("fail_under"), deps, dev


def variants(path, source):
    if path != WORKFLOWS + "release.yaml.j2":
        return {source}
    start, block = source.split("{%- if bluesky_on_release %}")
    optional, end = block.split("{%- endif %}")
    return {
        re.sub(r"\{\{ '(.*?)' \}\}", r"\1", text).strip()
        for text in (start.rstrip() + end, start.rstrip() + optional.rstrip() + end)
    }


def compare(files, reference, url, template_url, findings=None, repo="", context=None):
    differences = []
    paths = set(CONFIG) | {
        k.removesuffix(".j2") for k in files.keys() | reference.keys() if k.startswith(WORKFLOWS)
    }
    for path in sorted(paths):
        source = path if path in reference else path + ".j2"
        name = path.removeprefix(WORKFLOWS)
        if source not in reference:
            if path in files:
                differences.append(f"local [{name}]({url}{path})")
            continue
        link = f"[template]({template_url}{source})"
        if path not in files:
            label = "optional" if path == "codecov.yml" else "missing"
            if findings is not None and label == "missing":
                findings.add("missing " + name)
            differences.append(f"{label} [{name}]({template_url}{source})")
        else:
            candidates = variants(source, reference[source])
            # Some clients deliberately require more than the template. Even a
            # byte-for-byte match can mean that a local safeguard was removed.
            if files[path] in candidates and name not in (
                "tests.yaml",
                "linting.yaml",
                "release-drafter.yaml",
                ".pre-commit-config.yaml",
            ):
                continue
            if path.endswith((".yaml", ".yml", ".yamllint")):
                if len(candidates) > 1:
                    has_bluesky = "bluesky" in comparison.parse(files[path])["jobs"]
                    candidates = {
                        c
                        for c in candidates
                        if ("bluesky" in comparison.parse(c)["jobs"]) == has_bluesky
                    }
                (candidate,) = candidates
                kinds, notes = comparison.compare_yaml(
                    name,
                    files[path],
                    candidate,
                    repo,
                    has_spelling_file=".codespell-ignore" in files,
                )
                if context is not None:
                    context.extend(sorted(notes))
                if not kinds:
                    continue
            else:
                kinds = {"configuration"}
            reason = " ".join(sorted(kinds))
            if findings is not None:
                findings.add(f"changed {name} {reason}")
            differences.append(f"[{name}]({url}{path}) ({link})")
    return differences


def normalized(values):
    def requirement(value):
        match = re.match(r"([A-Za-z0-9._-]+)(.*)", value.strip())
        if not match:
            raise ValueError("Invalid dependency")
        name, spec = match.groups()
        return re.sub("[-_.]+", "-", name.lower()) + spec.strip().removeprefix("(").removesuffix(
            ")"
        )

    return {requirement(v) for v in values}


def describe(repo, url, files, reference, template_url, defaults, findings=None):
    required, threshold, runtime, dev = defaults
    if "pyproject.toml" not in files:
        return ["Missing pyproject.toml", *compare(files, reference, url, template_url)], True
    project = tomllib.loads(files["pyproject.toml"])
    meta = project["project"]
    py = meta["requires-python"]
    gate = project["tool"]["coverage"]["report"]["fail_under"]
    deps = meta.get("dependencies", [])
    groups = meta.get("optional-dependencies", {})
    tools = project.get("dependency-groups", {}).get("dev", [])
    versions = matrix(files)
    pin = files.get(".python-version")
    notes = []
    energy = repo in (OWNER + "/python-easyenergy", OWNER + "/python-energyzero")
    capped = energy and py == required + ",<4.0"
    if capped:
        notes.append("local Python <4 cap")
    if (
        (py != required and not capped)
        or versions != matrix(reference)
        or pin != reference[".python-version"]
    ):
        notes.append("Python differs" if versions and pin else "Python data incomplete")
    if gate != threshold:
        stronger = energy and gate == 95 and gate > threshold
        notes.append("intentional stricter coverage" if stronger else "coverage differs")
    if normalized(runtime) - normalized(deps):
        reviewed = (
            {"aiohttp>=3.13.5,<4.0.0", "yarl>=1.23.0,<2.0.0"}
            if energy
            else {"aiohttp>=3.10.5", "yarl>=1.9.3"}
        )
        if reviewed <= normalized(deps) and normalized(runtime) == {
            "aiohttp>=3.14.0",
            "yarl>=1.25.0",
        }:
            notes.append(
                "reviewed client bounds ([#26](https://github.com/klaasnicolaas/.github/issues/26))"
            )
        else:
            notes.append("local runtime bounds")
    extra = [f"{k}: {', '.join(v)}" for k, v in groups.items()]
    if findings is None:
        findings = set()
    changes = compare(files, reference, url, template_url, findings, repo, notes)
    findings.update(set(notes) & {"Python differs", "coverage differs", "local runtime bounds"})
    findings.update(comparison.dev_drift(tools, dev))
    return [
        "Priorities: "
        + ", ".join(f"{comparison.priority(v)} · {comparison.display(v)}" for v in sorted(findings))
        if findings
        else "",
        f"[Python]({url}pyproject.toml) {py}, [pin]({url}.python-version) {pin or 'missing'}, "
        f"[CI]({url}{TESTS}) {', '.join(versions or []) or 'unavailable'}, coverage {gate}%",
        "Context: " + ", ".join(dict.fromkeys(notes)) if notes else "",
        "Runtime: " + ", ".join(deps + extra or ["none"]),
        "Dev only here: " + ", ".join(sorted(normalized(tools) - normalized(dev)) or ["none"]),
        "Dev only in template: "
        + ", ".join(sorted(normalized(dev) - normalized(tools)) or ["none"]),
        "File differences: " + ", ".join(changes or ["none"]),
    ], not versions


def main():
    try:
        repos = inventory()
        url, reference = snapshot(TEMPLATE)
        defaults = baseline(reference)
        if not matrix(reference) or not reference[".python-version"]:
            raise ValueError("Incomplete baseline")
    except ERRORS as error:
        print(f"Inventory or template unavailable ({type(error).__name__})", file=sys.stderr)
        return 2
    py, gate, deps, dev = defaults
    print(f"# [Project 3]({PROJECT}) · {len(repos)} active packages\n")
    print(
        f"[Template]({url}pyproject.toml.j2) {py}, pin {reference['.python-version']}, "
        f"CI {', '.join(matrix(reference))}, coverage {gate}%  "
    )
    print(f"[Runtime]({url.removesuffix('template/')}versions.json) {', '.join(deps)}  ")
    print("Dev: " + ", ".join(dev))
    print(
        "\nHigh and Review show differences. Direction is unknown unless specified. Local choices are context."
    )

    partial = False
    try:
        print("Open template update PRs: " + updates(TEMPLATE))
    except ERRORS:
        print("Open template update PRs: unavailable")
        partial = True

    def audit(repo):
        incomplete = False
        try:
            link, files = snapshot(repo)
            lines, incomplete = describe(repo, link, files, reference, url, defaults)
        except ERRORS as error:
            lines = [f"Package data unavailable ({type(error).__name__})"]
            incomplete = True
        try:
            prs = updates(repo)
        except ERRORS:
            prs = "unavailable"
            incomplete = True
        return [
            f"\n## [{repo}](https://github.com/{repo})\n",
            *lines,
            "Open update PRs: " + prs,
        ], incomplete

    with ThreadPoolExecutor(max_workers=4) as pool:
        for lines, incomplete in pool.map(audit, repos):
            print(lines[0])
            for line in lines[1:]:
                if line:
                    print("- " + line)
            partial |= incomplete
    print("\n**Incomplete data**" if partial else "\nAll sources available.")
    return int(partial)


if __name__ == "__main__":
    sys.exit(main())
