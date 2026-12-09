# Cattle API model generation

This document describes how the C# models in `DevHubLivestockRegService/DevHub/Models/Generated/Models.g.cs` are generated from the cattle API's OpenAPI spec. It covers the workflows, the manual and scheduled entry points, and what happens when the cattle build fails.

## Overview

The models come from the OpenAPI document (`Api.json`) published by the `DEFRA/lis-api-cattle` service. Three pieces turn that document into a pull request:

| Piece | File | Role |
| --- | --- | --- |
| Spec build | [sync-cattle-api-models.yml](../.github/workflows/sync-cattle-api-models.yml) | Builds the cattle service, obtains `Api.json`, and uploads it as the `cattle-openapi` artifact. Then calls the regenerate workflow. |
| Scheduled wrapper | [scheduled-sync-cattle-api-models.yml](../.github/workflows/scheduled-sync-cattle-api-models.yml) | Runs the sync on a schedule, with daily retries if the cattle build fails. |
| Regenerate | [regenerate-models.yml](../.github/workflows/regenerate-models.yml) | Downloads the spec, runs NSwag, applies the number-handling patch, and opens or updates a PR. |

The number-handling patch is described in [nswag-json-number-handling/SKILL.md](../.github/skills/nswag-json-number-handling/SKILL.md).

```
lis-api-cattle (main)
        │
        ▼
sync-cattle-api-models.yml  ── build-spec job ──►  artifact: cattle-openapi (Api.json)
        │                                                  │
        │ needs: build-spec                                ▼
        └──────────────► regenerate-models.yml  ── NSwag + patch ──► PR (chore/regenerate-nswag-models-<branch>)
```

## Entry points

### Manual

1. **Workflow dispatch (CI).** Run **Sync Cattle API Models** from the Actions tab (`workflow_dispatch` on `sync-cattle-api-models.yml`). The regenerate job opens a PR whose base is the branch you selected, because `SOURCE_BRANCH` is set from `github.ref_name`.
2. **Local regeneration.** Follow the "Local" steps in the number-handling skill: copy `Api.json` into the Models folder, run `dotnet tool run nswag run`, run the patch script, delete the temporary copy, and build the project. Use this when you have a spec file and want to test changes without CI.

### Scheduled

[scheduled-sync-cattle-api-models.yml](../.github/workflows/scheduled-sync-cattle-api-models.yml) runs at **00:00 UTC, Sunday to Wednesday** (`cron: '0 0 * * 0-3'`). That is the first attempt plus three daily retries.

Before the sync runs, the `check-retry` job looks at this workflow's runs from the last 3 days (excluding the current run). For each one it checks whether the `Build solution` step succeeded:

- If any run already built the spec, `check-retry` sets `should_run=false` and the `sync` job is skipped.
- Otherwise `should_run=true` and the sync runs.

The result is that the retries stop as soon as a build passes, and the schedule does nothing for the rest of that window.

## The spec build (`sync-cattle-api-models.yml`)

The `build-spec` job:

