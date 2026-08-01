# Forget-Me Flow

> **Compile the forget request. Don’t guess it.**
>
> Forget-Me Flow is a DataHub-grounded **technical remediation planner**. One subject ID in; a reviewable, ordered delete/anonymize plan out — grounded in live lineage, owners, and tags — with sandbox-gated SQL and release-demo writeback so the next reviewer on this deployment inherits the work.

This is **not** a compliance certification product, legal determination tool, catalog chatbot, or autonomous production eraser.

Built for [Build with DataHub: The Agent Hackathon](https://datahub.devpost.com/). Apache-2.0.

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](./LICENSE)

---

## The problem

Every team that stores customer data shares one unsolved engineering problem: **a “forget me” request lands, and nobody has a trustworthy map of what to touch.**

* Identity sits across tables, aggregates, BI extracts, and ML features.
* Catalogs show assets; they do not compile an ordered remediation plan with SQL you can review.
* Guessing deletes is how you break production — or leave residues that the next agent rediscovers from zero.

Today this is handled with spreadsheets, tribal knowledge, and one-off scripts. It’s slow, incomplete, and invisible to the next on-call reviewer.

## The product

Forget-Me Flow closes that gap with a **human-gated compile loop** grounded in DataHub’s context graph:

```text
 intake ─▶ match ─▶ compile ─▶ trust view ─▶ approve ─▶ sandbox execute
                                                              │
                         short-circuit ◀─ writeback ◀─────────┘
```

| Stage | What happens |
| ----- | ------------ |
| **Intake** | Reviewer opens a subject (masked in the UI). Matching uses a server-side HMAC fingerprint — never returned to the client. |
| **Match** | Same fingerprint + request type + fixture/env finds a prior case on this deployment (current or stale vs graph snapshot). |
| **Compile** | Adapter loads lineage, owners, tags, and schema (≥3 downstream). Deterministic planner + SQLGlot-checked DuckDB SQL with `$subject_id` binds. |
| **Trust view** | Impact graph, confidence, blockers — scope from DataHub, not an LLM inventing deletes. Thin signals route to manual review. |
| **Approve** | Explicit sandbox approval. Execute without approve → HTTP 409. |
| **Execute** | Allow-listed SQL runs only in local DuckDB (`DEMO_SANDBOX` + path confinement). No production delete. |
| **Writeback** | Release demo only: stamp public `plan.json` URL + checksum onto the anchor via Rest.li `institutionalMemory`, verified with read-after-write. |
| **Short-circuit** | Resubmit the same subject — inherit the completed case instead of starting from zero. |

**Honest DataHub claim:** live mode uses **GMS GraphQL** (reads) and **Rest.li** (writeback). There is **no** MCP client / Agent Context Kit in this repo.

## Architecture at a glance

Diagram PNGs live in [`assets/`](./assets/). Full walkthrough (lifecycle, privacy boundary, modes): [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md).

| Diagram | File |
| ------- | ---- |
| System context | [`assets/System Context.png`](./assets/System%20Context.png) |
| Component view | [`assets/Component View.png`](./assets/Component%20View.png) |
| End-to-end architecture | [`assets/Architecture.png`](./assets/Architecture.png) |

### System context

![System context](./assets/System%20Context.png)

Remediation reviewer → Next.js UI → FastAPI. Private state (SQLite HMAC registry, DuckDB sandbox, `runtime/cases/`) stays local. Public evidence is committed `examples/cases/` plus DataHub GMS (GraphQL reads / Rest.li writeback of public URL + checksum only).

### Component view

![Component view](./assets/Component%20View.png)

### End-to-end architecture

![Architecture](./assets/Architecture.png)

```text
UI (Next.js)
  → FastAPI case lifecycle
  → DataHub adapter (fixture | GMS GraphQL + Rest.li writeback)
  → Deterministic planner + SQLGlot-checked codegen
  → DuckDB sandbox executor ($subject_id)
  → CaseMetadataWriter (release demo only; read-after-write)
SQLite = private HMAC case registry
DataHub = human-visible evidence on anchor asset (no raw subject id)
```

## See it work

```bash
# Prerequisites: Python 3.11+, Node 20+, Docker (for DataHub quickstart)
cp .env.example .env
cp .demo.local.env.example .demo.local.env   # DEMO_SUBJECT_ID=CUST-0042 (git-ignored)

python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

make seed          # DuckDB + verify ≥3 downstream assets (fixture by default)
make bootstrap     # examples/.../plan.json + SQLite release case at draft

# Terminal A
make api           # http://localhost:8000

# Terminal B
cd web && npm install && npm run dev
# open http://localhost:3000
```

In the UI: **Open release demo (CUST-0042)** → **Compile plan** → trust view + impact graph → **Approve sandbox execution** → **Execute** → **Writeback** (release demo only) → create/match the same subject again to see short-circuit.

### Live DataHub (criterion: Use of DataHub)

Default `DATAHUB_MODE=fixture` is for offline/CI. **Record the video / live demo with `DATAHUB_MODE=gms`** so judges see a real context graph.

