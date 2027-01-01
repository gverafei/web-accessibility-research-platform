# Models and reasoning

The **Models** page keeps an editable model catalogue, so a researcher can adopt a new model without changing the source code. Discovery reads provider metadata; it does not generate content or change existing runs.

## Fresh-install defaults

The bundled catalogue is `default_catalog()` in `web/app/remediation_model_choices.py`. A saved catalogue takes precedence.

| Choice | Model identifier | Reasoning |
| --- | --- | --- |
| GPT-6 Luna (default) | `openai/gpt-6-luna` | Light (`low`) |
| GPT-6 Luna | `openai/gpt-6-luna` | High |
| GPT-6.1 Sol | `openai/gpt-6.1-sol` | Light (`low`) |

## Add a model from OpenRouter

1. Open **Models** and the **Generative models** tab.
2. Select **Add model from OpenRouter** to load the provider list.
3. Search by name, provider or model ID and add the model.
4. Review the label, color, reasoning and capability fields.
5. Reorder or disable choices and choose one enabled default.
6. Select **Save model catalogue**.

The web and extension sliders show the enabled choices in the saved order.

A choice must have an explicit provider-qualified identifier, such as `provider/model-name`, and known metadata showing text input, JSON responses and an output limit. Each choice has its own ID, so one model can appear with different reasoning settings. The catalogue holds 1–32 choices, at least one enabled and at most one default. Router aliases, Ollama aliases and decision models are rejected here.

## Decision models

The **Decision models** tab lists the models that select the next P5 action and review categories. The defaults are `openai/gpt-6-luna-decisions` (enabled, default) and `typesafe/jev-1.13` (disabled). Exactly one enabled model is the default.

## Capabilities

Metadata describes image input, temperature support, reasoning support, context length, output limits and pricing when available. Capture verification by screenshot needs a model with image input.

“Light” maps to provider effort `low`. Reasoning settings do not select a different model ID. Higher effort can use more tokens and time at the same per-token price.

## Frozen selection

At submission, `frozen_model_configuration()` saves the choice and its SHA-256 digest. The run keeps that model and reasoning after later catalogue edits. The one exception is the display color: a color edited in **Models** also applies to earlier runs of the same choice.

## Local models

The **Local LLM (Ollama)** tab stores a server address and an installed model. **Refresh installed models** reads the installed models without generating content; then select **Save model settings**. The server must be reachable from the containers, for example `http://host.docker.internal:11434`. Clear both fields to disable it.

The local model can be used for [URL categorization](manage-urls.md). It is not offered in the **New remediation** model slider. See [Configuration](configuration.md) and [Troubleshooting](../reference/troubleshooting.md).