1. **Check out** `DEFRA/lis-api-cattle` `main` into `lis-api-cattle/` with `fetch-depth: 10`.
2. **Set up .NET** using `lis-api-cattle/global.json`.
3. **Build solution**: `dotnet build lis-api-cattle/Cattle.slnx`, with `continue-on-error: true`. The job continues even if the build fails. The step is named `build` so later steps can read its outcome.
4. **Stage OpenAPI document** (only if the build succeeded): copies `lis-api-cattle/src/Api/obj/Api.json` to `spec-out/Api.json` and sets `staged=true`. If the file is missing, `staged` is not set and the fallback runs.
5. **Build most recent passing cattle commit** (only if not staged): see [Failure pathways](#failure-pathways).
6. **Upload OpenAPI document**: uploads `spec-out/Api.json` as the `cattle-openapi` artifact, with `if-no-files-found: error`.

The `regenerate-models` job depends on `build-spec` (`needs: build-spec`). If `build-spec` fails, the regenerate job is skipped and no PR is created or updated.

## Regeneration (`regenerate-models.yml`)

This workflow only runs through `workflow_call`, from `sync-cattle-api-models.yml`. It:

1. Checks out the code, sets up .NET 10, and restores the NSwag tool.
2. Downloads the `cattle-openapi` artifact to `$RUNNER_TEMP/spec`.
3. Copies `Api.json` into `DevHubLivestockRegService/DevHub/Models/`, creates `Generated/`, and runs `dotnet tool run nswag run nswag.json`.
4. Runs `add_json_number_handling.py` against the copied spec and `Generated/Models.g.cs`. The output goes to the job log and the step summary.
5. Deletes the temporary `Api.json` copy (`if: always()`).
6. **Creates the PR**, but only if `Models.g.cs` changed:
   - Starts from the existing `chore/regenerate-nswag-models-<source branch>` branch if it exists on `origin`, otherwise from `HEAD`. This means the no-change check compares against what the PR already contains.
   - If nothing changed, writes "No changes" to the step summary and exits.
   - Otherwise commits `chore: regenerate NSwag models`, pushes the branch, creates the PR (or updates its body if it already exists), and posts the change summary as a PR comment. The summary lists added and removed declarations and the number of `JsonNumberHandling` attributes added.

## Failure pathways

### 1. Cattle build succeeds

`Build solution` passes, `Stage OpenAPI document` copies `Api.json`, the fallback is skipped, and the upload and regeneration run normally.

### 2. Cattle build fails (or produces no `Api.json`)

`Build solution` fails, but `continue-on-error` keeps the job running. Stage is skipped and **Build most recent passing cattle commit** runs:

- Emits a warning that the build failed.
- Walks back through the 10 most recent commits on `lis-api-cattle` `main` (`git rev-list --max-count=10 HEAD`), checking each out and running `dotnet build Cattle.slnx`.
- For the first commit that builds and has `src/Api/obj/Api.json`, copies that file to `spec-out/Api.json` and logs `Using Api.json built from <sha>`.
- If no commit in the window builds, it emits `::error::No passing cattle build in the last 10 commits, models have not been updated` and exits 1. The upload and regenerate steps don't run.

The result is that a broken cattle HEAD does not stop model generation, as long as a recent commit still builds. The `Build solution` step still shows as failed in the run, so the failure is visible.

Limitations:
- "Passing" means the commit builds locally. It does not check the commit's CI status.
- Older commits use the SDK pinned in their own `global.json`, which `setup-dotnet` may not have installed. An old commit can fail for that reason even if its code is fine.
- A fallback run still regenerates models from an older spec. If the models match what the PR already has, the no-change check exits without a PR.

### 3. Fallback also fails

`build-spec` fails. The upload does not run, so the `cattle-openapi` artifact is not updated, and `regenerate-models` is skipped. No PR is created or updated. The scheduled workflow's `check-retry` does not count this run as a success, so the next scheduled day retries.

### 4. Regeneration fails

- **Artifact missing:** `download-artifact` fails and the job stops.
- **NSwag fails on the spec:** the generate step fails. The temporary `Api.json` is still removed by the `always()` step.
- **Patch script fails:** the `| tee` step relies on GitHub's default `bash -eo pipefail`, so a script failure stops the job before the PR step.

In all of these cases the PR step is skipped, so no PR changes.

### 5. Scheduled retries

- A pass on Sunday means Monday to Wednesday are skipped.
- A failure every day means the sync runs on Sunday, Monday, Tuesday and Wednesday, each time using the fallback.
- A pass on any retry day means the remaining days are skipped.

## Troubleshooting

| Symptom | Where to look |
| --- | --- |
| Models not updated after a scheduled run | `check-retry` log (did it skip because of an earlier pass?) and the `Build solution` step in the sync run |
| Fallback picked an old commit | `Build most recent passing cattle commit` log, `Using Api.json built from <sha>` line |
| `::error::No passing cattle build` | Recent `lis-api-cattle` `main` commits all fail to build; check that repo's CI |
| Regenerate skipped | `build-spec` failed; see the error in the build job |
| `LookupError` in the patch step | The generator named a class or property differently from the spec; fix the mapping in the script |
| PR not created | Regenerate step logs "No changes to Models.g.cs" |
