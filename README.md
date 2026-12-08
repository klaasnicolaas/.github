# GitHub defaults

Shared configuration for repositories owned by `klaasnicolaas`.

Python-package workflows remain fully local. This repository supplies shared configuration that their actions and tools can load; it does not replace package workflows with reusable callers. Central label synchronization is the agreed exception and remains here.

## Community defaults

Funding, generic issue forms and the pull request template live in `.github/`. GitHub uses these for repositories under `klaasnicolaas` when no local override exists. Add the issue-form labels (`bug`, `enhancement`, `new-feature`) to this repository and consumers before adoption.

Keep local files for intentional differences. In particular, an existing `ISSUE_TEMPLATE/config.yml` or valid issue form disables inheritance of the whole issue-template folder. Gridnet retains its Discussions link and local forms; Glow retains its hardware-specific issue and PR templates. Their identical funding files can be removed.

New personal packages use the account defaults through the package template's community-defaults option. Other owners can keep generated local templates and funding choices or opt into their own account defaults.

## Release Drafter

The default lives in `.github/release-drafter.yml`. Release Drafter automatically uses it when a repository under this owner has no local configuration. Keep the Release Drafter workflow in each repository; no `config-name` input is needed.

A repository can override the default with its own `.github/release-drafter.yml`, or extend it to override individual settings:

```yaml
---
_extends: klaasnicolaas/.github
name-template: "service-v$RESOLVED_VERSION"
```

Repositories under a different owner use that owner's defaults. The shared configuration uses Release Drafter v7.7.0's current syntax.

## Labels

`labels/base.yml` is synchronized by `.github/workflows/sync-labels.yaml`. Pull requests preview changes using the read-only workflow token; merges to `main` apply them. Manual runs are also supported. Extra repository labels are preserved.

The target list covers all 27 active personal Python packages, the package template, Home Assistant Glow, github-config and this repository. New repositories must be added to the list and token access before removing their local label sync. RoadSum uses the same blueprint in a separate private-repository step: same-repository PRs preview with `LABEL_SYNC_TOKEN`, while fork PRs skip that step. The token must also have Issues read/write access to `klaasnicolaas/roadsum`. Retired packages and repositories under other owners are excluded.

For synchronization, add the `LABEL_SYNC_TOKEN` Actions secret here: a fine-grained token with Issues read/write access to every listed target repository. The built-in workflow token cannot update other repositories. Extend token access when adding a target. Previews can read labels from these public repositories without that secret.

## Renovate

Python packages retain only this `.github/renovate.json`, plus any repository-specific overrides:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["github>klaasnicolaas/.github:renovate-python"]
}
```

`renovate-base.json` contains common scheduling, dashboard and GitHub Actions policy. `renovate-python.json` extends it with Python dependency rules. Glow extends the base and keeps its npm-specific rule locally; github-config keeps its custom manager paths. The Python preset remains backward-compatible for existing consumers; `.github/renovate.json` maintains this repository's own action dependencies. CI runs the official Renovate validator.

## Migration

The initial release/label pilot is merged: central defaults #1, github-config #443, Gridnet #1309 and template #579. Gridnet has successfully loaded the central Release Drafter policy. Community-default adoption follows the same order: publish defaults, exclude legacy sync paths, then remove redundant consumer files.

New packages generated from the template need to be added to the central label target list. Other owners should configure their own central defaults and label synchronization. Workflows, licenses, tests and package metadata remain local.

For the remaining legacy files, see the [github-config inventory and migration plan](docs/github-config-migration.md).
