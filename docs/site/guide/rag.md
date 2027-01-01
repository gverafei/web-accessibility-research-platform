# Adaptive RAG-ACT retrieval

ACT stands for **Accessibility Conformance Testing**. W3C ACT Rules describe accessibility checks and their test cases. RAG means **retrieval-augmented generation**: adding retrieved examples to a model's context. **RAG-ACT** is the platform's name for retrieval using ACT Rules; it is not a separate W3C standard.

See the [W3C ACT Rules catalogue](https://www.w3.org/WAI/standards-guidelines/act/rules/),
the [WCAG 2.2 standard](https://www.w3.org/TR/WCAG22/) and
[Understanding WCAG 2.2](https://www.w3.org/WAI/WCAG22/Understanding/).
ACT Rules are informative testing guidance, not extra conformance requirements.

## What the switch means

**Use RAG-ACT** is on by default in **New remediation** and in the extension. On means retrieval is available, not that examples were used in every iteration. It applies from the first iteration whenever the audits report failures. Zero-shot (P0) does not use it. With the switch off, the run retrieves nothing.

The trace records the examples retrieved and supplied. Compare actual use, not only the switch, when studying retrieval.

## Corpus and provenance

Synchronization downloads the upstream W3C ACT repository and loads approved `passed` and `failed` test cases. Unapproved and `inapplicable` cases are not indexed. Rule and test case identifiers, source URLs, snapshot digest, retrieval time and license are kept. A separate supplement holds platform-authored pairs; they are **not official ACT test cases**.

## Browse saved examples

Open **RAG-ACT** under **Knowledge** in the sidebar. Search by rule name, example title, rule or test case ID, or WCAG requirement. Filter by source (official or platform-authored) and outcome, and choose 5–500 rows per page. **View example** shows the stored HTML as text with its provenance; scripts and external resources are not run or loaded. **Corpus provenance** is below the table. If the collection changes while you browse, reload the page.

The counts describe the local snapshot, not the whole upstream catalogue. Each prompt receives a bounded subset, not the whole corpus.

## Retrieval implementation

`embed()` in `web/app/remediation_rag.py` turns each example into a 384-dimensional vector by local feature hashing. It is not a learned embedding model and makes no API call. Qdrant stores the vectors and performs cosine search.

During a run, `web/app/harness/retrieval.py` maps the measured Axe, Lighthouse and IBM failures to ACT concepts. It returns only complete passed/failed pairs and leaves out examples over 5,000 characters. If nothing is relevant, the trace records an empty retrieval.

## Initialize or update the corpus

The **RAG-ACT** page shows the corpus status, the counts of official and platform-authored examples and the last synchronization. Select **Initialize knowledge** for an empty corpus or **Update knowledge** for a new snapshot. Updates ask for confirmation and are blocked while remediations are queued or running.

The worker downloads and indexes in the background and shows progress and errors. A failure keeps the previous corpus. An interrupted update must be started again. Opening the page does not start a synchronization, and neither step calls a language model.

A synchronized corpus is frozen as a snapshot and offered as **ACT corpus** in **New remediation**. Update between cohorts to keep one snapshot within a study. Include the `/data/act-rag` data and Qdrant storage in backups.

## If retrieval is unavailable

Check the vector service and the corpus status. A run can still retain an evaluated candidate when retrieval returns nothing.

See [Agent runtime](../technical/agent-runtime.md) and the [source reference](../reference/source-map.md).
