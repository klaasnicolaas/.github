"""Public maintenance activity for the Python package dashboard."""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from scripts import audit

ROOT = f"https://github.com/{audit.OWNER}/.github"
START = "<!-- maintenance-activity:start -->"
END = "<!-- maintenance-activity:end -->"
EPIC = re.compile(r"^<!-- maintenance:[\w.-]+:epic:klaasnicolaas/\.github -->\s*$", re.M)
LOCAL = ZoneInfo("Europe/Amsterdam")


def title(value):
    """Keep Markdown, mentions and table delimiters out of untrusted titles."""
    text = " ".join(value.split())[:115]
    return re.sub(r"[^\w .,-]", lambda m: f"&#{ord(m[0])};", text).replace("_", "&#95;")


def progress(issue):
    summary = issue.get("sub_issues_summary") or {}
    if summary.get("total"):
        total = int(summary["total"])
        unit = "task" if total == 1 else "tasks"
        return f"{int(summary['completed'])}/{total} {unit}"
    checks = re.findall(r"^- \[([ xX])\]", issue["body"], re.M)
    if checks:
        return f"{sum(x != ' ' for x in checks)}/{len(checks)} steps"
    return "—"


def table(issues, date_key):
    heading = "Completed" if date_key == "closed_at" else "Updated"
    rows = [f"| Epic | Progress | {heading} |", "| --- | ---: | --- |"]
    for issue in issues:
        number = int(issue["number"])
        link = f"[#{number} {title(issue['title'])}]({ROOT}/issues/{number})"
        date = datetime.fromisoformat(issue[date_key]).astimezone(LOCAL)
        rows.append(f"| {link} | {progress(issue)} | {date:%d %b %Y} |")
    return "\n".join(rows)


def overview(pages):
    opened, completed = [], []
    for page in pages:
        for issue in page:
            if (
                "pull_request" in issue
                or issue["user"]["login"] != audit.OWNER
                or not EPIC.search(issue.get("body") or "")
            ):
                continue
            if issue["state"] == "open":
                opened.append(issue)
            elif issue.get("state_reason") == "completed" and issue.get("closed_at"):
                completed.append(issue)
    opened.sort(key=lambda i: (i["updated_at"], i["number"]), reverse=True)
    completed.sort(key=lambda i: (i["closed_at"], i["number"]), reverse=True)
    parts = [
        "### Open maintenance",
        table(opened, "updated_at") if opened else "No open maintenance epics.",
    ]
    if completed:
        parts.extend(["### Recently completed", table(completed[:5], "closed_at")])
        if len(completed) > 5:
            earlier = completed[5:30]
            parts.append(
                f"<details><summary>Earlier epics ({len(earlier)})</summary>\n\n"
                + table(earlier, "closed_at")
                + "\n\n</details>"
            )
    return "\n\n".join(parts)


def tracking():
    pages = json.loads(
        audit.get(
            f"repos/{audit.OWNER}/.github/issues?state=all&creator={audit.OWNER}&per_page=100",
            "--paginate",
            "--slurp",
        )
    )
    return overview(pages)


def section(content):
    return f"{START}\n{content}\n{END}"


def refresh(body, content):
    """Preserve the previous audit's findings, links and comparison snapshot."""
    if body.count(START) != 1 or body.count(END) != 1 or body.index(END) < body.index(START):
        raise ValueError("Run a full audit to initialize the activity section")
    return body.split(START)[0] + section(content) + body.split(END)[1]
