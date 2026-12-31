# Python package maintenance audit

Run this from the root of this repository with Python 3.11 or newer and an authenticated GitHub CLI that supports `gh api --slurp`. Read access to [Project 3](https://github.com/users/klaasnicolaas/projects/3), repository contents and pull requests is sufficient.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --require-hashes -r scripts/requirements-audit.txt
python3 scripts/audit.py > maintenance-report.md
```

Open the file in a Markdown preview. Keep the report local because it can contain private repository names and links. The script prints only to standard output and reports setup errors on standard error. The shell redirection creates or replaces the local report. No scheduled job runs this audit.

## Reading the report

The header shows the [package template](https://github.com/klaasnicolaas/pypackage-template) defaults, including requirements from `versions.json`. Each active repository card contributes one section, ordered by repository name. Tasks, retired packages and other inventory entries are excluded. The links use the default branch commit read for each repository. Open pull requests are a separate snapshot.

- Compare the declared Python range with the development pin and the test matrix. The matrix reader accepts inline and block lists of quoted versions at `jobs.pytest.strategy.matrix.python`. Dynamic expressions require manual inspection.
- Review runtime and optional requirements, then compare the dev group in both directions. These are declarations. The audit does not resolve dependencies or check lockfile versions. The existing client bounds reviewed in [#26](https://github.com/klaasnicolaas/.github/issues/26) can differ from new projects.
- Follow the paired file links to review workflow and configuration differences. YAML 1.2 parsing ignores comments, indentation style and mapping order. Lists, triggers, job names, effective permissions, action references and script content are compared. A # inside a shell command is part of the script. Non-YAML configuration is compared as text. Configuration covers the Python pin, dev container, Renovate, pre-commit, yamllint, Codecov and the coverage threshold. Package-specific community files are outside this comparison.
- Local workflows and optional Codecov configuration are listed separately from missing required files. Both release variants with and without Bluesky are accepted. Gridnet has CLI wheel checks. EasyEnergy and EnergyZero cap Python below 4 and require 95% coverage. Preserve intentional settings when reviewing changes.
- Update links include Renovate, Dependabot and GitHub Actions PRs that update versions.json or dependencies. Check these before proposing duplicate work.

Exit code **0** means the audit completed, including when it found differences. **1** means partial results. Check unavailable entries and access before drawing conclusions. **2** means the inventory or template could not be used, for example when the inventory exceeds the 1,000-item request limit. Check authentication and template format before retrying.

### Priorities and exceptions

- **High** flags missing required files, unavailable data, Python or coverage mismatches, trigger changes, action pin differences and permission changes other than extra read access. Review these first. A difference alone does not establish a defect.
- **Review** covers other configuration, script and dependency differences. Exact development pins and comparable action version tags can identify which side is behind. Treat ranges, different extras, SHA changes and ambiguous comparisons as unknown. Version comments are never used as proof of which commit is newer.
- **Info** shows update PRs, the reviewed label and test read permissions and the known pytest verbosity difference. These stay visible without comment notifications.

The manual report lists local context. Accepted variations include snapshot exclusions, the workflow YAML filter, the testing environment, PyPI logging, Bluesky text and the inactive Scorecard PR condition. Step labels are ignored. Job names remain significant.

Codecov upload errors are non-blocking. The pinned action defaults to false for `fail_ci_if_error`. An explicit false matches an omitted setting. An explicit true requires review. Tests, local thresholds and coverage processing remain separate checks.

[Spoolman #544](https://github.com/klaasnicolaas/python-spoolman/pull/544) skips the Release Drafter job and Codecov upload on forks. The audit expects those two conditions only in Spoolman. Removing or changing a condition produces a finding.

### Reviewed package variants

The [review of 25 findings](https://github.com/klaasnicolaas/.github/issues/38) applies only to the named clients. The manual report describes the local choices. Permission differences and pytest verbosity keep their own priority.

- The ten clients in `NO_SPELLING_FILE` omit the Codespell argument when the ignore file is absent. Adding a file without updating the hook or referencing an absent file triggers review.
- Namur, ODP Amsterdam and Omnik Inverter can omit the separate Python installation immediately after an identical setup-uv step that selects Python. For release workflows this applies only to Namur and ODP Amsterdam.
- NED.nl can use the short form of the AST and case-conflict commands. Omnik Inverter runs the hooks together with a specific skip list and also checks the lockfile. Its hook definitions are compared separately.
- Eindhoven keeps `fail-fast: false`. Gridnet builds wheels across the matrix. Gridnet and EasyEnergy have distinct CLI checks. The audit compares fingerprints of the parsed standard and client wheel steps after removing display names. Review both scripts, their conditions and their environments before updating a fingerprint in `scripts/comparison.py`.

## Verification

```sh
python3 -m unittest discover -s scripts/tests -v
```

The tests use in-memory archives and mocked CLI responses. Live data access uses only the project item list and REST GET requests for commit metadata, source archives and open PRs. Archives are read in memory. The audit never checks out code, runs Copier tasks, edits issues or updates project cards. Handle any approved follow-up separately through the [maintenance issue workflow](maintenance-issues.md).

## Weekly dashboard

[Python package audit](https://github.com/klaasnicolaas/.github/actions/workflows/maintenance-audit.yaml) runs Mondays at 08:15 Europe/Amsterdam. Use **Run workflow** on main for an extra check. Preview locally with `python3 -m scripts.dashboard`. The workflow uses the built-in repository token with contents read and issues write. No package write access, private project token or label sync credential is needed.

[Dashboard #30](https://github.com/klaasnicolaas/.github/issues/30) is a persistent open issue. Its body is generated, including a hidden comparison snapshot. Use comments for discussion and subscribe to the issue for notifications. The first complete run establishes a silent baseline. The first migration from v1 to v2 also requires a complete read and creates a silent baseline. A failed migration leaves the previous issue intact. Subsequent runs comment only for new High or Review entries. Resolved findings appear for one run. The workflow never opens package PRs or applies changes.

The headline counts distinct problems. Expand each recommendation for links to affected files. A package can appear under multiple recommendations. The change summary counts affected repository and problem pairs. Compact pytest output is accepted and collapsed. Update PRs show the repository, PR number and title. The five first entries are visible and the rest expand on demand. When all checks are clear and no updates are pending, the dashboard says “Everything is up to date”.

The summary shows how many packages were checked, whether the template was available, the number of urgent and recommended actions, and the number of open updates. Dates and times use Europe/Amsterdam. Permission advice applies only to extra contents read access for label validation and actions read access for pytest or coverage. Other permission changes require attention.

### Automatic epic tracking

Create epics through [the maintenance issue workflow](maintenance-issues.md). The dashboard reads all pages of public issues authored by the repository owner and matches the epic marker written by `scripts/maintenance.py`. It ignores tasks, pull requests and issues closed without completion. It lists open work by last update and the five most recently completed epics by closing time. The previous 25 completions are available in a collapsed table. Progress uses GitHub sub-issue counts when available and falls back to top-level checklist items.

Opening, editing, closing or reopening a marked epic refreshes only the activity section. A change to a task in another repository appears on the next epic edit or full audit. This uses the existing repository token. The activity refresh never posts comments or advances the package comparison baseline. The weekly and manual audits rebuild both sections. A failed activity lookup during the full audit is reported separately from package health.

Both snapshots are grouped before comparison. Removing an additional reason from an existing finding or changing pytest verbosity alone does not announce a new problem. The original snapshot remains available for the next run. Failed reads retain prior findings and add an availability warning. A template outage affects the whole comparison. Use the manual report for exact versions and commit links.

### Changing the inventory

For a new package, first check [PyFleet’s inventory criteria](https://github.com/klaasnicolaas/python-maintenance/blob/main/README.md#inventory-review). Verify that the repository belongs to `klaasnicolaas`, is public and active, and is neither a fork nor a template. Inspect the root `pyproject.toml` for the matching distribution name and build backend without running package code.

Confirm that [Project 3](https://github.com/users/klaasnicolaas/projects/3) has an item with Item Kind `Repository`, Lifecycle `Active` and Repository Name `klaasnicolaas/python-example` (substitute the actual name).

Scheduled runs use [a reviewed list of public packages](../scripts/packages.txt). Refresh it locally after adding or retiring packages in Project 3. The export validates public visibility and archive status. Review the diff before replacing the list and include the change in a PR.

```sh
python3 -m scripts.dashboard --inventory > /tmp/maintenance-packages.txt
diff -u scripts/packages.txt /tmp/maintenance-packages.txt
```

Pin the GitHub node ID in [PyFleet’s repository_ids.json](https://github.com/klaasnicolaas/python-maintenance/blob/main/repository_ids.json) under the exact name from `scripts/packages.txt`. Obtain it with `gh repo view klaasnicolaas/python-example --json id --jq .id`. A missing ID leaves the package **Unverified** and excluded from collection. Investigate any ID mismatch before replacing an entry.

Compare the proposed files for identical, alphabetically sorted names and unique names and IDs. Run `python3 -m unittest test_discovery` in `python-maintenance`. Link the two PRs when both files change. After both changes merge and PyFleet refreshes successfully, verify that Packages lists the package and Inventory review no longer flags it.

Removed packages drop out of the report. Removal is not counted as a fix.
