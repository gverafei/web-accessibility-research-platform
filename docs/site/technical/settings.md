# Settings reference

The defaults are in `web/app/settings.py`; deployment values also come from `.env.example`, Compose and `web/app/config.py`. Persisted settings override recognized defaults, so an existing installation can differ from these tables.

**Configuration** holds the time zone, the OpenRouter address and key, and the number of simultaneous acquisitions and remediations. Model catalogues and the local Ollama model are on the **Models** page. Per-run limits are set on **New remediation**.

## Persisted settings

| Key | Code default | Meaning |
| --- | --- | --- |
| `parallel_acquisitions` | `1` | Evaluations acquired at once, 1–5 |
| `parallel_remediations` | `2` | Remediation runs at once, 1–5 |
| `app_timezone` | `APP_TIMEZONE` or `America/Mexico_City` | Time zone for records |
| `openrouter_api_key` | `OPENROUTER_API_KEY` or empty | Cloud credential |
| `openrouter_base_url` | `OPENROUTER_BASE_URL` or `https://openrouter.ai/api/v1` | Discovery and chat API base |
| `remediation_model_catalog_json` | Empty, bundled catalogue | Generative model choices |
| `decision_model_catalog_json` | Empty, bundled catalogue | Decision models |
| `ollama_base_url`, `ollama_model` | Empty | External local model |
| `ollama_capabilities_json` | `[]` | Capabilities read from Ollama |
| `axe_standard` | `wcag22aa` | Default standard; each acquisition chooses its own |

## Targets and limits

These keys have no form field; the code defaults apply unless a value is stored.

| Key | Code default |
| --- | --- |
| `remediation_min_lighthouse` | `90` |
| `remediation_max_axe` | `5` |
| `remediation_min_ibm_score` | `85` |
| `remediation_max_iterations` | `3` |
| `remediation_max_cost_usd` | `0.25` |
| `remediation_max_execution_seconds` | `360` |

**New remediation** proposes its own per-URL values, which each run stores:

| Control | Proposed | Accepted range |
| --- | --- | --- |
| Budget (US$) | 2 | 0.001–5 |
| Candidates | 10 | 1–10 |
| Time (seconds) | 900 | 30–7,200 |

Score targets are optional and off by default. Without them a run keeps improving within its limits. Cost and time are continuation thresholds, not strict caps on an operation already in progress.

## Page capture

| Key | Code default | Environment variable |
| --- | --- | --- |
| `page_load_timeout_ms` | `60000` | `PAGE_LOAD_TIMEOUT_MS` |
| `network_idle_timeout_ms` | `15000` | `NETWORK_IDLE_TIMEOUT_MS` |
| `page_settle_delay_ms` | `2000` | `PAGE_SETTLE_DELAY_MS` |
| `dom_stability_window_ms` | `1500` | `DOM_STABILITY_WINDOW_MS` |
| `dom_stability_timeout_ms` | `10000` | `DOM_STABILITY_TIMEOUT_MS` |
| `scroll_step_px` | `700` | `SCROLL_STEP_PX` |
| `scroll_delay_ms` | `400` | `SCROLL_DELAY_MS` |
| `max_scroll_steps` | `30` | `MAX_SCROLL_STEPS` |

Screen size and WCAG version are chosen per acquisition. Record the effective configuration and the load metadata of each result for reproducibility.

## Process environment

| Variable | Role |
| --- | --- |
| `WEB_HOST_PORT` | Loopback port of the web application, default 80 |
| `SECRET_KEY` | Flask session signing; change the example value |
| `SESSION_COOKIE_SECURE` | Set `true` only behind an HTTPS proxy |
| `BEHIND_PROXY` | Set `1` only behind one HTTPS reverse proxy |
| `EVALUATOR_URL` | Evaluator service, normally `http://evaluator:3000` |
| `EVALUATOR_PARALLEL_AUDITS` | Audits measured at once; empty chooses from CPUs and memory, at most 4 (at most 8 if set) |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Application database connection |
| `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` | MySQL initialization |
| `HARNESS_MAX_REQUEST_BYTES` | HTTP request limit, default 3,221,225,472 bytes (3 GiB) |
| `DATASET_ROOT` | Candidate and dataset root, default `/datasets` |
| `HARNESS_ROOT` | Engine catalogue, default `/data/harness` |
| `QDRANT_URL` | Retrieval service, default `http://qdrant:6333` |
| `RAG_COLLECTION` | Retrieval collection, default `wcag_act_examples` |

Changing MySQL initialization variables does not change credentials in an initialized volume. Change database users through database administration instead of deleting research data.

## Pure recipe example

```python
# docs-test: offline
from remediation_recipes import common_conditions

defaults = common_conditions({})
assert (defaults["lighthouse"], defaults["axe"], defaults["iterations"]) == (90, 5, 3)
assert (defaults["cost"], defaults["seconds"]) == (0.25, 360)
assert common_conditions({"remediation_max_axe": "2"})["axe"] == 2
```

It reads no database and calls no model.

## Secrets and updates

The OpenRouter key is a sensitive persisted setting. Treat database backups as secret-bearing files. Saving Configuration with an empty key field keeps the stored key.

Non-secret controls and the frozen model snapshot describe an experiment. Provider credentials stay in the installation's private environment.
