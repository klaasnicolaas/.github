"""Preview or publish the weekly public package audit."""

import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from scripts import activity, audit
from scripts.activity import ROOT

LIST = Path(__file__).with_name("packages.txt")
ISSUE = "repos/klaasnicolaas/.github/issues/30"
LEGACY = "<!-- package-audit:v1 "
MARKER = "<!-- package-audit:v2 "
TEMPLATE = audit.TEMPLATE.split("/")[1]
UNKNOWN = "data unavailable"


def packages():
    names = LIST.read_text().splitlines()
    if (
        not names
        or names != sorted(set(names))
        or not all(re.fullmatch("python-[a-z0-9-]+", n) for n in names)
    ):
        raise ValueError("Check packages.txt")
    return names


def public(repo):
    meta = json.loads(audit.get("repos/" + repo))
    return meta["visibility"] == "public" and not meta["archived"] and meta["full_name"] == repo


def inventory():
    repos = audit.inventory()
    with ThreadPoolExecutor(max_workers=4) as pool:
        if not all(pool.map(public, repos)):
            raise ValueError("Review inventory visibility and archive status before exporting")
    return [repo.split("/")[1] for repo in repos]


def collect(names, titles=None):
    if not public(audit.TEMPLATE):
        raise ValueError("Template unavailable")
    url, reference = audit.snapshot(audit.TEMPLATE)
    defaults = audit.baseline(reference)
    if not audit.matrix(reference) or not reference[".python-version"]:
        raise ValueError("Incomplete template")

    def read(name):
        repo = f"{audit.OWNER}/{name}"
        findings = set()
        try:
            if name != TEMPLATE:
                if not public(repo):
                    return None
                link, files = audit.snapshot(repo)
                _, partial = audit.describe(repo, link, files, reference, url, defaults, findings)
                if partial:
                    return None
            for pull in audit.update_pulls(repo):
                value = f"PR {int(pull['number'])}"
                findings.add(value)
                if titles is not None:
                    titles[name, value] = activity.title(pull.get("title", ""))
        except audit.ERRORS:
            return None
        return findings

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(names, pool.map(read, names)))


def previous(body):
    marker = LEGACY if LEGACY in body else MARKER
    if not body.endswith(" -->") or body.count(LEGACY) + body.count(MARKER) != 1:
        raise ValueError("Dashboard marker missing or ambiguous")
    data = json.loads(body.split(marker)[1][:-4])
    if data is not None:
        for items in data.values():
            if not isinstance(items, list) or not all(
                re.fullmatch(r"[a-zA-Z0-9._ /-]+", item) for item in items
            ):
                raise ValueError("Invalid dashboard data")
    return data


LABELS = "changed pr-labels.yaml extra read access"
TESTS = "changed tests.yaml extra read access"
VERBOSE = "changed tests.yaml verbosity"


def topics(values):
    """Split independent findings before comparing runs, including older snapshots."""
    result = set()
    for value in values:
        if value.startswith("changed "):
            _, file, *reasons = value.split()
            detail = " ".join(reasons)
            for topic in (VERBOSE, TESTS, LABELS):
                _, target, phrase = topic.split(" ", 2)
                if file == target and phrase in detail:
                    result.add(topic)
                    detail = " ".join(detail.replace(phrase, "").split())
            if not detail:
                continue
            value = f"changed {file} {detail}"
        result.add(value)
    return result


def recommendation(label):
    if label == LABELS:
        return (
            "PR labels",
            "Remove `contents: read` from the label job. Keep `pull-requests: read`.",
        )
    if label == TESTS:
        return (
            "Test workflows",
            "Remove redundant `actions: read` from test and coverage jobs. Keep `contents: read`.",
        )
    if label == UNKNOWN:
        return label, "Check repository access and rerun the audit. Prior findings are retained."
    if label.startswith("missing "):
        return label, "Restore the required file from the template or document a local exception."
    if label.startswith("dev "):
        return audit.comparison.display(
            label
        ), "Compare dependency pins and update the outdated side."
    if label.startswith("changed "):
        return audit.comparison.display(
            label
        ), "Compare the linked file with the template and verify the change is intentional."
    return label, {
        "Python differs": "Check supported Python versions, the development pin and CI matrix.",
        "coverage differs": "Check the coverage threshold against the template before changing it.",
        "local runtime bounds": "Verify runtime constraints against the supported dependency versions.",
    }.get(label, "Compare the affected package with the template.")


