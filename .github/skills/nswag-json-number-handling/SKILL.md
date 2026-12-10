---
name: nswag-json-number-handling
description: Run after the Regenerate NSwag Models workflow (regenerate-models.yml) or any regeneration of DevHubLivestockRegService/DevHub/Models/Generated/Models.g.cs. Finds spec fields typed as both a number (integer/number) and a string in Api.json and adds [JsonNumberHandling(AllowReadingFromString)] to the matching generated properties.
---

# NSwag number/string JSON handling

## When to use

Run this skill every time `Models.g.cs` is regenerated from the cattle OpenAPI spec. NSwag
overwrites `Models.g.cs` on every run, so the attributes must be re-applied each time.

- In CI, the `Regenerate NSwag Models` workflow (`.github/workflows/regenerate-models.yml`)
  runs it automatically in the step "Add JsonNumberHandling to number/string fields". No manual
  action is needed for CI runs.
- Locally, run it after `dotnet tool run nswag run` (see Steps).

## What it changes

For every `components.schemas.<Schema>.properties.<name>` in the spec whose `type` array contains
`"string"` and either `"integer"` or `"number"`, the generated property
`<Schema>.<PascalName>` gets this attribute directly above its declaration:

```csharp
[System.Text.Json.Serialization.JsonNumberHandling(System.Text.Json.Serialization.JsonNumberHandling.AllowReadingFromString)]
```

The script is idempotent: properties that already have the attribute are left unchanged.

Query and path parameters (for example `Page` on `/v1/holdings`) are not generated as models
because client generation is disabled in `nswag.json`, so they are not patched.

## Steps

### CI (regenerate-models.yml)

1. `Generate models` copies the `cattle-openapi` artifact's `Api.json` into
   `DevHubLivestockRegService/DevHub/Models/` and runs NSwag, which writes
   `Generated/Models.g.cs`.
2. `Add JsonNumberHandling to number/string fields` runs this script with
   `--spec "$MODELS_DIR/Api.json"`, the copy made in step 1. It writes the job log and step
   summary, and lists the modified model file with `git status --porcelain`.
3. `Remove temporary API spec` deletes the copy in the Models folder. It runs after the
   script, even if an earlier step failed.
4. `Create pull request if models changed` stages `Models.g.cs`, so the patched file is
   included in the PR. It pushes to `chore/regenerate-nswag-models-<branch>` and opens a PR
   whose base is the branch the run was on. The change summary is posted as a PR comment.

To check the result in CI, open the run's step summary, or look at the "Add JsonNumberHandling"
step log. Expect one `attribute added` line per targeted property, and an `Updated ...` line
with the model file path. If the step fails with a `LookupError`, the generator named a
class or property differently from the spec; fix the mapping in the script.

### Local

1. Copy the spec into the Models folder and generate:
   ```bash
   cp <path-to-Api.json> DevHubLivestockRegService/DevHub/Models/Api.json
   mkdir -p DevHubLivestockRegService/DevHub/Models/Generated
   dotnet tool run nswag run DevHubLivestockRegService/DevHub/Models/nswag.json
   ```
2. Run the script with the spec you copied:
   ```bash
   python3 .github/skills/nswag-json-number-handling/scripts/add_json_number_handling.py \
     --spec <path-to-Api.json> \
     --models DevHubLivestockRegService/DevHub/Models/Generated/Models.g.cs
   ```
   Output reports each targeted property as `attribute added` or `attribute already present`.
3. Delete the temporary copy: `rm -f DevHubLivestockRegService/DevHub/Models/Api.json`.
4. Confirm the project builds:
   ```bash
   dotnet build DevHubLivestockRegService/DevHubLivestockRegService.csproj
   ```
   Note: an untracked `DevHubLivestockRegService/DevHub/Models/Models.g.cs` duplicates the
   generated types and breaks this build with CS0102/CS0579 errors. It is not part of the
   generation output, so delete it locally to build against `Generated/Models.g.cs`.

## Notes

- The script only edits `Models.g.cs`. Do not edit `Models.g.cs` by hand otherwise, unless there is an error that needs fixed, because the next regeneration overwrites those edits. 
  If there is a consistent issue that appears, such as a model property not being patched correctly, it would be best to update the script to handle it.
- CI runs the script before the deletion step, so the default `--spec` path
  (`Models/Api.json`) is also valid there. CI still passes `--spec` explicitly for clarity.
