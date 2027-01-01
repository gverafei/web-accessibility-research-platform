# Source map

This map connects documentation topics to their implementation files. Paths are relative to the repository root.

| Area | Primary implementation |
| --- | --- |
| Application/bootstrap | `web/app/main.py`, `web/app/config.py` |
| Projects | `web/app/projects.py`, `web/app/routes/projects.py` |
| Navigation and layout | `web/app/navigation.py`, `web/app/templates/base.html`, `web/app/static/css/theme.css` |
| General settings | `web/app/settings.py`, `web/app/routes/experiments.py` |
| Model catalogues | `web/app/remediation_model_choices.py`, `web/app/harness/decision_models.py`, `web/app/routes/model_catalog.py`, `web/app/routes/components.py` |
| Ollama | `web/app/local_llm.py` |
| Acquisition and Tranco submission | `web/app/routes/platform.py`, `web/app/workspace_pipeline.py`, `web/app/tranco_sampling.py` |
| Job processing and recovery | `web/app/worker.py`, `web/app/jobs.py` |
| Acquisition verification | `web/app/harness/acquisition_verification.py`, `web/app/harness/interface_verifier.py` |
| Evaluation reports | `web/app/routes/experiments.py`, `web/app/evaluation_report.py` |
| IBM Equal Access | `evaluator/ibm_equal_access.js`, `web/app/ibm_metrics.py` |
| Managed URLs and categorization | `web/app/managed_url_catalog.py`, `web/app/classify_site_categories.py`, `web/app/category_models.py` |
| Comparisons | `web/app/routes/platform_comparisons.py` |
| Combine, import and export | `web/app/routes/platform_evaluations.py`, `web/app/result_portability.py`, `web/app/remediation_portability.py`, `web/app/warp_export.py` |
| Remediation submission and report | `web/app/routes/workspace.py`, `web/app/routes/remediation.py`, `web/app/remediation_submission.py` |
| Remediation orchestration | `web/app/remediation_jobs.py`, `web/app/harness/remediation_bridge.py`, `web/app/harness/engine.py` |
| Intervention policies P0–P5 | `web/app/intervention_policies.py`, `web/app/remediation_interventions.py`, `web/app/harness/selection.py` |
| Patch and preservation rules | `web/app/harness/controller.py`, `web/app/remediation_content_contract.py` |
| Agent runtime, skills and tools | `web/app/remediation_agent_runtime.py`, `web/app/remediation_skill_catalog.py`, `web/app/remediation_tools.py`, `web/app/remediation_tool_registry.py` |
| Frozen replay | `web/app/harness/environment.py`, `web/app/harness/frozen_source.py`, `evaluator/origin_snapshot.js` |
| Limits and stopping | `web/app/harness/iteration_policy.py`, `web/app/harness/time_policy.py`, `web/app/harness/run_stop.py` |
| ACT retrieval and example browser | `web/app/harness/retrieval.py`, `web/app/remediation_rag.py`, `web/app/sync_act_rag.py`, `web/app/rag_corpus.py`, `web/app/rag_sync_jobs.py`, `web/app/rag_examples.py`, `web/app/routes/rag_maintenance.py` |
| Database and engine catalogue | `web/app/database.py`, `web/app/harness/store.py` |
| Extension API | `web/app/routes/extension_api.py` |
| Extension client | `browser_extension/manifest.json`, `browser_extension/controls.js`, `browser_extension/sidepanel.js`, `browser_extension/service-worker.js` |
| Evaluator service | `evaluator/server.js`, `evaluator/harness_evidence.js`, `evaluator/acquisition_quality.js` |
| Axe and process isolation | `evaluator/run_axe.js`, `evaluator/run_axe_isolated.js`, `evaluator/isolated_process.js` |
| Lighthouse | `evaluator/run_lighthouse.js`, `evaluator/lighthouse_score.js` |
| Stored page server | `dataset_server/server.py` |

Browse the [source repository](https://github.com/gverafei/web-accessibility-research-platform).

## Where to change common behavior

- Default model catalogue: `default_catalog()` in `web/app/remediation_model_choices.py`.
- Default targets and validation: `web/app/settings.py` and `web/app/remediation_recipes.py`.
- Per-URL limits on New remediation: `web/app/templates/workspace.html`; extension limits: `DEFAULT_LIMITS` in `web/app/routes/extension_api.py`.
- Intervention policies: `web/app/intervention_policies.py` and `web/app/remediation_interventions.py`.
- Capture timing: `web/app/settings.py` and evaluator modules.
- Documentation sidebar: `mkdocs.yml`; page sources: `docs/site`.
