# Python package maintenance audit

Run this from the root of this repository with Python 3.11 or newer and an authenticated GitHub CLI that supports `gh api --slurp`. Read access to [Project 3](https://github.com/users/klaasnicolaas/projects/3), repository contents and pull requests is sufficient.

```sh
python3 scripts/audit.py > maintenance-report.md
```

Open the file in a Markdown preview. Keep the report local because it can contain private repository names and links. The script prints only to standard output and reports setup errors on standard error. The shell redirection creates or replaces the local report. No scheduled job runs this audit.

## Reading the report

The header shows the [package template](https://github.com/klaasnicolaas/pypackage-template) defaults, including requirements from `versions.json`. Each active repository card contributes one section, ordered by repository name. Tasks, retired packages and other inventory entries are excluded. The links use the default branch commit read for each repository. Open pull requests are a separate snapshot.

- Compare the declared Python range with the development pin and the test matrix. The matrix reader supports the template’s inline list in `tests.yaml`. Other formats need manual inspection.
- Review runtime and optional requirements, then compare the dev group in both directions. These are declarations. The audit does not resolve dependencies or check lockfile versions. The existing client bounds reviewed in [#26](https://github.com/klaasnicolaas/.github/issues/26) can differ from new projects.
- Follow the paired file links to review workflow and configuration differences. The audit compares text after stripping outer whitespace. Comments and action pins can produce differences. Configuration covers the Python pin, dev container, Renovate, pre-commit, yamllint, Codecov and the coverage threshold. Package-specific community files are outside this comparison.
- Local workflows and optional Codecov configuration are listed separately from missing required files. Both release variants with and without Bluesky are accepted. Gridnet has CLI wheel checks. EasyEnergy and EnergyZero cap Python below 4 and require 95% coverage. Preserve intentional settings when reviewing changes.
- Open Renovate links include PRs from Renovate accounts or branches starting with `renovate/`. Check these before proposing duplicate work.

Exit code **0** means the audit completed, including when it found differences. **1** means partial results. Check unavailable entries and access before drawing conclusions. **2** means the inventory or template could not be used, for example when the inventory exceeds the 1,000-item request limit. Check authentication and template format before retrying.

## Verification

```sh
python3 -m unittest discover -s scripts/tests -v
```

The tests use in-memory archives and mocked CLI responses. Live data access uses only the project item list and REST GET requests for commit metadata, source archives and open PRs. Archives are read in memory. The audit never checks out code, runs Copier tasks, edits issues or updates project cards. Handle any approved follow-up separately through the [maintenance issue workflow](maintenance-issues.md).
