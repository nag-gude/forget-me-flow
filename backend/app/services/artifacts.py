from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.privacy import sha256_bytes


def write_case_artifacts(
    root: Path,
    case_id: str,
    plan_doc: dict[str, Any],
    case_md: str,
) -> dict[str, str]:
    case_dir = root / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    plan_path = case_dir / "plan.json"
    # Deterministic JSON: sorted keys, no timestamps inside plan_doc
    plan_bytes = json.dumps(plan_doc, indent=2, sort_keys=True).encode("utf-8")
    plan_path.write_bytes(plan_bytes)
    md_path = case_dir / "case.md"
    md_path.write_text(case_md, encoding="utf-8")
    sql_path = case_dir / "actions.sql"
    sql_chunks = []
    for a in plan_doc.get("actions", []):
        sql_chunks.append(f"-- sequence {a['sequence']} {a['action_type']}\n{a['sql']}\n")
    sql_path.write_text("\n".join(sql_chunks), encoding="utf-8")
    checksum = sha256_bytes(plan_bytes)
    (case_dir / "plan.sha256").write_text(checksum + "\n", encoding="utf-8")
    return {
        "plan_json": str(plan_path),
        "case_md": str(md_path),
        "actions_sql": str(sql_path),
        "checksum": checksum,
    }


def render_case_md(case_id: str, redacted_id: str, plan_doc: dict[str, Any]) -> str:
    lines = [
        f"# Deletion case `{case_id}`",
        "",
        f"- Subject (redacted): `{redacted_id}`",
        f"- Request: `{plan_doc.get('request_type')}`",
        f"- Anchor: `{plan_doc.get('anchor_asset_urn')}`",
        f"- Graph snapshot: `{plan_doc.get('graph_snapshot_id')}`",
        "",
        "## Impact nodes",
        "",
    ]
    for n in plan_doc.get("nodes", []):
        lines.append(
            f"- **{n['asset_urn']}** — `{n['action']}` (owner={n.get('owner')}, "
            f"confidence={n.get('confidence')}, blockers={n.get('blockers')})"
        )
    lines.extend(["", "## Notes", "", "SQL uses DuckDB `$subject_id` parameters. Raw subject IDs are never committed.", ""])
    return "\n".join(lines)
