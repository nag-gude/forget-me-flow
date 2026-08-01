# Deploying Forget-Me Flow

Forget-Me Flow is a two-process local stack (FastAPI + Next.js) plus an **optional** DataHub GMS. The product API does **not** embed DataHub — use the official quickstart (or a remote GMS) and point `DATAHUB_GMS_URL` at it.

Architecture diagrams (`assets/System Context.png`, `assets/Component View.png`, `assets/Architecture.png`) and privacy boundary: [ARCHITECTURE.md](./ARCHITECTURE.md). DataHub wiring: [DATAHUB.md](./DATAHUB.md). Product overview: [README.md](../README.md).

## Pre-deployment checks

From the repository root:

```bash
cp -n .env.example .env
cp -n .demo.local.env.example .demo.local.env

python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd web && npm install && npm run build && cd ..

make seed
make bootstrap
make test
```

Smoke the API after start:

```bash
curl -s http://localhost:8000/api/health
# {"ok":true,"service":"forget-me-flow"}
```

OpenAPI is at `http://localhost:8000/docs`.

## Local (recommended for judges)

```bash
# Terminal A — API
make api          # http://localhost:8000

# Terminal B — UI
make web          # http://localhost:3000
```

For a live context graph on camera:

1. `datahub docker quickstart` (GMS `:8080`, UI `:9002`)
2. `.env`: `DATAHUB_MODE=gms`, `DATAHUB_GMS_URL=http://localhost:8080`
3. `make emit-datahub && make seed && make bootstrap`
4. Restart API so it picks up env

## Docker Compose (API only)

`docker-compose.yml` runs the FastAPI service. It does **not** start DataHub, Elasticsearch, Kafka, or the DataHub UI.

```bash
cp -n .env.example .env
# For GMS on the host from the container:
#   DATAHUB_MODE=gms
#   DATAHUB_GMS_URL=http://host.docker.internal:8080

docker compose up
# API: http://localhost:8000
```

Run the Next.js UI on the host (`make web`) against that API. Ensure `CORS_ORIGINS` in `.env` includes `http://localhost:3000`.

## Environment checklist

| Variable | Notes |
| -------- | ----- |
| `CASE_FINGERPRINT_SECRET` | Stable for the life of a demo; rotating mid-demo breaks short-circuit |
| `DEMO_SANDBOX` | Must be `true` for execute |
| `DATAHUB_MODE` | `fixture` (offline) or `gms` (live) |
| `DATAHUB_GMS_URL` / `DATAHUB_TOKEN` | Live GMS endpoint + optional token |
| `RELEASE_PLAN_JSON_URL` | Public `http(s)` URL of committed `plan.json` for writeback |
| `DEMO_SUBJECT_ID` | In `.demo.local.env` only (git-ignored) |

Never commit `.env` or `.demo.local.env`. Never put raw subject IDs in DataHub writeback payloads, logs, or committed artifacts.

## Production hardening (beyond the hackathon demo)

- [ ] Rotate `CASE_FINGERPRINT_SECRET` with a planned rematch strategy
- [ ] Put TLS in front of API and UI; restrict CORS to known origins
- [ ] Keep `DEMO_SANDBOX=true` and local DuckDB path confinement unless you redesign for a controlled staging warehouse
- [ ] Authenticate reviewers before intake; do not expose unauthenticated case create on the public internet
- [ ] Store only HMAC fingerprints in durable storage; retain redaction in exception handlers
- [ ] Gate writeback on environment + release-demo flag; reject non-`http(s)` plan URLs

## Rollback

Local demo state is disposable: delete `data/cases.db`, `data/sandbox.duckdb`, and `runtime/cases/` then `make seed && make bootstrap`. Committed `examples/cases/` are versioned with git — revert the commit if a bad public artifact was published. DataHub institutional memory entries may need a manual catalog cleanup if a bad writeback landed.
