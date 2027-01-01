# Database, artifacts and backups

A11yResearch keeps structured research records in MySQL and large evidence files in mounted directories. The schema initialization/migration helpers are in `web/app/database.py`.

## Core entities

| Table | Purpose / key relation |
| --- | --- |
| `projects` | Folders for studies; `experiments` and `comparison_studies` carry `project_id` |
| `app_settings` | Persisted general settings and model catalogues |
| `experiments` | Requested URLs, evaluation controls, status and provenance context |
| `experiment_results` | Page measurements, artifact paths, source links and categories |
| `experiment_environment` | Environment and tool versions of evaluations |
| `tranco_samples`, `tranco_attempts` | Pinned frame and reserves; acquisition attempts |
| `remediation_runs` | Source link, frozen model, limits and outcome; import provenance |
| `remediation_iterations` | Generated candidates, measurements, usage and decisions |
| `remediation_events` | Activity log |
| `browser_remediation_requests` | Extension request and linked progress |
| `comparison_studies`, `comparison_members` | Grouped source/candidate studies |
| `url_category_jobs` | Persistent categorization job and usage |

A remediation run belongs to the project of the evaluation that holds its original page. The remediation engine also keeps its own SQLite catalogue, `/data/harness/catalogue.sqlite3`, with immutable records, checkpoints, provider calls and content-addressed files in `/data/harness/blobs/`.

Schema compatibility fields and historical tables may remain for reading existing records. Their presence is not a declaration that an old workflow is a current researcher-facing feature. Use the current route/UI contract.

## Artifact locations

```text
/results/raw/
├── experiment_<id>/     (Axe, Lighthouse and IBM reports, HTML, screenshots)
└── harness_*/, origin_*/ (captures and frozen-replay measurements)

/datasets/
├── remediations/<run id>/ (generated candidates, separate from sources)
└── harness/               (replay files)

/data/
├── harness/             (catalogue.sqlite3 and blobs)
└── act-rag/             (RAG-ACT maintenance state)
```

Use the database artifact columns as authoritative rather than guessing a filename from a URL. Version-4 `.warp` exports store supported evidence files as binary ZIP members with size and hash references.

The active RAG-ACT snapshot pointer lives in `/data/act-rag`; the indexed examples and vectors live in `qdrant_data`. Preserve both to restore the exact retrieval snapshot.

## Immutability and identity

Remediation reads a stored source and writes candidates separately. Source and result IDs and content digests identify the evidence used. Imported records receive local IDs and keep source provenance.

`normalize_url()` in `web/app/result_portability.py` lowercases scheme and host, drops default ports, keeps the query and removes fragments and trailing slashes. It supports catalogue matching and reuse; content digests identify captured evidence.

## Backup procedure

1. Pause evaluations and stop worker activity at a safe boundary.
2. Take a MySQL backup with your approved database tooling.
3. Preserve `results/`, `data/` and `datasets/` from the same coherent state.
4. Snapshot `qdrant_data` if the exact retrieval corpus must be preserved.
5. Back up `.env`/configuration secrets separately in a private secret store.
6. Record the source revision, image versions and checksums.
7. Test restoration into an isolated installation before relying on the backup.

A consistent MySQL backup and matched artifact directories support installation recovery. Infrastructure-specific database tools or coordinated volume snapshots provide that consistency. Evaluation and terminal-remediation `.warp` exports complement a backup with portable research records. Imported runs keep historical costs; their nullable `import_provenance_json` distinguishes these from charges incurred locally. Original and retained-iteration links point to new destination records, not source-installation IDs.

## Cleanup

Deleting an evaluation through the UI first deletes the remediation runs built on its pages, with their files. It can affect derived comparisons. Deleting a project deletes everything it holds. Export selected evaluations before cleanup. `docker compose down -v` also removes named persistent volumes, including the database.

Attempt records support recovery and explain acquisition outcomes. The completed-observation cohort and its available artifacts can be selected separately for a dataset release.