def link(name, value):
    repo = f"https://github.com/{audit.OWNER}/{name}"
    if value.startswith("PR "):
        return f"[{name} #{value[3:]}]({repo}/pull/{value[3:]})"
    if value.startswith("changed "):
        file = value.split()[1]
        path = file if file in audit.CONFIG else audit.WORKFLOWS + file
        repo += "/blob/HEAD/" + path
    elif value != UNKNOWN and not value.startswith("missing "):
        repo += "/blob/HEAD/pyproject.toml"
    return f"[{name}]({repo})"


def groups(rows):
    result = {}
    for name, items in rows.items():
        for value in sorted(items):
            key = "Update PRs" if value.startswith("PR ") else value
            result.setdefault(key, []).append(link(name, value))
    return result


def details(title, links):
    return f"<details><summary>{title}</summary>\n\n" + ", ".join(links) + "\n\n</details>"


def changes(title, entries):
    if not entries:
        return ""
    lines = [f"### {title}"]
    for key, links in sorted(entries.items()):
        label, advice = recommendation(key)
        lines.append(f"**{label}** · {advice}\n\n" + ", ".join(links))
    return "\n\n".join(lines)


def remaining(label, previous):
    """Losing one reason for a finding is not a new problem in the same file."""
    if not label.startswith("changed "):
        return False
    _, file, *reasons = label.split()
    return any(
        item.startswith(f"changed {file} ") and set(reasons) < set(item.split()[2:])
        for item in previous
    )


def render(old, current, run, progress=None, titles=None):
    state, active, new, resolved = {}, {}, {}, {}
    for name, values in current.items():
        prior = set((old or {}).get(name, []))
        if values is None:
            values = prior | {UNKNOWN}
        if not all(re.fullmatch(r"[a-zA-Z0-9._ /-]+", value) for value in values):
            raise ValueError("Unsafe dashboard label")
        state[name] = sorted(values)
        active[name] = topics(values)
        before = topics(prior) if old is not None else active[name]
        new[name] = {v for v in active[name] - before if not remaining(v, before)}
        resolved[name] = {
            v
            for v in before - active[name]
            if not any(remaining(item, {v}) for item in active[name])
        }

    missing = sum(v is None for v in current.values())
    count = len(current) - int(TEMPLATE in current)
    all_groups = groups(active)
    accepted = all_groups.pop(VERBOSE, [])
    pulls = all_groups.pop("Update PRs", [])
    added = groups(new)
    cleared = groups(resolved)
    for k in (added, cleared):
        k.pop(VERBOSE, None)
        k.pop("Update PRs", None)
    high = [k for k in all_groups if audit.comparison.priority(k) == "High"]
    review = sorted(all_groups.keys() - set(high))
    if missing:
        headline = "Audit incomplete"
    elif high:
        headline = f"{len(high)} urgent " + ("issue" if len(high) == 1 else "issues")
    elif review:
        headline = f"{len(review)} recommended " + (
            "improvement" if len(review) == 1 else "improvements"
        )
    elif pulls:
        headline = "Review pending updates"
    else:
        headline = "Everything is up to date"
    checked = count - sum(v is None for n, v in current.items() if n != TEMPLATE)
    stamp = datetime.now(activity.LOCAL).strftime("%d %b %Y · %H:%M %Z")
    template = "Unavailable" if current.get(TEMPLATE) is None else "Checked"
    parts = [
        f"## {headline}",
        f"[Last audit]({run}) · {stamp} · [Audit guide]({ROOT}/blob/main/docs/maintenance-audit.md)",
        "| Packages checked | Template | Urgent | Improvements | Update PRs |\n"
        "| ---: | --- | ---: | ---: | ---: |\n"
        f"| {checked}/{count} | {template} | {len(high)} | {len(review)} | {len(pulls)} |",
    ]
    if missing:
        parts.append(f"**{missing} unavailable.** Counts include the last known results.")
    if old is None:
        parts.append("Initial baseline recorded.")
    elif added or cleared:
        parts.append(
            f"Since last run · {sum(map(len, added.values()))} new · {sum(map(len, cleared.values()))} resolved across repositories"
        )
    else:
        parts.append("No changes requiring attention since the last run.")

    for title, keys in (("Requires action", sorted(high)), ("Recommended improvements", review)):
        if not keys:
            continue
        parts.append(f"### {title}")
        for key in keys:
            label, advice = recommendation(key)
            links = all_groups[key]
            lines = [f"**{label}** · {len(links)} affected", advice]
            if key in added:
                lines.append(details(f"New in {len(added[key])} repositories", added[key]))
            lines.append(details("Affected repositories", links))
            parts.append("\n\n".join(lines))
    if pulls:
        rows = []
        for name, entries in active.items():
            for value in sorted(entries):
                if value.startswith("PR "):
                    description = (titles or {}).get((name, value)) or "Review update"
                    rows.append(f"- {link(name, value)} · {description}")
        parts.append("### Update PRs\n\n" + "\n".join(rows[:5]))
        if len(rows) > 5:
            parts.append(
                f"<details><summary>More updates ({len(rows) - 5})</summary>\n\n"
                + "\n".join(rows[5:])
                + "\n\n</details>"
            )
    parts.append(activity.section(progress or "Epic activity unavailable."))
    if cleared:
        parts.append("### Resolved since last run")
        for key, links in sorted(cleared.items()):
            parts.append(details(f"{recommendation(key)[0]} · {len(links)}", links))
    if accepted:
        parts.append(
            details(
                f"Accepted differences · compact pytest output in {len(accepted)} packages",
                accepted,
            )
        )
    parts.append(
        f"[Run audit]({ROOT}/actions/workflows/maintenance-audit.yaml) · [Template](https://github.com/{audit.TEMPLATE}) · [Package inventory]({ROOT}/blob/main/scripts/packages.txt)"
    )
    parts.append(MARKER + json.dumps(state, separators=(",", ":")) + " -->")
    body = "\n\n".join(parts)
    if len(body) > 65000:
        raise ValueError("Dashboard too large")
    alerts = changes(
        "New findings",
        {key: links for key, links in added.items() if audit.comparison.priority(key) != "Info"},
    )
    return body, alerts


