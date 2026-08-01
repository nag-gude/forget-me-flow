# Workflows — how to actually use Forget-Me Flow

This page is for someone who wants to *run* the product, not just skim the README. Four workflows, ordered by how people typically adopt them: start offline (fixture), switch to live GMS for demos, keep CI green, then treat writeback artifacts as the handoff for the next reviewer.

The common thread: a forget request becomes a compiled plan, the plan becomes sandbox-validated evidence, and release-demo writeback makes that evidence visible in DataHub without leaking the raw subject ID.

## Prerequisites

```bash
cp .env.example .env
cp .demo.local.env.example .demo.local.env   # DEMO_SUBJECT_ID (git-ignored)

python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd web && npm install && cd ..
```

Python 3.11+, Node 20+. Docker is required only when you want a live DataHub quickstart.

## Workflow 1: Offline judge path (fixture)

Zero DataHub process. Fastest first success for UI and API walkthroughs.

```bash
# .env: DATAHUB_MODE=fixture  (default)
make seed
make bootstrap
make api          # :8000
# other terminal
make web          # :3000 → Open release demo → Compile → Approve → Execute
```

`make seed` loads DuckDB fiction-retail tables and verifies ≥3 downstream assets from the in-process fixture graph. `make bootstrap` writes the committed release artifact under `examples/cases/case-release-demo-001/` and loads the SQLite case at **draft**.

## Workflow 2: Live GMS demo (video / Use of DataHub)

Point the adapter at a real GMS so Trust View and writeback use the context graph.

```bash
# 1) Official DataHub quickstart (see DATAHUB.md)
datahub docker quickstart    # GMS :8080, UI :9002

# 2) .env
# DATAHUB_MODE=gms
# DATAHUB_GMS_URL=http://localhost:8080

make emit-datahub   # fiction-retail assets + lineage + classification tags
make seed           # polls up to ~60s for search-index lag
make bootstrap
make api && make web
```

On camera: say **GraphQL reads + Rest.li writeback** — not MCP. Full GMS notes: [DATAHUB.md](./DATAHUB.md).

### What “live” proves

| Check | Expectation |
| ----- | ----------- |
| Compile | Trust View shows ≥3 downstream assets from GMS lineage |
| Execute | Sandbox validation green; no production delete |
| Writeback | Anchor `institutionalMemory` has public plan URL + checksum; read-after-write OK |
| Rematch | Same subject short-circuits to the completed case on this deployment |

## Workflow 3: CI / regression

```bash
make ci    # demo-env → seed → bootstrap → pytest
```

Or separately: `make test`. Fixture mode keeps CI offline. GMS adapter unit tests mock the network; they do not require a running quickstart.

Committed artifacts under `examples/cases/case-release-demo-001/` (`plan.json`, `case.md`, checksum) are the public evidence shape writeback points at once `RELEASE_PLAN_JSON_URL` is set to a raw GitHub (or other `http(s)`) URL.

## Workflow 4: Writeback as the handoff

Release-demo writeback is the durable bridge between this deployment and DataHub:

1. Bootstrap / compile produces a public `plan.json` (committed examples path or runtime path for local iteration).
2. Set `RELEASE_PLAN_JSON_URL` to an `http(s)` URL of that file (no `file://`).
3. In the UI, after validate: **Writeback** → Rest.li ingest + GraphQL/entitiesV2 read-after-write.
4. Open DataHub UI on the anchor dataset and confirm institutional memory shows case id, status, checksum, and URL — **never** the raw subject ID.

Rematch the same `DEMO_SUBJECT_ID` to demonstrate short-circuit: the next reviewer inherits the work instead of re-guessing deletes.

## Privacy rules that never change

| Rule | Where |
| ---- | ----- |
| Raw subject ID only in request bodies / local sandbox binds | API + DuckDB executor |
| Fingerprints never in responses or query strings | `HMAC` in SQLite only |
| Writeback payload = public URL + checksum + case metadata | Rest.li `institutionalMemory` |
| Writeback only for release demo case | Server-side `is_release_demo` from bootstrap |

## The adoption story in one paragraph

Day 1: run fixture mode and walk the Trust View. Day 2: stand up quickstart, emit, and record the live GMS demo. Day 3: keep `make ci` green and publish the sample `plan.json` URL for writeback. Every rematch proves the point: compiled evidence compounds into inherited work on this deployment.
