# Evaluation pipeline

The evaluator is a Node/Express service that runs browser-based accessibility tools. It returns measurements, captured evidence and execution metadata to the Python worker.

## Interface

Main scores and thresholds use Axe WCAG issue instances, without Best Practices. The evaluator keeps WCAG findings and Best Practices as separate counts. In its response, `axe.violations` is the combined count and `axe.wcag_violations` the WCAG count; the application uses the latter. IBM Equal Access checks the same document with the same WCAG version and level.

The endpoints are in `evaluator/server.js`. The Compose configuration does not publish them to the host; other services reach them at `http://evaluator:3000`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service and tool metadata |
| POST | `/evaluate` | Evaluate an experiment ID and a list of URLs |
| POST | `/harness/capture`, `/harness/origin-snapshot`, `/harness/validate` | Capture and candidate checks used by remediation |

For a health check from the host:

```bash
docker compose exec evaluator wget -qO- http://127.0.0.1:3000/health
```

The web application at `http://localhost/` is a different service. A request body looks like this:

```json
{
  "experiment_id": 42,
  "urls": ["https://example.org/"],
  "axe_standard": "wcag22aa",
  "axe_include_best_practices": false,
  "runtime_config": {},
  "quality_policy": {}
}
```

The request can also set the viewport and browser identity. Calling the endpoint visits pages and writes files. For research work, submit through A11yResearch so that progress and provenance are recorded.

## Execution

For each URL the service runs Axe with IBM Equal Access, and Lighthouse. When complete evidence is required, Lighthouse measures the same acquired document; otherwise it loads the page separately. A batch can mix successful and failed pages; each item states its status.

The acquisition keeps rendered HTML, response HTML when available, a screenshot and page features. Remediation candidates are measured on a frozen replay of the acquired page, and `dataset-server` serves them inside the Docker network.

## Quality checks

`evaluator/acquisition_quality.js` validates the quality policy and the acquisition evidence. Unsuccessful items are stored as failed with their error, apart from valid observations. Challenge responses and unusable captures appear as acquisition problems. Blocked pages can be kept as failed results with their evidence.

## Response contents

A successful item can include URL and status, execution time, screenshot path and mode, acquisition metadata, snapshot paths, page features, Axe and IBM summaries, Lighthouse score and raw report paths.

Environment metadata records the Node, browser, Axe and Lighthouse versions and related policy context. It describes the execution that produced the observation.

## Artifacts

Raw reports and captured sources are written under the experiment's artifact directory. Web download handlers check the result and allowed roots before serving them.

## Resource isolation

Tool execution uses helper processes to contain timeouts and crashes. Network restrictions and credential isolation are set at deployment; see [Security](security.md).

## Tests

The runtime image does not include npm. Build a test image and run Node's test runner:

```bash
docker build -t a11yresearch-evaluator:test evaluator
docker run --rm --init --network none --tmpfs /results --tmpfs /data \
  -e NODE_PATH=/evaluator/node_modules -v "$PWD:/workspace:ro" \
  -w /workspace/evaluator a11yresearch-evaluator:test \
  sh -c 'node --test tests/*.test.js'
```

The tests use controlled inputs. A small live pilot can also check rendering and connectivity for the sites in a planned collection.
