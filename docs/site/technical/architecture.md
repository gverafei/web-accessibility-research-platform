# Software architecture

The platform version is recorded in the repository's root `VERSION` file. The browser extension, evaluator package, agent procedures and portable data formats carry their own version identifiers.


A11yResearch separates its researcher interface, persistent scheduler, browser evaluator and artifact-serving responsibilities. Models support generation and diagnosis within the remediation workflow; the worker coordinates processing and stores results.

```mermaid
flowchart LR
  R[Researcher / extension] --> W[Web · Flask :5000]
  W --> DB[(MySQL · db:3306)]
  J[Worker · Python] --> DB
  J --> E[Evaluator · Node :3000]
  W -. health check .-> E
  E --> P[Public HTTP/S pages]
  E --> D[Dataset server :8080]
  J -. explicit model calls .-> L[OpenRouter / external Ollama]
  J -. ACT retrieval and synchronization .-> Q
  W -. example browser .-> Q[(Qdrant :6333)]
  W --> A[Artifact directories]
  J --> A
  E --> A
  D --> DS[Datasets / candidates]
```

## Service responsibilities

| Service | Entry point | Responsibility |
| --- | --- | --- |
| `web` | `web/app/main.py` | Projects, forms, reports, configuration, imports/exports and HTTP interfaces (English and Spanish) |
| `worker` | `web/app/worker.py` → `jobs.run_worker` | Persistent evaluation, remediation, categorization and explicitly queued RAG-ACT maintenance |
| `evaluator` | `evaluator/server.js` | Controlled browser/tool execution and raw evidence |
| `dataset-server` | `dataset_server/server.py` | Serve stored HTML/candidates inside the network with resource policies |
| `db` | `db/Dockerfile` (MySQL) | Jobs, results, settings, projects, provenance and comparisons |
| `qdrant` | `qdrant/Dockerfile` | Local ACT retrieval collection |

The worker shares the web image and code but has no HTTP listener. Serving a report does not run an evaluation within a Flask request. There is one worker process. It runs acquisitions and remediations in separate thread slots (1 and 2 by default, up to 5 each). It is not a distributed queue. All services start with `docker compose up -d --build`; no profile is needed.

## Network and ports

Compose defines the bridge network `accessibility_net`, with IPv6 enabled. `db`, `evaluator`, `dataset-server` and `qdrant` are service DNS names within it.

Only the web service is published, on the loopback interface: `127.0.0.1:${WEB_HOST_PORT:-80} → 5000`. The others have no host port in `docker-compose.yml`.

| Service | Address from the host | Address inside Docker |
| --- | --- | --- |
| Application | `http://localhost/` | `http://web:5000/` |
| Evaluator | Not published | `http://evaluator:3000` |
| MySQL | Not published | `db:3306` |
| Dataset files | Not published | `http://dataset-server:8080/` |
| Qdrant | Not published | `http://qdrant:6333/` |

## Persistent storage

`mysql_data` and `qdrant_data` are Docker **named volumes**. `/results`, `/data` and `/datasets` are **container mount paths** bound to repository directories.

Browser evidence lives under `/results/raw`, remediation candidates and replay files under `/datasets`, and the remediation engine's record catalogue under `/data/harness`. MySQL records paths and identities. A database-only backup is incomplete.

## Research-control boundaries

The UI freezes source, model, policy and limit choices at submission. The worker validates model output, measures each candidate in a frozen replay of the acquired page, and selects the retained candidate. Qdrant contributes attributed ACT examples when ACT grounding is on.

Axe, IBM Equal Access and Lighthouse measurements do not call a language model. Optional visual verification of acquired pages and remediation do. OpenRouter and Ollama are external services, not Compose services.

See [jobs](jobs.md), [storage](storage.md), [evaluation](evaluation.md) and [agent runtime](agent-runtime.md) for the detailed contracts.