1. Start DataHub: `datahub docker quickstart` — details in [docs/DATAHUB.md](./docs/DATAHUB.md)
2. Set `DATAHUB_MODE=gms` and `DATAHUB_GMS_URL=http://localhost:8080` in `.env`
3. `make emit-datahub` then `make seed` — `seed` polls up to ~60s for search-index lag
4. On camera / Devpost: GraphQL + Rest.li writeback — not MCP

**Demo video:** sibling kit [`../demo-voice-studio`](../demo-voice-studio) → `make demo-fmf`. See [docs/DEMO_VIDEO.md](./docs/DEMO_VIDEO.md). Packaged copy (if present): [`demo/forget-me-flow-demo.mp4`](./demo/forget-me-flow-demo.mp4).

**Next.js:** `16.2.11` (pinned in `web/package.json`).

## Three ways to use it

Forget-Me Flow isn’t only a demo click-path — it’s a compile loop you can run offline, against live GMS, or from CI.

### 1. Offline judge path (fixture)

No DataHub process required. `DATAHUB_MODE=fixture` loads the fiction-retail enrichment graph in-process. Use this for airplane mode, UI work, and `make ci`.

### 2. Live GMS demo (video / Use of DataHub)

Point at a quickstart or remote GMS, emit the demo graph, compile against real lineage, and stamp institutional memory on the anchor. Step-by-step: [docs/WORKFLOWS.md](./docs/WORKFLOWS.md) and [docs/DATAHUB.md](./docs/DATAHUB.md).

### 3. CI / regression

```bash
make ci    # demo-env → seed → bootstrap → pytest
```

Tests cover API gates, sandbox confinement, and GMS adapter behavior (mocked where needed). Committed sample outputs live under `examples/cases/case-release-demo-001/`.

## Built with

* **UI** — Next.js 16 trust flow (intake → plan → approve → execute → writeback)
* **API** — FastAPI case lifecycle + approval gate
* **Context graph** — DataHub GMS GraphQL (lineage / owners / tags / schema) + Rest.li `institutionalMemory`
* **Planner / codegen** — Deterministic Python planner + SQLGlot-validated DuckDB SQL
* **Sandbox** — Local DuckDB only (`DEMO_SANDBOX` + path confinement)
* **Private registry** — SQLite HMAC fingerprints (never returned to the client)

## How the codebase is organized

```text
Forget-Me Flow/
├── web/                      # Next.js trust UI
├── backend/app/
│   ├── api/                  # FastAPI routes + schemas
│   ├── adapters/             # fixture | gms (GraphQL + Rest.li)
│   ├── services/             # cases, planner, codegen, sandbox, privacy, artifacts
│   ├── db/                   # SQLite case registry
│   └── main.py
├── scripts/                  # seed, emit-datahub, bootstrap release demo
├── examples/cases/           # committed public plan.json (writeback URL target)
├── runtime/cases/            # git-ignored live compile output
├── assets/                   # System Context.png · Component View.png · Architecture.png
├── docs/                     # pitch, workflows, deployment, architecture, DataHub
└── demo/                     # packaged demo MP4 (optional)
```

## Documentation

| Doc | Purpose |
| --- | ------- |
| [docs/PITCH.md](./docs/PITCH.md) | Narrative pitch — Devpost page and demo video |
| [docs/WORKFLOWS.md](./docs/WORKFLOWS.md) | How to use it: fixture, live GMS, CI, writeback evidence |
| [docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md) | Local + Docker API deploy; DataHub quickstart wiring |
| [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) | System / component / e2e diagrams (`assets/*.png`), lifecycle, privacy |
| [docs/DATAHUB.md](./docs/DATAHUB.md) | GMS quickstart, emit, search lag, honest MCP stance |
| [docs/DEMO_VIDEO.md](./docs/DEMO_VIDEO.md) | Demo MP4 generation via sibling voice studio |

## Commands

| Command | Purpose |
| ------- | ------- |
| `make seed` | Seed DuckDB + verify enrichment graph (≥3 downstream) |
| `make emit-datahub` | Emit fiction-retail assets + lineage into a live GMS |
| `make bootstrap` | Generate committed `examples/cases/<id>/plan.json`, load release case at **draft** |
| `make api` | Run API on :8000 |
| `make web` | Run UI on :3000 |
| `make test` | Pytest |
| `make ci` | seed → bootstrap → test |

## Privacy notes

- Raw subject IDs are never written to DataHub, committed artifacts, or API fingerprint fields.
- Matching uses `HMAC(subject_id, CASE_FINGERPRINT_SECRET)` in local SQLite only.
- `.demo.local.env` is git-ignored; use it for `DEMO_SUBJECT_ID`.
- Exception handlers redact subject-shaped strings from client error bodies.

## Status

**Vertical slice verified end-to-end:** fixture and live GMS modes, Trust View impact graph (≥3 downstream), sandbox approve/execute gate, release-demo writeback with read-after-write, and short-circuit on rematch. Sample outputs committed under `examples/cases/case-release-demo-001/`. Demo video under 3:00 via the sibling voice studio.

## Disclaimer

Forget-Me Flow accelerates and evidences **engineering** remediation planning. It does not determine whether a deletion request is legally valid, complete, or exempt from retention obligations.

## License

Apache License 2.0 — see [LICENSE](./LICENSE).
