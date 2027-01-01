# Configuration

Open **Configuration** under **System** in the sidebar. It holds connection settings and default execution limits. Select **Save configuration** to store changes.

## Settings

| Field | Meaning |
| --- | --- |
| OpenRouter API key | Provider credential. Leave blank to keep the stored key |
| Provider URL | Base address of the provider API |
| Time zone | Zone used for recorded and displayed times |
| Parallel remediation runs | 1–5, default 2 |
| Parallel acquisitions | 1–5, default 1. With 1, each page is measured alone |

Model choices, reasoning and provider metadata are managed in [Models](models.md). Targets, budgets and other run controls are set in **New remediation**; see [Remediation](remediation.md). Acquisition options are set in [New acquisition](acquisition.md).

## Language and theme

The controls at the foot of the sidebar switch between English and Spanish and cycle the theme through **Dark**, **Light** and **Follow operating system**. The choices are kept for the browser session.

## RAG-ACT

Initialize, update and inspect the example corpus on the **RAG-ACT** page. See [Adaptive RAG-ACT](rag.md).

## Settings and reproducibility

The effective configuration combines environment defaults with saved `app_settings` values. A saved value takes precedence. Editing `.env` therefore may not change a setting already saved in the interface. Dynamic-page timing is set with environment variables.

Keep secrets out of protocols, screenshots, exports and support requests. Record the relevant non-secret settings, source revision and run configuration instead. See the [settings reference](../technical/settings.md).

!!! warning "Maintenance actions"
    Deleting evaluations or runs removes research records and can remove their files. Export or back up first. Deleting an evaluation also deletes the remediation runs built on its pages.
