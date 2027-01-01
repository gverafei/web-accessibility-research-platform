# A11yResearch: Web Accessibility Research Platform

![Evaluation report with the measurements of each page](docs/site/assets/readme/evaluation-report.png)

A11yResearch [1.1.0](VERSION) helps researchers acquire and evaluate collections of web pages, remediate accessibility barriers with explicit AI controls, and compare original and repaired pages while keeping reproducible evidence.

[Complete documentation](https://gverafei.github.io/web-accessibility-research-platform/) · [Installation](https://gverafei.github.io/web-accessibility-research-platform/getting-started/installation/) · [Researcher guide](https://gverafei.github.io/web-accessibility-research-platform/guide/acquisition/) · [Technical architecture](https://gverafei.github.io/web-accessibility-research-platform/technical/architecture/) · [Changes](CHANGELOG.md)

## Features

- **Acquisition** of public URLs and seeded Tranco samples. Each page is saved as a frozen copy that can be reproduced without the live site.
- **Evaluation** with Axe, IBM Equal Access and Lighthouse, for a chosen WCAG version, level and screen size.
- **Interface verification** (optional): a decision model compares screenshots to detect incomplete copies and repairs that damage a page.
- **Remediation** with six intervention policies (P0–P5), from one instruction to guided selection, with budget, time and candidate limits.
- **Projects** that keep separate studies apart in one installation.
- **Reports and comparisons** with CSV and JSON downloads, recorded model calls and costs.
- **Exchange** of evaluations and remediation runs as portable `.warp` packages. Importing calls no model or evaluator.
- **Browser extension** for Chrome and Edge, and an interface in English and Spanish.

Acquiring and measuring pages does not use a language model. Interface verification and remediation call the models that you configure and may incur charges.

## Quick start

Requirements: Git, Docker with Compose, and a browser.

```bash
git clone https://github.com/gverafei/web-accessibility-research-platform.git
cd web-accessibility-research-platform
cp .env.example .env
# Edit .env: set private secrets and passwords before starting.
docker compose up -d --build
```

Open **http://localhost** and choose **New acquisition**. To try it without a model, turn off **Verify each acquisition**. To remediate pages, add an API key in **Configuration**, review **Models** and prepare the examples in **RAG-ACT**. See the [installation guide](https://gverafei.github.io/web-accessibility-research-platform/getting-started/installation/).

> The application has no user accounts and is meant for local research use. Do not expose it directly to the Internet. Keep `.env`, provider keys and captured pages private.

## Versions

| Version | Get it | Use it for |
| --- | --- | --- |
| 1.1.0 | `main` or tag `v1.1.0` | New work |
| 1.0.0 | tag `v1.0.0` | The version described in the SoftwareX article, including WAVE and local HTML datasets |

Version 1.1.0 uses its own database and does not convert the one of 1.0.0. To keep earlier work, export it from 1.0.0 as `.warp` and import it in 1.1.0. Install each version in its own folder.

## Services

| Service | Responsibility |
| --- | --- |
| Web · Flask | Interface, reports, configuration and exchange |
| Worker · Python | Acquisition, verification and remediation jobs |
| Evaluator · Node/Chromium | Capture, frozen replay, Axe, IBM Equal Access and Lighthouse |
| Dataset server | Internal serving of stored HTML |
| MySQL | Records, settings and provenance |
| Qdrant | Retrieval of ACT examples |

MySQL and Qdrant use named volumes; `results/`, `data/` and `datasets/` hold the other evidence. Back up both.

## Browser extension

Load `browser_extension/` as an unpacked extension in Chrome or Edge. It sends the address of the active tab to A11yResearch at `http://localhost`, not its cookies or session. For another address, build a copy with `scripts/build_extension.sh`. See the [extension guide](https://gverafei.github.io/web-accessibility-research-platform/guide/extension/).

## SoftwareX illustrative examples

The [example collection](examples/softwarex/) provides seven `.warp` packages from the article, among them the 900-page evaluation and the 125 remediation runs. Download them from the [example Release](https://github.com/gverafei/web-accessibility-research-platform/releases/tag/softwarex-examples-v1) and open them with **Import**.

## Interface at a glance

![Dashboard with summary metrics and recent work](docs/site/assets/readme/dashboard.png)

![Model and policy selection on the New remediation screen](docs/site/assets/readme/model-selection.png)

![List of remediation runs with progress, results and cost](docs/site/assets/readme/remediation-runs.png)

![Remediation report with measurements before and after](docs/site/assets/readme/remediation-report.png)

![Model catalogue](docs/site/assets/readme/model-catalogue.png)

## Development

The [development guide](https://gverafei.github.io/web-accessibility-research-platform/development/) explains the offline tests of the web application, the evaluator and the extension. The documentation is in `docs/site/`.

## Citation

G. Vera-Amaro, J.R. Rojano-Cáceres, F. Juárez-Pérez, A11yResearch: A reproducible platform for web accessibility evaluation and remediation with AI agents, SoftwareX 37 (2027) 103340. <https://doi.org/10.1016/j.softx.2026.103340>

State the version that you used.

## License

[MIT](LICENSE). Third-party HTML, images and screenshots captured by the software keep their original rights.
