"use client";

import { useMemo, useState } from "react";
import { api } from "@/lib/api";

type PlanNode = {
  asset_urn: string;
  asset_type: string;
  action: string;
  owner?: string | null;
  confidence: number;
  path: string[];
  blockers: string[];
  evidence: string;
};

type PlanAction = {
  sequence: number;
  action_type: string;
  asset_urn: string;
  sql: string;
  validation_sql: string;
  rollback_note: string;
};

type PlanResponse = {
  case_id: string;
  status: string;
  anchor_asset_urn: string;
  graph_snapshot_id: string;
  nodes: PlanNode[];
  actions: PlanAction[];
  blockers: string[];
  confidence_summary: Record<string, number>;
  trust_view: Record<string, boolean | number>;
  artifact_paths: Record<string, string>;
};

export default function HomePage() {
  const [subjectId, setSubjectId] = useState("CUST-0042");
  const [requestType, setRequestType] = useState<"delete" | "anonymize">("delete");
  const [rationale, setRationale] = useState("Customer deletion request — demo");
  const [caseId, setCaseId] = useState<string | null>(null);
  const [status, setStatus] = useState<string>("");
  const [redacted, setRedacted] = useState("");
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [isReleaseDemo, setIsReleaseDemo] = useState(false);
  const [matchInfo, setMatchInfo] = useState<string | null>(null);
  const [execution, setExecution] = useState<unknown>(null);
  const [writeback, setWriteback] = useState<unknown>(null);
  const [approver, setApprover] = useState("demo-reviewer");
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const maskedPreview = useMemo(() => {
    if (subjectId.length <= 4) return "••••";
    return `${subjectId.slice(0, 4)}••${subjectId.slice(-2)}`;
  }, [subjectId]);

  async function createCase() {
    setBusy(true);
    setError(null);
    setPlan(null);
    setExecution(null);
    setWriteback(null);
    setMatchInfo(null);
    try {
      const body = await api<Record<string, string | boolean>>("/api/cases", {
        method: "POST",
        body: JSON.stringify({
          subject_id: subjectId,
          request_type: requestType,
          rationale,
        }),
      });
      setCaseId(String(body.case_id));
      setStatus(String(body.status));
      setRedacted(String(body.redacted_display_id));
      if (body.matched) {
        setMatchInfo(
          `Prior case matched (${body.match_kind}, ${body.match_status}). Inspecting — not auto-executing.`,
        );
        const detail = await api<Record<string, unknown>>(`/api/cases/${body.case_id}/detail`);
        setIsReleaseDemo(Boolean(detail.is_release_demo));
        if (detail.plan) {
          const p = detail.plan as { plan?: PlanResponse };
          // shape from server differs; refresh via plan if draft
        }
      } else {
        setIsReleaseDemo(false);
      }
      // Load release-demo flag
      const meta = await api<Record<string, unknown>>(`/api/cases/${body.case_id}`);
      setIsReleaseDemo(Boolean(meta.is_release_demo));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  async function compilePlan() {
    if (!caseId) return;
    setBusy(true);
    setError(null);
    try {
      const body = await api<PlanResponse>(`/api/cases/${caseId}/plan`, { method: "POST" });
      setPlan(body);
      setStatus(body.status);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Plan failed");
    } finally {
      setBusy(false);
    }
  }

  async function approve() {
    if (!caseId) return;
    setBusy(true);
    setError(null);
    try {
      const body = await api<{ status: string }>(`/api/cases/${caseId}/approve`, {
        method: "POST",
        body: JSON.stringify({
          approver,
          acknowledgement: ack,
          sandbox_only_acknowledged: ack,
        }),
      });
      setStatus(body.status);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approve failed");
    } finally {
      setBusy(false);
    }
  }

  async function execute() {
    if (!caseId) return;
    setBusy(true);
    setError(null);
    try {
      const body = await api<Record<string, unknown>>(`/api/cases/${caseId}/execute`, {
        method: "POST",
        body: JSON.stringify({ subject_id: subjectId }),
      });
      setExecution(body);
      setStatus(String(body.status));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Execute failed");
    } finally {
      setBusy(false);
    }
  }

  async function doWriteback() {
    if (!caseId) return;
    setBusy(true);
    setError(null);
    try {
      const body = await api<Record<string, unknown>>(`/api/cases/${caseId}/writeback`, {
        method: "POST",
      });
      setWriteback(body);
      setStatus(String(body.status));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Writeback failed");
    } finally {
      setBusy(false);
    }
  }

  async function openReleaseDemo() {
    setSubjectId("CUST-0042");
    setRequestType("delete");
    setBusy(true);
    setError(null);
    try {
      // Match or create — bootstrap leaves release case with same fingerprint
      const body = await api<Record<string, string | boolean>>("/api/cases", {
        method: "POST",
        body: JSON.stringify({ subject_id: "CUST-0042", request_type: "delete", rationale }),
      });
      setCaseId(String(body.case_id));
      setStatus(String(body.status));
      setRedacted(String(body.redacted_display_id));
      const meta = await api<Record<string, unknown>>(`/api/cases/${body.case_id}`);
      setIsReleaseDemo(Boolean(meta.is_release_demo));
      if (body.matched) {
        setMatchInfo(
          `Loaded ${body.match_kind} case ${body.case_id} (${body.match_status}).`,
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to open release demo");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Forget-Me Flow</h1>
      <p className="tagline">
        Compile the forget request. Don’t guess it. — A DataHub-grounded{" "}
        <strong>technical remediation planner</strong> (not a compliance certification tool).
      </p>

      <section className="panel">
        <h2>1. Case intake</h2>
        <p className="sandbox">Sandbox only — no production deletion.</p>
        <div className="row">
          <label>
            Subject ID
            <input value={subjectId} onChange={(e) => setSubjectId(e.target.value)} />
          </label>
          <label>
            Request type
            <select
              value={requestType}
              onChange={(e) => setRequestType(e.target.value as "delete" | "anonymize")}
            >
              <option value="delete">delete</option>
              <option value="anonymize">anonymize</option>
            </select>
          </label>
          <label style={{ flex: 1 }}>
            Rationale
            <input value={rationale} onChange={(e) => setRationale(e.target.value)} />
          </label>
        </div>
        <p>
          Masked preview: <span className="mono">{maskedPreview}</span> — ID is redacted in logs;
          matching uses a server-side fingerprint.
        </p>
        <div className="row">
          <button disabled={busy} onClick={createCase}>
            Create / match case
          </button>
          <button className="secondary" disabled={busy} onClick={openReleaseDemo}>
            Open release demo (CUST-0042)
          </button>
        </div>
        {caseId && (
          <p>
            Case <span className="mono">{caseId}</span>{" "}
            <span className="badge">{status}</span>{" "}
            {isReleaseDemo && <span className="badge ok">release demo</span>}{" "}
            <span className="mono">{redacted}</span>
          </p>
        )}
        {matchInfo && <p>{matchInfo}</p>}
      </section>

      <section className="panel">
        <h2>2. Impact + Trust View</h2>
        <button disabled={busy || !caseId} onClick={compilePlan}>
          Compile plan
        </button>
        {plan && (
          <>
            <ul className="trust">
              <li>
                <strong>✓</strong> Scope from DataHub lineage / tags / owners (not the LLM) —{" "}
                {String(plan.trust_view.downstream_count)} downstream assets
              </li>
              <li>
                <strong>✓</strong> Deterministic policy over classified nodes
              </li>
              <li>
                <strong>✓</strong> SQL parameterized with <span className="mono">$subject_id</span>
              </li>
              <li>
                <strong>✓</strong> Sandbox-only until you approve
              </li>
              <li>
                <strong>✓</strong> Missing owner / thin lineage → manual_review (no completeness claim)
              </li>
            </ul>
            <p>
              Anchor: <span className="mono">{plan.anchor_asset_urn}</span>
            </p>
            <table>
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Type</th>
                  <th>Action</th>
                  <th>Owner</th>
                  <th>Confidence</th>
                  <th>Blockers</th>
                </tr>
              </thead>
              <tbody>
                {plan.nodes.map((n) => (
                  <tr key={n.asset_urn}>
                    <td className="mono">{n.asset_urn}</td>
                    <td>{n.asset_type}</td>
                    <td>{n.action}</td>
                    <td>{n.owner || "—"}</td>
                    <td>{n.confidence}</td>
                    <td>{n.blockers.join(", ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>

      <section className="panel">
        <h2>3. Plan & artifacts</h2>
        {plan ? (
          <pre>{plan.actions.map((a) => `-- ${a.sequence} ${a.action_type}\n${a.sql}\n`).join("\n")}</pre>
        ) : (
          <p className="tagline">Compile a plan to view parameterized SQL.</p>
        )}
      </section>

      <section className="panel">
        <h2>4. Approval</h2>
        <p className="sandbox">Approve sandbox execution — never an ambiguous “Delete”.</p>
        <div className="row">
          <label>
            Approver
            <input value={approver} onChange={(e) => setApprover(e.target.value)} />
          </label>
          <label>
            <span>
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I
              acknowledge sandbox-only execution
            </span>
          </label>
          <button disabled={busy || !caseId || !ack} onClick={approve}>
            Approve sandbox execution
          </button>
        </div>
      </section>

      <section className="panel">
        <h2>5. Result + writeback</h2>
        <div className="row">
          <button disabled={busy || status !== "approved"} onClick={execute}>
            Execute in DuckDB sandbox
          </button>
          <button
            className="secondary"
            disabled={busy || !isReleaseDemo || (status !== "validated" && status !== "writeback_failed")}
            onClick={doWriteback}
          >
            Writeback to DataHub (release demo only)
          </button>
        </div>
        {execution != null && <pre>{JSON.stringify(execution, null, 2)}</pre>}
        {writeback != null && <pre>{JSON.stringify(writeback, null, 2)}</pre>}
      </section>

      {error && <p className="error">{error}</p>}
    </main>
  );
}