def write(method, path, body):
    subprocess.run(
        ["gh", "api", "--method", method, path, "--input", "-", "--silent"],
        input=json.dumps({"body": body}),
        text=True,
        check=True,
    )


def publish_body(issue, body):
    if json.loads(audit.get(ISSUE))["body"] != issue["body"]:
        raise ValueError("Dashboard changed during audit")
    write("PATCH", ISSUE, body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inventory", action="store_true")
    mode.add_argument("--refresh-activity", action="store_true")
    mode.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.inventory:
        print("\n".join(inventory()))
        return
    names = [TEMPLATE] + packages()
    issue = json.loads(audit.get(ISSUE))
    if issue["id"] != 7215560527 or issue["state"] != "open":
        raise ValueError("Expected the open dashboard issue")
    old = previous(issue["body"].strip())
    if args.refresh_activity:
        body = activity.refresh(issue["body"], activity.tracking())
        if len(body) > 65000:
            raise ValueError("Dashboard too large")
        if body != issue["body"]:
            publish_body(issue, body)
        return
    titles = {}
    try:
        current = collect(names, titles)
    except audit.ERRORS:
        current = dict.fromkeys(names)
    run = "https://github.com/klaasnicolaas/.github/actions/runs/" + os.getenv(
        "GITHUB_RUN_ID", "preview"
    )
    # Do not publish a partial migration or announce reclassified v1 labels as new.
    if LEGACY in issue["body"]:
        if any(values is None for values in current.values()):
            raise ValueError("Incomplete migration. Retaining previous dashboard.")
        old = None
    try:
        progress = activity.tracking()
    except audit.ERRORS:
        progress = None
    body, added = render(old, current, run, progress, titles)
    if not args.publish:
        print(body)
        return
    if old is None and any(v is None for v in current.values()):
        raise ValueError("Incomplete first baseline")
    publish_body(issue, body)
    if added:
        write("POST", ISSUE + "/comments", f"[Audit run]({run})\n\n{added}")


if __name__ == "__main__":
    main()
