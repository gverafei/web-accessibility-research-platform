# Installation

A11yResearch runs as six cooperating Docker services. Its single `docker-compose.yml` builds them from the repository so the application, extension and documentation correspond to the same source revision.

## Requirements

- Git and Docker with the Compose plugin (`docker compose`).
- A modern browser for the web application.
- Internet access for live-page acquisition and the initial image/dependency downloads.
- Disk space for captured HTML, raw reports and screenshots. Storage grows with the number and complexity of acquired pages.

There is no measured universal RAM or CPU minimum. Begin with a small evaluation, observe browser memory and disk usage, and increase the cohort only after the pilot succeeds. Ollama is optional and runs outside this Compose stack.

## Clone and configure

```bash
git clone https://github.com/gverafei/web-accessibility-research-platform.git
cd web-accessibility-research-platform
cp .env.example .env
```

Edit `.env` before starting. Set a private `SECRET_KEY`, database passwords and an appropriate time zone. Keep the database name/user consistent with the supplied Compose configuration. Do not commit `.env` or a provider key.

For a first measurement-only experiment, leave `OPENROUTER_API_KEY` empty and turn off **Verify each acquisition**. Add the key for visual verification, remediation or cloud categorization.

## Build and start

```bash
docker compose up -d --build
docker compose ps
```

Open [http://localhost](http://localhost). MySQL may take longer than the other services to initialize on the first start. If the page is temporarily unavailable, inspect the logs rather than repeatedly rebuilding:

```bash
docker compose logs --tail=100 web db worker
```

The web service compiles the English/Spanish translation catalogues from the checked-out source before serving requests. Compiled catalogues are generated locally, not committed to Git.

Web and worker build from `web/Dockerfile`, evaluator from `evaluator/Dockerfile`, dataset-server from `dataset_server/Dockerfile`, MySQL from `db/Dockerfile` and Qdrant from `qdrant/Dockerfile`. The last two start from the official images. Building downloads base images and dependencies when they are not already cached.

To build without starting or restarting any service:

```bash
docker compose build
```

## Ports and services

| Service | Internal address | Published host address |
| --- | --- | --- |
| Web application | `web:5000` | `127.0.0.1:80` (port set by `WEB_HOST_PORT`) |
| Worker | No HTTP listener | None |
| Evaluator | `evaluator:3000` | None |
| Dataset server | `dataset-server:8080` | None |
| MySQL | `db:3306` | None |
| Qdrant | `qdrant:6333` | None |

Service names resolve inside the Docker network; they are not fixed IP addresses. See [architecture](../technical/architecture.md) for mounts and network boundaries.

## Confirm the installation

1. Open **Configuration** and check the time zone.
2. Create a two-page acquisition with **Verify each acquisition** turned off.
3. Confirm the evaluation progresses and opens a report with screenshots, Axe counts, IBM Equal Access violations and Lighthouse scores.
4. Confirm **Manage URLs** lists the completed acquisitions.

A read-only evaluator health check, run from the web container:

```bash
docker compose exec web python -c "import urllib.request; print(urllib.request.urlopen('http://evaluator:3000/health').read().decode())"
```

## Stop and restart safely

```bash
docker compose stop
docker compose start
```

Pause a running evaluation through the UI before maintenance when practical. Do not run `down -v`: it deletes the named database/vector volumes. A database volume alone is not a complete backup; see [storage and backup](../technical/storage.md).

!!! warning "Local research deployment"
    The application does not provide a production multi-user authentication boundary. Compose publishes the web port on loopback only. Do not expose this installation directly to the public Internet.
