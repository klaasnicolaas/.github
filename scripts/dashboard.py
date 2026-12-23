"""Preview or publish the weekly public package audit."""

import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts import audit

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


def collect(names):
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
            findings.update(f"PR {int(p['number'])}" for p in audit.update_pulls(repo))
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


def section(title, rows):
    groups = {}
    for name, items in rows.items():
        for value in sorted(items):
            key = "Open update PRs" if value.startswith("PR ") else value
            repo = f"https://github.com/{audit.OWNER}/{name}"
            if key != value:
                link = f"[{name} #{value[3:]}]({repo}/pull/{value[3:]})"
            elif value.startswith(("changed ", "missing ")):
                file = value.split()[1]
                path = file if file in audit.CONFIG else audit.WORKFLOWS + file
                link = (
                    f"[{name}]({repo}/blob/HEAD/{path})"
                    if value.startswith("changed ")
                    else f"[{name}]({repo})"
                )
            elif value == UNKNOWN:
                link = f"[{name}]({repo})"
            else:
                link = f"[{name}]({repo}/blob/HEAD/pyproject.toml)"
            level = audit.comparison.priority(value)
            groups.setdefault((level, key), []).append(link)
    if not groups:
        return ""
    lines = [f"### {title}", ""]
    for (level, label), links in sorted(
        groups.items(), key=lambda item: (("High", "Review", "Info").index(item[0][0]), item[0][1])
    ):
        key = f"{level} · {audit.comparison.display(label)}"
        if len(links) > 3:
            lines.append(
                f"<details><summary>{key} · {len(links)}</summary>\n\n"
                + ", ".join(links)
                + "\n\n</details>\n"
            )
        else:
            lines.append(f"- **{key}** · " + ", ".join(links))
    return "\n".join(lines)


def render(old, current, run):
    new, existing, resolved, state = {}, {}, {}, {}
    for name, values in current.items():
        prior = set((old or {}).get(name, []))
        # Never clear findings on failed reads. Recovery is visible on the next run.
        if values is None:
            values = prior | {UNKNOWN}
        if not all(re.fullmatch(r"[a-zA-Z0-9._ /-]+", value) for value in values):
            raise ValueError("Unsafe dashboard label")
        state[name] = sorted(values)
        if old is None:
            prior = values
        new[name] = values - prior
        existing[name] = values & prior
        resolved[name] = prior - values
    missing = sum(v is None for v in current.values())
    levels = [audit.comparison.priority(label) for values in state.values() for label in values]
    summary = " · ".join(f"{levels.count(level)} {level}" for level in ("High", "Review", "Info"))
    intro = (
        f"[Latest run]({run}) · {len(current) - 1} packages and the template · {missing} unavailable\n\n"
        f"**{summary}**. Direction is unknown unless specified.\n\n"
        "Mondays at 08:15 Amsterdam time. Differences are review hints. "
        "Unavailable entries retain their last results. No package is changed.\n\n"
        "[How to read this report](https://github.com/klaasnicolaas/.github/blob/main/docs/maintenance-audit.md)"
    )
    added = section("New", new)
    alerts = section(
        "New",
        {
            n: {v for v in values if audit.comparison.priority(v) != "Info"}
            for n, values in new.items()
        },
    )
    parts = [
        intro,
        added,
        section("Existing", existing),
        section("Resolved since last run", resolved),
        MARKER + json.dumps(state, separators=(",", ":")) + " -->",
    ]
    body = "\n\n".join(filter(None, parts))
    if len(body) > 65000:
        raise ValueError("Dashboard too large")
    return body, alerts


def write(method, path, body):
    subprocess.run(
        ["gh", "api", "--method", method, path, "--input", "-", "--silent"],
        input=json.dumps({"body": body}),
        text=True,
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inventory", action="store_true")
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
    try:
        current = collect(names)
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
    body, added = render(old, current, run)
    if not args.publish:
        print(body)
        return
    if old is None and any(v is None for v in current.values()):
        raise ValueError("Incomplete first baseline")
    if json.loads(audit.get(ISSUE))["body"] != issue["body"]:
        raise ValueError("Dashboard changed during audit")
    write("PATCH", ISSUE, body)
    if added:
        write("POST", ISSUE + "/comments", f"[Audit run]({run})\n\n{added}")


if __name__ == "__main__":
    main()
