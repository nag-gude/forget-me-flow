# Forget-Me Flow — pitch

*Narrative for the Devpost page and demo video. Keep claims honest: GraphQL + Rest.li against DataHub GMS — not MCP.*

## The one-liner

A customer asks to be forgotten. Forget-Me Flow compiles a DataHub-grounded remediation plan you can review, approve, and sandbox — then stamps public evidence so the next agent on this deployment doesn’t start from zero.

## The problem

Identity is scattered across tables, aggregates, BI extracts, and ML features. Catalogs show assets; they do not hand you an ordered delete/anonymize plan with parameterized SQL and an explicit human gate. Guessing deletes breaks production. Spreadsheets and tribal knowledge don’t scale, and the next reviewer inherits nothing durable.

## The idea

Forget-Me Flow is a **technical remediation planner**, not a chatbot and not an autonomous eraser:

1. **Intake** a subject (masked in the UI); match via server-side HMAC fingerprint.
2. **Compile** against DataHub lineage, owners, tags, and schema.
3. **Show Trust View** — impact nodes, confidence, blockers — so reviewers see scope from the context graph.
4. **Require approve**, then run allow-listed DuckDB SQL with `$subject_id` binds in a local sandbox only.
5. **Write back** (release demo) a public `plan.json` URL + checksum onto the anchor asset via Rest.li `institutionalMemory`, verified with read-after-write.
6. **Short-circuit** on rematch so completed work is inherited on this deployment.

One customer ID in. A complete, reviewable remediation plan out — stamped into DataHub without ever writing the raw subject ID.

## What you see in the demo

Open the release demo case. Compile against live GMS. Trust View lights up with downstream orders, aggregates, features, and BI. Approve sandbox execution; validation turns green — no production delete. Writeback stamps the public plan URL. Resubmit the same subject and short-circuit to the completed case.

## Why it fits the DataHub track

- **Use of DataHub.** Real GMS GraphQL for lineage/owners/tags/schema; Rest.li for institutional memory writeback. Honest about what is *not* used (no MCP client in this build).
- **Technical execution.** Deterministic planner, SQLGlot-checked codegen, approval gate (409 without approve), sandbox confinement, HMAC privacy boundary.
- **Real-world usefulness.** Turns a vague “forget me” into an engineering artifact other agents and humans can inherit.
- **Submission quality.** Apache-2.0, clear setup, committed sample outputs, under-3-minute demo video.

## Architecture visuals

Committed diagrams for Devpost / video slides (same files as the README):

- [`assets/System Context.png`](../assets/System%20Context.png)
- [`assets/Component View.png`](../assets/Component%20View.png)
- [`assets/Architecture.png`](../assets/Architecture.png)

Walkthrough: [ARCHITECTURE.md](./ARCHITECTURE.md).

## Built with

Next.js trust UI · FastAPI case lifecycle · DataHub GMS (GraphQL + Rest.li) · DuckDB sandbox · SQLite HMAC registry · SQLGlot

## The tagline

Compile the forget request. Don’t guess it.
