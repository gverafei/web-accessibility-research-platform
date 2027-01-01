# Import, export and composition

Collaborators can share stored evidence and combine observations without repeating browser acquisition and evaluation.

## Export an evaluation

Use **Export data** on an evaluation to obtain a `.warp` file, a ZIP archive with package identifier `warp-experiment`, version `4`. The `experiment.json` manifest holds metadata, environment, page results and file references with size and SHA-256. Evidence files are stored under `artifacts/`. Tranco sampling data is included when present.

```bash
# Read-only; replace 42 with an existing evaluation ID.
curl --fail --output experiment-42.warp \
  http://localhost/experiments/42/warp
```

The export holds the files present in the installation at export time.

## Inspect offline

```python
import json
import zipfile

with zipfile.ZipFile("experiment-42.warp") as package:
    payload = json.loads(package.read("experiment.json"))
assert payload["format"] == "warp-experiment"
assert payload["version"] == 4
print(len(payload["results"]))
for entry in payload["results"]:
    row = entry["data"]
    print(row["url"], row.get("axe_wcag_violations"), row.get("lighthouse_score"))
```

This reads the package without importing it or running its HTML. Keep the file private if the captured content has redistribution or privacy restrictions.

## Import

Open **Import**, choose a `.warp` package and submit it. The records go into the current project. The importer validates metadata, URLs, duplicates and file hashes, and records import provenance. Local IDs can differ from the source installation. Nothing is executed. Packages of local HTML datasets are rejected: the platform works with live URLs and Tranco samples.

The default upload limit is 3 GiB (`HARNESS_MAX_REQUEST_BYTES`). The manifest is limited to 64 MiB, members to 100,001 and referenced evidence to 32 GiB uncompressed.

## Export and import remediations

Open a finished run's report and choose **Export data** from the **Export** menu, or use the row action in **Remediation runs**. For several runs, select them and export from the selection menu. Queued and running runs cannot be exported. One run downloads as `remediation-<ID>.warp`; several as `remediations-<date>-<time>.warp`. A package holds 1–1,000 runs.

These packages use `warp-remediations`, version `1`, with `remediation.json`. They contain the source observations and their environments, run configuration, iterations, events, candidate HTML and the available screenshots and evaluator files, with size and SHA-256 references. Missing optional files are listed, not rebuilt.

Use the same **Import** page for either type. A remediation import creates new evaluations and runs in the current project, keeping status, measurements, decisions and historical costs. It does not queue a job or call a model or evaluator. The restored evaluations hold only the pages linked to the selected runs, so they are not a new representative sample. Historical imported costs are left out of local cost totals. Importing twice creates two copies.

Validation checks references, run states, paths, symlinks, sizes and hashes before creating records. The same manifest, member and evidence limits apply.

```bash
# Export recorded evidence; nothing is submitted.
curl --fail --output remediation-21.warp http://localhost/remediation/21/export
# Export several finished runs.
curl --fail --output remediations.warp \
  --data 'run_ids=21&run_ids=22' http://localhost/remediation/export
```

Inspect `remediation.json` before sharing. Prompts and captured pages can contain sensitive material. Provider credentials are not exported.

## Compose a collection

Open **Combine evaluations**, choose a new or existing destination and select source results from the current project. A11yResearch copies stored results and their files, with provenance. It does not visit pages again.

Pages already in the destination are marked **Already present**. Each normalized URL appears only once. To use another observation of a URL, remove it from the destination first. Removal deletes the destination's copy, not the source record. It is blocked when remediation runs use that page.

| Step | Input | Result |
| --- | --- | --- |
| Export and import A | A set of stored pages | Restored observations and files |
| Export and import B | A different set | A second evaluation |
| Combine A and B | Both imports | One collection with measurements and provenance |

## What this does not export

Neither package type is a complete database backup. Comparisons, extension sessions, configuration secrets and the Qdrant corpus are not transferred. Remediation packages restore finished runs, not resumable jobs. Back up the installation to migrate all state.

Sharing does not grant rights to redistribute third-party HTML or images. Share only evidence you are authorized to distribute. See [security](../technical/security.md) and [storage](../technical/storage.md).
