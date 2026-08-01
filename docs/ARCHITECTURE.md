# Architecture

Forget-Me Flow is a **technical remediation planner**: DataHub supplies the context graph; the product compiles an ordered, reviewable plan; a human approves; execution stays in a local DuckDB sandbox; release-demo writeback stamps public evidence onto the anchor asset.

This is not an autonomous production eraser and does not call the DataHub MCP Server / Agent Context Kit. Live mode uses **GMS GraphQL** (reads) and **Rest.li** (writeback).

Related docs: [PITCH](./PITCH.md) · [WORKFLOWS](./WORKFLOWS.md) · [DEPLOYMENT](./DEPLOYMENT.md) · [DATAHUB](./DATAHUB.md)

## Diagram index (`assets/`)

Source PNGs (also embedded below and in the [README](../README.md)):

| View | Path |
| ---- | ---- |
| System context | [`../assets/System Context.png`](../assets/System%20Context.png) |
| Component view | [`../assets/Component View.png`](../assets/Component%20View.png) |
| End-to-end architecture | [`../assets/Architecture.png`](../assets/Architecture.png) |

---

## System context

![System context](../assets/System%20Context.png)

*Source: [`assets/System Context.png`](../assets/System%20Context.png)*

Remediation reviewer → Next.js UI → FastAPI. Private state (SQLite HMAC registry, DuckDB sandbox, `runtime/cases/`) stays local. Public evidence is committed `examples/cases/` plus DataHub GMS (GraphQL reads / Rest.li writeback of public URL + checksum only).

---

## Component view

![Component view](../assets/Component%20View.png)

*Source: [`assets/Component View.png`](../assets/Component%20View.png)*

| Layer | Responsibility |
| ----- | -------------- |
| UI | Create/match, compile, trust view, approve, execute, writeback |
| CaseService | Status machine, match key, approval gate, release-demo writeback gate |
| Planner | DataHub-discovered assets → ordered actions + blockers |
| Codegen | Parameterized DuckDB SQL validated with SQLGlot |
| Sandbox | Execute only after approve; `DEMO_SANDBOX` + local path confinement |
| Adapter | `fixture` for CI; `gms` for live demo (GraphQL read, Rest.li write) |

---

## End-to-end architecture

![Architecture](../assets/Architecture.png)

*Source: [`assets/Architecture.png`](../assets/Architecture.png)*

UI → FastAPI case lifecycle → DataHub adapter (fixture \| GMS) → deterministic planner + SQLGlot codegen → DuckDB sandbox → CaseMetadataWriter (release demo only). Private deployment state is never committed; DataHub holds human-visible evidence without raw subject IDs.

---

## Case lifecycle

```mermaid
stateDiagram-v2
  [*] --> draft: create / bootstrap / recompute
  draft --> planning: POST …/plan
  planning --> awaiting_approval: plan + runtime artifacts
  planning --> planning_failed: planner/codegen error
  planning_failed --> planning: retry plan
  awaiting_approval --> approved: POST …/approve
  awaiting_approval --> draft: reject / recompute path
  approved --> validated: POST …/execute OK
  approved --> failed: execute error
  validated --> completed: writeback OK\n(release demo only)
  validated --> writeback_failed: writeback error
  completed --> [*]
```

```mermaid
sequenceDiagram
  actor R as Reviewer
  participant UI as Next.js
  participant API as CaseService
  participant DH as DataHub adapter
  participant DB as SQLite
  participant SB as DuckDB sandbox

  R->>UI: Open subject (masked in UI)
  UI->>API: POST /api/cases {subject_id}
  API->>API: HMAC fingerprint (never returned)
  API->>DB: match fingerprint + request_type + fixture_env
  alt prior case match
    API-->>UI: existing case (current/stale vs graph snapshot)
  else new case
    API->>DB: insert draft
  end

  R->>UI: Compile plan
  UI->>API: POST …/plan
  API->>DH: load_context()
  DH-->>API: lineage graph (≥3 downstream)
  API->>API: planner → codegen → runtime artifacts
  API->>DB: awaiting_approval
  API-->>UI: plan + trust view

  R->>UI: Approve sandbox
  UI->>API: POST …/approve
  API->>DB: ApprovalRecord → approved

  R->>UI: Execute
  UI->>API: POST …/execute {subject_id}
  API->>SB: bind $subject_id · run allow-listed SQL
  SB-->>API: row counts / validation
  API->>DB: validated

  opt release demo only
    R->>UI: Writeback
    UI->>API: POST …/writeback
    API->>DH: institutionalMemory(public URL, checksum)
    DH-->>API: read-after-write OK
    API->>DB: completed
  end
```

---

## Privacy boundary

```mermaid
flowchart LR
  subgraph NeverLeave["Never leave the deployment"]
    Raw["Raw subject_id<br/>(request body only)"]
    FP["HMAC fingerprint<br/>SQLite only"]
    RuntimeArt["runtime/cases/*"]
    LocalPaths["Local filesystem paths"]
  end

  subgraph MaySurface["May surface externally"]
    PubPlan["Committed examples/.../plan.json<br/>public GitHub URL"]
    Mem["DataHub institutionalMemory<br/>case_id · status · checksum · URL"]
    Graph["DataHub lineage / owners / tags<br/>(catalog metadata, no subject id)"]
  end

  Raw -.->|HMAC| FP
  PubPlan --> Mem
```

| Rule | Enforcement |
| ---- | ----------- |
| No raw subject ID in DataHub, commits, or logs | Writeback payload + artifact writers + redacting exception handlers |
| No fingerprint in query strings or API responses | Server-side HMAC on `POST /api/cases` only |
| Sandbox SQL uses `$subject_id` bind params | Codegen + DuckDB executor |
| Writeback only for release demo | `is_release_demo` set server-side by bootstrap — never from client |
| Public artifact URL must be `http(s)` | Reject `file://` and local paths |

---

## Artifact split

| Path | Lifecycle | Role |
| ---- | --------- | ---- |
| `examples/cases/case-release-demo-001/` | Committed | Deterministic release artifact; public URL for writeback |
| `runtime/cases/<case_id>/` | Git-ignored | Live compile output (`plan.json`, `case.md`, `actions.sql`, `plan.sha256`) |
| `data/cases.db` | Local | HMAC match registry + case status |
| `data/sandbox.duckdb` | Local | Seeded fiction-retail sandbox |

---

## Modes

| `DATAHUB_MODE` | Behavior |
| -------------- | -------- |
| `fixture` (default) | In-process enrichment graph; CI / offline |
| `gms` | Live DataHub GMS — **use for video / judge demo** |
| `mcp` / `datahub` | Legacy aliases → same GMS GraphQL + Rest.li client (no MCP process) |

See [DATAHUB.md](./DATAHUB.md) for quickstart, emit, and search-index polling during `make seed`.
