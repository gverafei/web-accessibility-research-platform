# Tests and verification

Verification should match the change's risk. Documentation builds do not make paid calls; web/evaluator tests use controlled fixtures where possible. Live-site behavior needs a separate bounded pilot.

## Web suite

Build the images, compile the translations into the source folder, then run the suite in a disposable container with the current sources mounted read-only:

```bash
docker compose build
docker compose run --rm --no-deps web pybabel compile -d /app/translations
docker run --rm --env HARNESS_TESTING=1 --env PYTHONPATH=/web/app \
  --volume "$PWD/web:/web:ro" \
  --volume "$PWD/dataset_server:/dataset_server:ro" \
  --volume "$PWD/evaluator:/evaluator:ro" \
  --workdir /web/tests a11yresearch-web \
  python -m unittest discover -q -s . -p 'test_*.py'
```

This starts no second worker and touches no research data.

## Evaluator and extension

The evaluator tests run in the evaluator image, which holds the evaluator sources from the last build:

```bash
docker run --rm --init --tmpfs /results --volume "$PWD/web:/web:ro" \
  a11yresearch-evaluator sh -c 'node --test --test-concurrency=4 tests/*.test.js'
```

The extension and web JavaScript tests need Node on the host:

```bash
node --test browser_extension/tests/*.test.cjs
node --test web/tests/*.cjs
```

Browser controls still need a real UI check after reloading the extension. A mocked API test does not verify a side panel in every Chromium-derived browser.

## Remediation test coverage

The remediation suites cover source preservation, usage accounting, evaluator errors, candidate selection and rollback, tool/skill versions and retrieval evidence. They also exercise catalogue validation, reasoning controls, unavailable providers, malformed operations, budget stops and frozen target settings, project isolation and translations. Model responses in regression tests use controlled fixtures.

## Documentation checks

```bash
python -m pip install -r requirements-docs.txt
python docs/tools/check_examples.py
mkdocs build --strict
python docs/tools/check_site.py
```

The example checker validates Python/JSON syntax, shell syntax, marked offline examples and source references. The site checker verifies generated local links, anchors and the search index. Provider connectivity and live-site acquisition are checked separately.

## Visual and behavioral QA

Preview the site/report in a real browser. Check left navigation, search, light/dark mode, narrow layouts, keyboard focus, code copy controls, chart legends and thumbnail loading. When checking scientific figures, inspect rendered output rather than only successful compilation.

Job diagnostics combine container health with committed progress and event records. Offline recovery tests exercise retry, interruption and reserve-exhaustion paths without submitting a live cohort.
