# HTTP interfaces and automation

A11yResearch's Flask routes support its local UI and the browser extension. They are not a versioned, authenticated public API. Use them against the source revision you pinned and check the response status before continuing.

!!! warning "Live operations"
    Acquisition visits websites and writes evidence. Remediation, cloud categorization and acquisition verification can incur provider charges. The documentation build does not run these snippets.

## Addresses, projects and CSRF

The supplied web mapping is `http://localhost/` (port `WEB_HOST_PORT`, default 80). Pages and lists belong to a [project](storage.md#core-entities): the address is `/p/<id>/...`, for example `/p/1/evaluations`. A `GET` page requested without the prefix redirects to the last project used in the session. The extension names its project in the request body instead.

Most form and script `POST` routes require a CSRF token bound to the session cookie. Read it from the `csrf-token` meta tag of any page and send it as the `csrf_token` field or the `X-CSRF-Token` header. The extension API uses no token; it accepts JSON only, and only from browser-extension origins or clients that send no `Origin` header.

Route handlers are in `web/app/routes/` and `web/app/harness/routes.py`.

## Route reference

Paths are relative to `http://localhost`, optionally after `/p/<id>`.

| Method | Path | Contract |
| --- | --- | --- |
| GET/POST | `/acquisition/new` | Form / queue an acquisition |
| GET | `/evaluations` or `/experiments` | Evaluation list |
| GET | `/experiments/<id>` | Evaluation report |
| POST | `/experiments/<id>/pause`, `/experiments/<id>/resume` | Pause or resume pending work |
| GET | `/experiments/<id>/csv`, `/experiments/<id>/json` | Page measurements as CSV or a JSON list |
| POST | `/experiments/csv` | One CSV for the selected evaluations |
| GET | `/experiments/<id>/warp` | Portable `.warp` export (ZIP) |
| GET | `/experiments/<id>/raw/<result_id>/<type>` | Stored file: `axe`, `lighthouse`, `ibm`, `semantic`, `response` or `rendered` |
| GET | `/experiments/<id>/tranco-sample.csv` | Sampling manifest, where available |
| GET/POST | `/experiments/compose` | Combine evaluations |
| GET/POST | `/experiments/import` | Import a `.warp` package |
| GET | `/urls/data` | Catalogue page, JSON with rendered rows |
| GET | `/urls/category-models` | Classifier choices |
| POST | `/urls/auto-categorize` | Queue a categorization job |
| GET/POST | `/urls/auto-categorize/status`, `/urls/auto-categorize/stop` | Job status; stop at a safe boundary |
| GET/POST | `/remediation/launch` | New remediation form / submission |
| GET | `/remediation/` | Remediation runs |
| GET | `/remediation/<id>` | Run report |
| POST | `/remediation/<id>/stop` | Stop after the current candidate |
| GET | `/remediation/<id>/csv`, `/remediation/<id>/trace.json` | Run accounting; full technical trace |
| GET | `/remediation/<id>/export` | `.warp` of a finished run |
| POST | `/remediation/export` | `.warp` of the runs in repeated field `run_ids` |
| GET | `/comparisons`, `/comparisons/<id>` | Comparison studies |
| GET | `/projects`, `/projects/<id>/results.csv` | Projects; one row per remediation run |
| GET/POST | `/configuration/models` | Read or save the model catalogue (JSON) |
| GET/POST | `/configuration/models/decisions` | Read or save the decision-model catalogue |
| GET | `/configuration/models/discover` | Explicit provider metadata discovery |
| GET | `/rag-act`, `/rag-act/status`, `/rag-act/examples/<uuid>` | Saved examples and maintenance status |
| POST | `/rag-act/synchronize` | Queue maintenance: JSON `mode` is `initialize` or `update`; updates require `confirmed: true` |
| GET | `/api/browser-extension/configuration` | Models, policies, projects and limits |
| POST | `/api/browser-extension/requests` | Submit a URL for acquisition and remediation |
| GET | `/api/browser-extension/requests/<id>` | Request progress |
| GET | `/api/browser-extension/requests/latest?url=...` | Latest request for a URL |
| GET | `/api/browser-extension/requests/<id>/candidate` | Retained candidate HTML |

## Queue a URL evaluation

```bash
TOKEN=$(curl --silent --location --cookie-jar cookies.txt --cookie cookies.txt \
  http://localhost/p/1/acquisition/new \
  | sed -n 's/.*name="csrf-token" content="\([^"]*\)".*/\1/p')

curl --fail --dump-header - --output /dev/null \
  --cookie-jar cookies.txt --cookie cookies.txt \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode 'title=Two-page acquisition pilot' \
  --data-urlencode 'source_type=url' \
  --data-urlencode $'urls=https://example.org/\nhttps://www.w3.org/' \
  --data-urlencode 'axe_standard=wcag22aa' \
  --data-urlencode 'viewport=1920x1080' \
  http://localhost/p/1/acquisition/new
```

Replace `1` with an existing project ID. Success is a redirect to the evaluation report; validation errors return the form. Screen sizes are `1920x1080`, `1536x864`, `1366x768`, `1280x720` and `1440x1000`. Optional checkboxes are sent as `on`: `verify_acquisitions` (uses a paid decision model), `reuse_cached_results`, `keep_blocked_pages` and `auto_remediate`. A typed list holds at most 200 URLs. Larger studies use `source_type=tranco`.

## Extension request

Take a model choice `id` from `GET /api/browser-extension/configuration`.

```bash
curl --fail --header 'Content-Type: application/json' \
  --data '{"url":"https://example.org/","selected_model":"openai/gpt-6-luna","strategy":"P2","use_rag":true}' \
  http://localhost/api/browser-extension/requests
```

`strategy` is `P0`–`P5` (default `P2`) and `use_rag` defaults to `true`. Add `project_id` when there is more than one project and no `General` project. The per-URL limits are US$2, 10 candidates and 900 seconds, and the run has no score targets. The platform needs an ACT corpus and a capture verification model, otherwise it answers 409.

A new request returns HTTP 202 with `id`, `status` and `reused: false`. An identical request in progress, or a stored remediation with the same URL, policy, RAG-ACT setting and (except under P5) model, returns HTTP 200 with `reused: true`. `"force_rerun": true` requests a fresh acquisition and remediation.

Poll the request by `id`. Finished runs report `accepted`, `completed_with_warnings`, `failed` or `stopped`. They include `report_url` and `measurements`: `original` and `final` hold `axe`, `lighthouse`, `ibm` and `ibm_score`; `targets` is empty for runs without targets. `final` is empty when the original was retained. `candidate_url` appears only when a candidate was retained. Implementation: `web/app/routes/extension_api.py`.

## Scope a paid category job

```bash
curl --fail --header 'Content-Type: application/json' \
  --header "X-CSRF-Token: $TOKEN" --cookie cookies.txt \
  --data '{"model":"openai/gpt-6-luna","experiment_id":42}' \
  http://localhost/p/1/urls/auto-categorize
curl --fail --cookie cookies.txt http://localhost/p/1/urls/auto-categorize/status
```

Use an enabled `id` from `GET /urls/category-models` as `model`. The evaluation must be completed and belong to the project. Omit `experiment_id` to categorize the whole project. An active job is returned with its stored status.

## Catalogue data

`GET /urls/data` accepts `q`, `page`, `size` (5, 10, 25, 50 or 100), `sort` (`url`, `name`, `axe`, `ibm`, `lighthouse`, `category`, `evaluation`, `date`) and `direction`.

## Saved RAG-ACT examples

Query parameters of `/rag-act` are `q`, `source` (`official` or `complementary`), `outcome` (`passed` or `failed`), `size` (5/10/20/25/50/100/250/500) and `page`. Example pages show stored HTML as escaped text. A changed collection returns HTTP 409, an unavailable service HTTP 503.

## Model catalogue

Read `/configuration/models` first. Save a JSON object with a `choices` array of 1 to 32 entries, validated by `validate_catalog()` in `web/app/remediation_model_choices.py`. Saving does not change existing runs. The catalogue UI is the simpler route; see [models and reasoning](../guide/models.md).
