# Agentic remediation runtime

A11yResearch coordinates model-assisted diagnosis and generation with typed tools and deterministic controls. Remediation procedures are versioned skill manifests in `web/app/agent_skills/`. The current policies load `manifest-four-fixed-v3.json`.

## State machine

```mermaid
flowchart LR
  I[init] --> A[acquire]
  A --> T[transform]
  T --> P[prompt]
  T --> C[complete]
  P --> G[generate]
  G --> E[evaluate]
  G --> D
  E --> D[decide]
  D -->|bounded refinement| P
  D --> C
  P --> C
  G --> C
  E --> C
```

`AgentRuntime.move()` in `web/app/remediation_agent_runtime.py` validates each transition and records the states, iteration, reason and time. The complete state has no outgoing transition.

## Versioned skills

| Skill ID | Role |
| --- | --- |
| `grounded-accessibility-diagnosis` | Interpret DOM and audit evidence |
| `minimal-preservation-repair` | Narrowly constrained changes |
| `coordinated-component-repair` | Component planning and coordinated repair |
| `html-born-accessible-regeneration` | Whole-page HTML regeneration |
| `markdown-born-accessible-regeneration` | Markdown regeneration |
| `adaptive-evidence-grounding` | Conditional attributed ACT evidence |
| `measured-evaluation-and-rollback` | Evaluation, preservation measures and selection |

The loader validates the manifest and hashes each skill definition and the manifest. Iteration evidence records the ID, version and digest of each activated skill. **Skills**, **Tools** and **Agents** under **Catalogs** show the inventory.

## Typed tools

In `web/app/remediation_tool_registry.py`, `ToolContract` declares a tool's name, version, description, required inputs, output type, deterministic flag and whether it changes the candidate. `ToolRegistry.invoke()` checks registration, inputs and output type, and records the outcome. Handlers also validate generated HTML, selectors and permitted changes.

```python
# docs-test: offline
from remediation_tool_registry import ToolContract, ToolRegistry

registry = ToolRegistry()
registry.register(
    ToolContract("count", "1.0", "Count supplied observations", ("items",),
                 "integer", True),
    lambda items: len(items),
)
assert registry.invoke("count", items=["a", "b"]) == 2
assert registry.records[-1]["status"] == "completed"
try:
    registry.invoke("count")
except ValueError:
    pass
else:
    raise AssertionError("Missing required input was not rejected")
```

## Candidate selection and rollback

Candidates are ranked by, in order:

1. distance to the run's targets;
2. fewer Axe issues, then a higher Lighthouse score;
3. the highest lowest retention percentage among text, links, images and media, then text retention;
4. RGB similarity to the original, for policies that patch the page (up to P2).

For Axe `a`, Lighthouse `l`, maximum `A` and minimum `L`, the distance is `max(a − A, 0) / max(A, 1) + max(L − l, 0) / 100`, plus an IBM term when the run has an IBM target.

A candidate is retained only if it passes the checks, improves on the measurements, has no regression against the original in Axe, IBM violations or Lighthouse, and ranks above the current best. A worse candidate is rolled back, and the feedback describes the rejected change.

P5 asks a decision model to choose among admissible policy and model actions, or to stop. No history from other runs is used. Separately, a verified cache (`web/app/harness/verified_cache.py`) can serve an accepted result for the same document and settings without model calls.

## Stopping and accounting

Cost, time, candidate and attempt limits, a user stop, and repeated candidates without gain end a run. Usage records include responses that later fail parsing. Cost checks happen after calls, so the final charge can exceed the budget by a call in progress. Each run keeps its selected model configuration.

See [evidence](../guide/evidence.md), [preservation](preservation.md) and [verification tests](../development/testing.md).
