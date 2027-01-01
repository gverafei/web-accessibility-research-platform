# Remediation

A remediation run acquires a live page, checks that its frozen capture is usable, and repairs it. A11yResearch preserves the source, creates separate candidates and measures them again. It does not edit the remote website.

Candidates are evaluated on a local replay of the capture.

## Submit a run

1. Open **New remediation** and enter public HTTP(S) addresses, one per line (up to 200).
2. Choose a repair model and a **Remediation policy** (P0–P5, default P2).
3. Optionally name the evaluation, and set the **Budget per URL** and the number of **Candidates**.
4. Review **Targets and execution controls**.
5. Select **Start remediation**.

The platform acquires each page, or reuses an existing acquisition, and then creates one run per completed page. Starting requires an ACT corpus and a capture verification model. Cloud calls can incur charges. Test one representative page before a large set.

## Policies

| Policy | Name | Allowed intervention |
| --- | --- | --- |
| P0 | Zero-shot | One call with the full HTML, without audits or refinement; retention is measured afterwards |
| P1 | Minimal patches | Up to 40 operations on attributes, labels and bounded contrast and focus CSS |
| P2 | Coordinated repair | Up to 60 coordinated operations, including equivalent subtrees and keyboard and focus repairs |
| P3 | HTML regeneration | A complete page from the HTML, purpose, category, resources and capture; every source link, control and content item is kept |
| P4 | Markdown regeneration | The same keep rule, starting from verified Markdown and the P3 context |
| P5 | Adaptive selection | A decision model chooses an admissible P1–P4 policy and its repair model |

Generated operations are validated against the policy before they are applied. After a P3 or P4 regeneration, later candidates refine the page with localized patches. No page template is imposed.

Under P5, only the reasoning effort of the selected model may be raised unless **P5 may switch models** is on.

## Shared targets and resource limits

**Use targets** is off by default. The run then keeps improving within its limits. It stops after repeated candidates without gain, or when the automated audits have nothing left to report. With targets on, set the maximum Axe issues, the minimum IBM status and the minimum Lighthouse score. The initial values are 5 issues, 85% and 90.

| Limit | Default | Range |
| --- | ---: | --- |
| Budget per URL (USD) | 2 | 0.001–5 |
| Candidates | 10 | 1–10 |
| Time per URL (seconds) | 900 | 30–7,200 |
| Attempts per candidate | 20 | 1–1,000 |

These limits apply to each page, not to a whole set. Cost checks happen after calls, so the final charge can exceed the budget by the cost of a call in progress.

## Other controls

- Accessibility standard (WCAG 2.2 AA by default) and screen size (1920×1080 by default).
- Capture verification model, decision model and ACT corpus.
- **Use RAG-ACT**, **Reuse an existing acquisition** and **Use verified remediation cache** are on by default.
- **Only record the verdict on the original**, **Skip the accessibility review by categories** (not with P5), **Skip the visual verification of the interface** and **Use the captured size of a picture** are off by default.

The verified cache returns an accepted result for the same source document and settings, within the same project, without calling a model. Turn it off when runs must be independent.

## Visual verification

A vision model compares the views of a candidate with the original capture. It judges content, presentation and controls. It can reject a candidate even when its scores improve. The same kind of check rejects acquisitions that are blank, blocked or unstyled. It is not an interaction test.

## Outcomes and warnings

**Remediation runs** offers **Table** or **Cards**, filters by status, strategy and RAG, and a search box. Each record has **View report**, **Export data** and **Delete**. Deletion asks for confirmation and is disabled while a run is queued or running. A running run can be stopped; recorded results are kept.

The report distinguishes accepted runs, runs completed with warnings, stopped runs and failed runs. A candidate is delivered only if it shows a measured improvement and no regression in Axe, IBM violations or Lighthouse. Otherwise the original is retained. Newest is not necessarily best. See [runtime](../technical/agent-runtime.md) and [preservation measurements](../technical/preservation.md).

The report compares the original with the retained result: Axe and IBM violation reduction, Lighthouse gap recovered, content retention, cost and run time. Its sections show the configuration, the iteration trace, RAG-ACT coverage and DOM corrections. **Content retention** averages the available word, link and image percentages; banners and media are listed separately. None of these measures certifies equivalent behavior.

The **Export** menu offers **Download CSV**, **Export data** and **Download technical JSON**. The CSV has one row for the original and one per iteration, with measurements, targets, models, decisions, retention, tokens, cost and time. Run totals repeat on each row; do not sum them. To move runs between installations, see [portable remediation exchange](exchange.md#export-and-import-remediations).

## A controlled experiment

A study can hold the pages and targets fixed while varying the model, reasoning, policy or retrieval setting. Turn off the verified cache, and record the settings and warnings of each run.
