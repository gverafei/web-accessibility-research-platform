# Extending A11yResearch

A11yResearch exposes extension points for models, tools, remediation procedures, measurements and sampling designs. Versioned configuration and evidence connect these components to the experiments that use them.

## Add a model without code changes

Use the researcher-managed [catalogue](../guide/models.md). Discovery/manual provider-qualified identifiers, capabilities, reasoning, order and colors already cover ordinary future model additions. Change provider plumbing only when the request/response protocol actually differs.

Provider integrations use the selected choice ID and its frozen configuration in queued requests and runs.

## Add a typed tool

1. Add a versioned `ToolContract` with required input keys and output type to `web/app/remediation_tools.py`.
2. Register a real handler in `web/app/remediation_jobs.py`.
3. Validate the handler's selectors, paths, limits and candidate mutation scope.
4. Persist invocation, version and error evidence.
5. Add contract and failure-path tests.
6. If a skill uses it, update that skill's tool list and version.

See the executable [registry example](../technical/agent-runtime.md). The typed registry checks basic structure; it does not replace domain validation or sandboxing.

## Add or change a runtime skill

The skill manifests are in `web/app/agent_skills/`. `skill_manifest()` in `web/app/remediation_interventions.py` selects the manifest for an intervention version; the current one is `manifest-four-fixed-v3.json`. Keep the complete ID, version, stages, steps, tools, instruction and sources fields. Cite primary procedure sources where applicable and distinguish platform-authored guidance. Verify that the catalogue computes the new digest and that the skill evidence appears in iterations. The **Skills** catalogue page shows the current manifest.

A runtime procedure changes only when its manifest entry and implementation change. Editing a documentation page does not.

## Add a measurement

A new measurement integrates with evaluator responses, raw evidence storage, database migrations, worker persistence, downloads, comparisons and portable exports. Its response includes availability and failure status as well as the measured value.

Paid or external tools need a configuration choice and usage accounting. Separate tool records preserve each tool's execution and page-state context.

## Change acquisition or sampling

Acquisition policies and sampling-order namespaces are versioned alongside pinned frames, source digests and ordered reserves. Existing cohorts retain their original selector and recovery history.

Sampling tests cover allocation, deterministic ordering, replacements and nonresponse. A live-page pilot can check acquisition behavior for a new policy or source.

## Changes needing a migration plan

Database/schema changes, export format changes, new worker concurrency and changed candidate acceptance are not cosmetic updates. Specify backward compatibility, recoverability, evidence versioning and tests before deploying them to an active installation.

## Shared interface styling

Reuse the shared controls and semantic colors across screens, in `web/app/static/css/theme.css` and `components.css`. The browser extension keeps its own copy of the colors in `browser_extension/sidepanel.css`; `browser_extension/tests/design.test.cjs` fails when they stop matching. Check focus, disabled and hover states, responsive layouts and both themes when changing a shared component.

## Interface text

The interface is available in English and Spanish. Mark new strings for translation and add the Spanish text to `web/app/translations/es/LC_MESSAGES/messages.po`.
