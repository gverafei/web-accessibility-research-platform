# Concepts and terminology

A11yResearch separates acquiring a page, measuring it and generating a repaired candidate. These are related records, not interchangeable names for the same operation.

| Term | Meaning |
| --- | --- |
| Project | A separate space for the evaluations, remediation runs and comparisons of one study |
| Acquisition | A controlled browser visit with retained evidence |
| Evaluation / experiment | A collection of requested observations and their measurements |
| Result | One stored page-level observation within an evaluation |
| Frozen copy | The retained page and resources, replayed as the immutable starting point for remediation |
| Visual verification | An optional model check that a frozen copy or a candidate looks right |
| Repair policy | P0–P5: the type of modification a run may make |
| Remediation run | An explicit model/policy configuration applied to one source result |
| Candidate | Generated or patched HTML that is independently measured |
| Iteration | A recorded generation/refinement and its associated measurements and decision |
| Retained candidate | The candidate selected by the deterministic ranking/rollback policy |
| Comparison study | Labeled groups of evaluation results or remediation candidates, including paired originals |
| Composition | A new evaluation assembled from stored results without reevaluating them |
| Provenance | Original record links, evaluation dates and indicators of fresh, cached, imported or composed evidence |

## Three independent research choices

The **repair model** sets the model and, where configured, its reasoning effort. The **remediation policy** (P0–P5) sets the permitted type of modification. **Targets** and execution limits (budget, time and candidates per URL) bound the run. Changing one does not change the others.

The ordering of the model catalogue is researcher-managed. It is not a benchmark establishing that every position is more capable or more expensive than the preceding one.

## Acquisition is not authenticated tab capture

Live URL acquisition starts a controlled browser visit. The browser extension submits a URL to that workflow; it does not transfer your cookies, session or exact current DOM. A captured source reflects what that visit could load under its bounded acquisition policy.

## Scores, counts and evidence

The primary Axe issue count sums affected-node instances across the selected
WCAG-tagged rules, excluding Best Practices; one node can fail multiple rules.
Best Practices and the combined count remain separate in the raw evidence.
IBM Equal Access reports violations of the same WCAG version and level, plus a
status percentage. Lighthouse is a 0–100 tool score. These tools need not visit
exactly the same dynamic state.

Raw reports explain what the summary means. An automated target-reaching candidate is useful experimental evidence, but not proof that all interactions work for every user. Preserve missing values, warnings and pair counts when analyzing results.

## Persistent work

A breadcrumb trail above each screen shows its position in the workflow. The
house icon returns to the Dashboard. **RAG-ACT** has its own sidebar entry for
corpus maintenance and browsing, separate from **Configuration**.

Jobs and progress are stored on the server, not in a browser page, and the worker service executes them. Closing a report does not cancel the underlying work. Pausing an evaluation requests a safe scheduling boundary; an already-running evaluator call can still finish. URL categorization has its own persisted job and stop control.

These distinctions are used throughout the [researcher guides](../guide/acquisition.md) and [technical documentation](../technical/architecture.md). Software citation and attribution are under [License and citation](../reference/citation.md).
