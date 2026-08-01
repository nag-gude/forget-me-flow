from __future__ import annotations

from typing import Any

import sqlglot
from sqlglot import exp

from app.db.models import ActionType


def _parse_duckdb(sql: str) -> None:
    sqlglot.parse_one(sql, read="duckdb")


def generate_actions(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Emit DuckDB SQL using $subject_id named parameters (never literal subject ids)."""
    field = plan.get("identifier_field", "customer_id")
    actions: list[dict[str, Any]] = []
    seq = 1
    for node in plan["nodes"]:
        table = node.get("table_name") or "unknown_table"
        action = node["action"]
        urn = node["asset_urn"]

        if action == ActionType.manual_review.value:
            sql = f"-- MANUAL REVIEW REQUIRED for {table}\nSELECT 1 WHERE 1=0;"
            validation_sql = "SELECT 1 AS manual_review_pending;"
            rollback = "No automated rollback; resolve blocker then recompute."
        elif action == ActionType.delete_row.value:
            sql = f"DELETE FROM {table} WHERE {field} = $subject_id;"
            validation_sql = (
                f"SELECT COUNT(*) AS remaining FROM {table} WHERE {field} = $subject_id;"
            )
            rollback = f"Restore {table} from disposable fixture snapshot."
        elif action == ActionType.anonymize_field.value:
            sql = (
                f"UPDATE {table} SET {field} = 'REDACTED_' || substr(md5(CAST($subject_id AS VARCHAR)), 1, 8) "
                f"WHERE {field} = $subject_id;"
            )
            validation_sql = (
                f"SELECT COUNT(*) AS remaining FROM {table} WHERE {field} = $subject_id;"
            )
            rollback = f"Restore {table} from disposable fixture snapshot."
        elif action == ActionType.regenerate_derivative.value:
            # Rebuild aggregate excluding subject after upstream deletes
            sql = (
                f"DELETE FROM {table} WHERE {field} = $subject_id;\n"
                f"-- regenerate remaining rollups from upstream sources as needed"
            )
            validation_sql = (
                f"SELECT COUNT(*) AS remaining FROM {table} WHERE {field} = $subject_id;"
            )
            rollback = f"Restore {table} from disposable fixture snapshot."
        elif action == ActionType.invalidate_extract.value:
            sql = (
                "INSERT INTO bi_extract_state(dashboard_key, status, note) "
                "VALUES ('customer_ltv_overview', 'invalidated', "
                "'Subject remediation — local fixture flag only');"
            )
            validation_sql = (
                "SELECT COUNT(*) AS flagged FROM bi_extract_state "
                "WHERE dashboard_key = 'customer_ltv_overview' AND status = 'invalidated';"
            )
            rollback = "Delete local bi_extract_state flag row."
        else:
            sql = f"-- unsupported action {action}\nSELECT 1 WHERE 1=0;"
            validation_sql = "SELECT 1;"
            rollback = "n/a"

        # Validate parameter style: must not use :subject_id
        if ":subject_id" in sql or ":subject_id" in validation_sql:
            raise ValueError("Colon-style :subject_id is not valid DuckDB syntax")
        for stmt in sql.split(";"):
            s = stmt.strip()
            if s and not s.startswith("--"):
                _parse_duckdb(s)
        for stmt in validation_sql.split(";"):
            s = stmt.strip()
            if s and not s.startswith("--"):
                _parse_duckdb(s)

        actions.append(
            {
                "sequence": seq,
                "action_type": action,
                "asset_urn": urn,
                "sql": sql.strip() + ("" if sql.strip().endswith(";") else ";"),
                "validation_sql": validation_sql.strip().rstrip(";") + ";",
                "rollback_note": rollback,
                "status": "pending",
                "table_name": table,
            }
        )
        seq += 1
    return actions


def deterministic_plan_json(case_id: str, request_type: str, plan: dict[str, Any], actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Checksum-friendly plan.json — no timestamps or hostnames."""
    return {
        "case_id": case_id,
        "request_type": request_type,
        "graph_snapshot_id": plan["graph_snapshot_id"],
        "anchor_asset_urn": plan["anchor_asset_urn"],
        "identifier_field": plan["identifier_field"],
        "nodes": [
            {
                "asset_urn": n["asset_urn"],
                "asset_type": n["asset_type"],
                "action": n["action"],
                "owner": n["owner"],
                "confidence": n["confidence"],
                "path": n["path"],
                "blockers": n["blockers"],
                "evidence": n["evidence"],
            }
            for n in plan["nodes"]
        ],
        "actions": [
            {
                "sequence": a["sequence"],
                "action_type": a["action_type"],
                "asset_urn": a["asset_urn"],
                "sql": a["sql"],
                "validation_sql": a["validation_sql"],
                "rollback_note": a["rollback_note"],
            }
            for a in actions
        ],
        "confidence_summary": plan["confidence_summary"],
        "blockers": plan["blockers"],
    }
