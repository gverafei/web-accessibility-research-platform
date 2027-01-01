# Your first experiment

This walkthrough starts with ordinary web evaluation and then demonstrates one remediation. The first part does not require an AI account.

## 1. Acquire two public pages

Open **New acquisition**, keep **Web URLs**, and enter:

```text
https://example.org/
https://www.w3.org/
```

Give the acquisition a descriptive name. Turn off **Verify each acquisition** so that no model is called. For a genuinely new measurement, also turn off **Reuse an existing acquisition**; with reuse on, a compatible stored result can be copied instead of visiting the page again.

Submit the form. A11yResearch creates a queued evaluation and its worker acquires the pages. The web application remains usable while the browser work runs. Navigate to **Evaluations** to inspect progress or pause the job.

## 2. Inspect the report

Open the completed evaluation. The report initially displays a loading state when preparing a large analysis. Check:

- The URL measurement matrix, including thumbnails and individual measurements.
- The available source HTML, raw tool reports and environment metadata.
- The charts and their sample counts. Missing measurements are not successful zero-issue results.

Acquisition failures include browser or network error details. The [troubleshooting guide](../reference/troubleshooting.md) explains recovery steps.

## 3. Configure models and examples

Set the OpenRouter API key under **Configuration**. Review the enabled models under **Models**, and save each tab you change. Visual verification needs an enabled decision model with vision.

For local repair, open **Models → Local LLM (Ollama)**, enter the server address, refresh its installed models, choose one and test it. Docker must be able to reach that address.

Open **RAG-ACT** and choose **Initialize knowledge**. New remediation needs this ACT corpus.

## 4. Submit one remediation

Open **New remediation** and enter one URL. Choose the repair model and the **P1 · Minimal patches** policy. Review the targets and limits (budget, time and candidates per URL). Decide whether **Use RAG-ACT** should be on for this experiment. Reusing an existing acquisition avoids capturing the page again.

Submit only one page first. Cloud repair is a paid operation. The cost and time controls bound continuation, not an exact prepayment limit; a completed provider call can put the recorded cost above the threshold.

## 5. Read the evidence

The remediation report shows the retained candidate, its target status, the [iteration trace and activity log](../guide/evidence.md). Inspect the page as well as its scores. A candidate with warnings is distinct from one reaching the targets.

Use [comparisons](../guide/comparisons.md) to pair the candidate with its original. Export the original evaluation as a `.warp` package if you want to share the acquired evidence with a collaborator.

## Next steps

For a larger study, use [Tranco sampling](../guide/tranco.md), document your [sampling and curation protocol](../guide/datasets.md), and hold the model, targets and policy fixed across paired runs. The guide to [comparisons](../guide/comparisons.md) explains how A11yResearch keeps those pairs aligned.
