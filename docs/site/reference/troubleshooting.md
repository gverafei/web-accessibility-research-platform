# Troubleshooting

Start from the affected record, its error details and the service logs.

## Evaluation remains queued

Check that `worker` is running and inspect its logs. The interface warns when queued work has no running worker. Acquisitions run one at a time by default; raise the number in **Configuration** if the machine allows it. Confirm the evaluator is reachable.

```bash
docker compose ps
docker compose logs --tail=100 worker evaluator db
```

If the evaluator is unavailable, the pending page is tried again after it returns.

## Progress appears stalled

A complex page can spend significant time in browser and model work. Compare stored results or progress over a meaningful interval. Pause or stop only through the interface, and check errors before submitting a second experiment.

## A page failed or was rejected

A failed page is acquired once more before it is reported. Tranco studies replace failed pages from reserves of the same stratum instead. With visual verification on, a decision model can reject a capture that differs from the live page; the reason is stored with the result.

## Ollama fails or does not appear

Set both the address and an installed model under **Models**. Confirm that Docker can reach Ollama: inside a container, `localhost` is not the host. An unavailable local model is not replaced by a cloud model.

Context-capacity errors mean the page exceeds the model's input capacity. Use a model with a larger context window or a patch policy.

## Cloud model returns 401/403 or is unavailable

Check the OpenRouter key, the exact model ID and account access. The run log identifies the provider request and its error.

## Missing thumbnail or incomplete capture

Check the result's stored files and error. A challenge page, network error or incomplete page is not a zero-issue result. For dynamic content, run a small pilot and review the [capture settings](../technical/settings.md#page-capture). A required login or click is outside a generic URL capture.

## Categorization stops or mislabels pages

Check the stored job and selected classifier before starting another. Only one job runs at a time. The classifier uses the title and URL, not the page content, so review labels.

## Candidate retained with warnings

Read the iteration decisions and activity log. A run can stop at a budget, time or candidate limit, or without further gains, and keep the best measured candidate.

## Import fails

**Import** accepts `.warp` files exported by A11yResearch: evaluations or finished remediation runs. Packages holding local HTML datasets are not supported.

## Documentation deployment fails

Inspect the **Documentation** Actions run, confirm that Pages Source is **GitHub Actions**, and check the `github-pages` environment. Run `mkdocs build --strict` and the documentation checkers locally.
