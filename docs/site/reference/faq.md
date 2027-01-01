# Frequently asked questions

## Does evaluation use an LLM?

Axe, IBM Equal Access and Lighthouse measurements do not. Remediation, optional URL categorization and optional visual verification of acquired pages use the selected local, cloud or decision model.

## What are projects?

Folders that keep the evaluations, remediations, comparisons and analytics of each study apart. The project is part of the address (`/p/<id>/`). A remediation run belongs to the project of its original page.

## Will another model be selected if mine fails?

Policies P1–P4 use the model you choose. Provider fallbacks are disabled. Under P5, a decision model picks the intervention policy; the repair model stays the selected one, possibly with a higher reasoning effort.

## Do the policies change the score targets?

No. P0–P5 change how the page may be repaired. Score targets are optional and off by default, and each run stores the ones it was given.

## Are the limits per study or per page?

Per page. **New remediation** proposes US$2, 10 candidates and 900 seconds per URL. A call already in progress can finish beyond a threshold. See [settings](../technical/settings.md#targets-and-limits).

## Does RAG-ACT contain only 125 examples?

No. Synchronization indexes approved W3C ACT cases with `passed` or `failed` outcomes, excluding `inapplicable` and unapproved cases. See the current counts, provenance and stored HTML on **RAG-ACT** in the sidebar. Only a few relevant examples are sent with a request.

## Can I close a report or extension panel while it runs?

Yes. The worker stores progress and runs independently. Use **Stop** on the run page to stop a remediation after the current candidate. Avoid submitting a duplicate request.

## Can the extension capture my logged-in page exactly?

No. It submits the URL; A11yResearch performs its own visit without the tab's cookies, session or live DOM. Authenticated or interactive states may differ.

## Can I upload local HTML files?

No. This version acquires live URLs and Tranco samples only.

## Are processing seconds the time on my clock?

Recorded durations measure processing time. Elapsed wall time also includes queue delays, overlapping work and waiting for the evaluator.

## Can `.warp` migrate the whole installation?

No. It exchanges evaluations and finished remediation runs. It is not a backup of the database, configuration or vector store. See [storage](../technical/storage.md).

## Does a sample represent the whole ranking?

That depends on the sampling frame, design, eligibility, nonresponse and estimand. Report means describe the observed cohort. Population estimates need appropriate weights and uncertainty.

## Does GitHub Pages run A11yResearch?

No. It hosts this static documentation. Run the Docker application separately.

## Where do I ask for help?

The repository's issue tracker accepts reproducible software issues. Give the source revision, affected workflow, sanitized error and tool versions, without credentials or private captures.
