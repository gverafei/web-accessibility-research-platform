# URL acquisition and evaluation

The URL workflow visits HTTP(S) pages, captures evidence, measures accessibility with Axe, IBM Equal Access and Lighthouse, and keeps a frozen copy of each page.

## Create an evaluation

1. Open **New acquisition** and keep **Web URLs**.
2. Enter one address per line, up to 200 per acquisition. Duplicates are removed and addresses with credentials are refused.
3. Optionally name it (up to 160 characters); otherwise the date and time are used.
4. Choose the **Accessibility standard** (WCAG 2.0, 2.1 or 2.2, level A or AA; WCAG 2.2 AA by default) and the **Screen size** (1920 × 1080 by default).
5. Set the options below, then submit and follow the job in **Evaluations**.

| Option | Default | Effect |
| --- | --- | --- |
| Verify each acquisition | On | A vision model compares the frozen copy with the live page. Rejected pages are marked as failed. This is a paid cloud call |
| Keep the capture of blocked pages | Off | Keeps screenshot and HTML of blocked, error or empty pages. They still count as failed |
| Reuse an existing acquisition | On | Copies a compatible stored result instead of visiting again |
| Remediate automatically after the acquisition | Off | Creates one remediation run per acquired page. Needs an ACT corpus and a capture verification model |

For a ranking-based sample, use the [Tranco workflow](tranco.md).

## Collection size and resource planning

The URL box accepts up to 200 addresses. Tranco samples have no fixed cap; each group target is limited only by the domains available in it. Plan for browser time, memory, evidence storage and, if verification is on, model charges. Run a pilot before committing a large collection.

The HTTP request size is limited by `HARNESS_MAX_REQUEST_BYTES` (default 3,221,225,472 bytes, or 3 GiB). Proxy limits and deployment timeouts can also apply.

Large collections run as background jobs that persist independently of the browser. **Configuration** sets how many acquisitions run at the same time (1 by default, up to 5). See [scheduling](../technical/jobs.md#scheduling-order).

## Fresh versus reused observations

With reuse on, A11yResearch looks in the current project for a completed record with the same URL, standard, screen size and capture timing whose files still exist. Reused records retain source identifiers and their original evaluation date; the copy does not represent a fresh visit.

Disable reuse when your research question requires a current measurement. Check provenance in the report before treating any collection as a single-time snapshot of the web.

## Progress and pause

The worker processes requested URLs and commits evidence as it progresses. You can leave the list or report and return later. A failed page in a URL acquisition is tried once more. **Pause** stops scheduling additional observations at a safe boundary; it does not necessarily abort a page being acquired. **Resume** continues the remaining work.

Recorded processing seconds are not the elapsed wall-clock duration.

## What is retained

Successful results can include rendered HTML, response HTML when available, a screenshot, raw Axe, IBM and Lighthouse reports, page features, acquisition metadata and the verification verdict. Confirm the artifacts rather than assuming a completed counter guarantees every file is present.

Acquisition failures and rejected pages appear with their status and reason. See [Evaluation pipeline](../technical/evaluation.md) and [Jobs and recovery](../technical/jobs.md).

## Practical pilot

Before launching hundreds of pages, evaluate a small set covering the page types you expect. Inspect lazy-loaded content, screenshot completeness, evidence files and per-page duration. Adjust the acquisition settings if warranted, record the changes, and then keep them fixed for the main cohort.
