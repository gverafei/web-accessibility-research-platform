# Evaluation reports

Open a completed evaluation from **Evaluations**, which lists the evaluations of the current project.

Next to the list filter, choose **Table** or **Cards**. The display preference
is shared with **Remediation runs** and remembered in this browser. Both views
use the same records and filters. Use **View report** to open a record.

The list filter searches by ID, evaluation or URL. It uses stored records and
does not acquire or evaluate pages again.

## URL measurement matrix

### Result counts and unique URLs

The **Stored page results** total in Evaluations includes failed attempts and
reused, imported or combined copies. It does not count distinct URLs or new
acquisition calls.
**Manage URLs** groups completed results by normalized URL and shows the latest
one per URL. Its **unique URLs** total can therefore be smaller. Filtering that
catalogue shows the number of matching unique URLs. No stored results are removed
by this grouping.

### Inspecting individual observations

The matrix supports filtering, sorting and pagination. Each row ties a page's URL and thumbnail to its measurements and provenance. Use the thumbnail preview to inspect captured content; use the URL link to open the current website, remembering that it may no longer match the stored page.

The matrix includes each page's category, also for imported or combined evaluations. The same category
appears in URL-level evidence; **Unclassified** means no category has been assigned.
Assign or correct categories in [Manage URLs](manage-urls.md), then reload the
report to see the saved values. Tranco rank and stratum appear only for Tranco
studies. The matrix also includes Axe issue and severity counts, Lighthouse score, IBM
Equal Access results, evaluation date and provenance information.
A dash denotes missing information, not a zero.

## Measurements

- **Axe issues:** affected-node instances summed across the selected WCAG-tagged rules, excluding Best Practices. A DOM node can occur in more than one rule.
- **Critical/serious/moderate/minor:** the reported impact classification, not a separate manual user assessment.
- **IBM Equal Access:** violations of the same WCAG version and level, items needing review, recommendations and a status percentage.
- **Lighthouse:** the accessibility score on its native 0–100 scale.
- **Page features and runtime:** structural characteristics and recorded processing time, when available.

Each URL panel also shows the saved capture, the visual verification verdict, the findings and the acquisition method.

Use the raw artifacts to interpret unexpected numbers. A zero from a real evaluated page and missing evidence from a failed acquisition are different cases.

## Available analyses

Reports summarize the collection, popularity strata where present, issue distributions, tool relationships, page complexity/runtime relationships and within-study cross-tool ranking. Read [Statistics and visualizations](statistics.md) before treating those summaries as population estimates.

Graphs use the same underlying stored observations as the matrix, but an individual graph can require a smaller complete-case subset. Its pair count matters. Outliers are data, not an automatic reason to remove a page.

## Downloads

The evaluation actions offer a CSV table and a portable `.warp` export. The CSV
holds, per page: ID, URL, status, Axe WCAG violations, Lighthouse score,
processing seconds and evaluation date. The **URL-level evidence** panel offers
raw Axe, Lighthouse and IBM JSON and, when stored, two HTML downloads:
**Response HTML** is the initial page response before browser rendering;
**Rendered HTML** is the frozen rendered DOM used for evaluation. They can differ.
A Tranco evaluation also provides its sampling manifest.

CSV is convenient for analysis but is not an artifact-complete backup. Use `.warp` for evaluation exchange and a full storage backup for the whole installation.

## Review before analysis

Deleting an evaluation also deletes the remediation runs built on its pages,
with their candidates and captures. The confirmation lists them. Deletion is
blocked while the evaluation or one of those runs is queued or running.

Verify that the intended source cohort is present, evidence files exist, duplicates and provenance are understood and all exclusions follow the declared protocol. When a page is technically invalid, diagnose and recover it; when it is valid but performs poorly, retain it.

The report is designed for expert inspection, not to replace review of the website's functions or a study's inferential design.
