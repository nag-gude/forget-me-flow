# DataHub connectivity

Forget-Me Flow reads lineage, owners, tags, and schema from a real DataHub GMS when
`DATAHUB_MODE=gms`. Offline demos and CI stay on `DATAHUB_MODE=fixture`.

**Honest claim for demos / Devpost:** we use DataHub’s context graph via **GMS
GraphQL** (lineage, owners, tags, schema) and **Rest.li** writeback
(`institutionalMemory`). We do **not** call the MCP Server or Agent Context Kit.
(`DATAHUB_MODE=mcp` is only a backward-compatible alias for the same GMS client.)

## Instance options

| Option | When to use |
| ------ | ----------- |
| **Self-host quickstart** | Default for local judge demos — full control, no cloud account |
| **Hackathon / Acryl sandbox** | If organizers give you a GMS URL + token — set `DATAHUB_GMS_URL` / `DATAHUB_TOKEN` |
| **Fixture mode** | CI, airplane mode, first-pass UI work |

There is no hackathon-provided sandbox wired into this repo by default. Assume
self-host unless you receive credentials.

## Self-host (official quickstart)

DataHub’s stack (GMS + search + UI) is larger than a single container. Use the
[official quickstart](https://docs.datahub.com/docs/quickstart):

```bash
# Prefer Python 3.11–3.13 for the CLI (acryl-datahub wheels; 3.14 may fail)
python3.13 -m venv ~/datahub-cli-venv
~/datahub-cli-venv/bin/pip install -U acryl-datahub
~/datahub-cli-venv/bin/datahub docker quickstart

# GMS GraphQL/REST: http://localhost:8080
# DataHub UI:       http://localhost:9002
```

Wait until `datahub docker check` (or the UI) reports healthy.

## Emit enrichment metadata

```bash
# In this repo
cp -n .env.example .env
# Edit .env:
#   DATAHUB_MODE=gms
#   DATAHUB_GMS_URL=http://localhost:8080

make emit-datahub   # writes fiction-retail assets + lineage into GMS
make seed           # DuckDB sandbox + verifies ≥3 downstream via the live adapter
```

Tags of the form `forget-me-flow:type:*` and `forget-me-flow:table:*` teach the
planner how to classify assets and map them onto local DuckDB tables.

### Asset-type classification (judge Q&A)

The demo graph is **self-classified**: `make emit-datahub` stamps
`forget-me-flow:type:*` / `forget-me-flow:table:*` tags; the adapter reads those
first, then falls back to name heuristics (`order`, `stats`, `feature`, …).

If asked “would this classify *our* warehouse?” — accurate answer: **not without
either adopting that tagging convention or plugging in a real classifier**.
Lineage/owners/tags from DataHub are general; action-type mapping is demo-scoped.

`make seed` under `DATAHUB_MODE=gms` **polls up to ~60s** for ≥3 downstream
assets so a fresh quickstart’s search index lag does not flake bootstrap mid-take.

## What the adapter uses

| Concern | Mechanism |
| ------- | --------- |
| Read lineage / owners / tags / schema | GMS GraphQL (`searchAcrossLineage`, `entity`) |
| Write case evidence | Rest.li `ingestProposal` → `institutionalMemory` on the anchor (public `plan.json` URL + checksum; **no raw subject id**) |
| Read-after-write | GraphQL / entitiesV2 institutional memory |

## docker-compose note

`docker-compose.yml` runs the Forget-Me Flow API only. It does **not** embed the
full DataHub quickstart (MySQL, Elasticsearch, Kafka, GMS, frontend). Point
`DATAHUB_GMS_URL` at quickstart or a remote GMS.
