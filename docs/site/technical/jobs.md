# Jobs, scheduling and recovery

The web handlers enqueue persistent records. `run_worker()` in `web/app/jobs.py`, started by `web/app/worker.py`, polls MySQL and processes them. Stored progress remains available after leaving or reloading a page.

## Scheduling order

The single worker starts queued RAG-ACT maintenance only when no remediation or
acquisition is active. Otherwise it dispatches remediation runs and evaluations in
separate slots, so both can proceed at once. Each limit is set in
[Configuration](../guide/configuration.md) (1–5; defaults 2 and 1), oldest records
first. When neither has work, it processes the URL categorization job and then
pending submissions, such as creating runs after an acquisition completes.

The supplied deployment uses one worker instance. Several workers sharing a queue
can process overlapping requests. [Troubleshooting](../reference/troubleshooting.md#evaluation-remains-queued) covers queued jobs.

## Evaluation states

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  queued --> paused: user pause
  running --> paused: user pause
  paused --> queued: resume
  running --> queued: recoverable evaluator interruption
  running --> completed: requested work finalized
  running --> failed: unrecoverable processing error
  failed --> queued: resume
```

Resuming keeps stored results and processes only the remaining URLs.

In `web/app/jobs.py`, `pending_evaluation_urls()` identifies remaining work from the requested URL list and existing results. `store_result()` stores measurements for successful items and error details for failures. Tranco attempt and recovery metadata support retry and reserve decisions.

## Service interruption versus candidate failure

`request_evaluation()` in `web/app/jobs.py` distinguishes evaluator request failures from page-level responses. A recoverable evaluator interruption records the attempt as interrupted and can return the evaluation to queued without consuming a candidate's website retry.

Page-level failures keep their error context. Outside Tranco studies, a failed
page is acquired once more before it is reported. When acquisition verification is
on, a rejected page counts as failed, and a page whose verification was cut by a
restart is acquired again. For a Tranco study, retry and replacement use stored candidate roles/reserves in the same stratum. Technical failure classification is not an accessibility-score filter.

`advance_tranco_recovery()` in `web/app/jobs.py` schedules one controlled retry per failed candidate, then deterministic same-stratum replacements. It can extend an initial reserve while unseen domains remain in the pinned interval. Once that pool is exhausted, it returns without scheduling another recovery cycle. The worker continues other work and finalizes the evaluation, retaining failed rows and an incomplete-dataset warning. The report distinguishes the processing status (`completed`) from achieved and target counts. A full-stratum request has no reserve to cover unrecoverable domains. See the [full-stratum example](../guide/tranco.md#when-a-stratum-cannot-reach-its-target).

Interrupted attempts include measured timing when available. Their duration records are separate from completed-page processing totals.

## Remediation restart

Remediation evidence and events are committed during processing. A run left
queued or running is picked up again after a restart, and the time it had already
used still counts. A previously evaluated candidate can be retained after a later
provider interruption. The run status, iterations and event log show the last
persisted progress. A new submission is a new run with its own charges.

## Categorization

The single persisted `url_category_jobs` record stores classifier, scope, totals, progress and usage. The UI polls this record. Stop changes the status to `stopping`; the worker finishes the current safe batch and retains saved assignments.

## Operational diagnostics

```bash
docker compose ps
docker compose logs --tail=100 worker evaluator
```

Then inspect the active evaluation/run in the application. A running container alone does not establish that its current job is progressing; verify a meaningful change in committed observations or progress evidence.
