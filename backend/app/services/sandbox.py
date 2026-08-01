from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from app.config import Settings


ALLOWED_PREFIXES = ("DELETE FROM", "UPDATE ", "INSERT INTO", "SELECT ", "--")


class SandboxExecutor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.db_path = Path(settings.duckdb_path).resolve()
        demo_root = Path(settings.duckdb_path).resolve().parent.parent
        self.allowed_root = demo_root.resolve()

    def _guard(self) -> None:
        if not self.settings.demo_sandbox:
            raise PermissionError("DEMO_SANDBOX must be true to execute")
        if not str(self.db_path).startswith(str(self.allowed_root)):
            raise PermissionError("DuckDB path outside approved demo directory")
        if not self.db_path.exists():
            raise FileNotFoundError(f"Sandbox database missing: {self.db_path}")

    def execute_plan(
        self, actions: list[dict[str, Any]], subject_id: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        self._guard()
        # Bind subject only at runtime — never write into committed SQL files
        params = {"subject_id": subject_id}
        outcomes: list[dict[str, Any]] = []
        con = duckdb.connect(str(self.db_path))
        try:
            for action in actions:
                if action["action_type"] == "manual_review":
                    outcomes.append(
                        {
                            "sequence": action["sequence"],
                            "status": "skipped_manual_review",
                            "asset_urn": action["asset_urn"],
                        }
                    )
                    continue
                def _run(statement: str):
                    # DuckDB errors if named params are supplied but unused
                    bind = params if "$subject_id" in statement else None
                    if bind is None:
                        return con.execute(statement)
                    return con.execute(statement, bind)

                sql = action["sql"]
                for stmt in sql.split(";"):
                    s = stmt.strip()
                    if not s or s.startswith("--"):
                        continue
                    if not any(s.upper().startswith(p.upper()) for p in ("DELETE", "UPDATE", "INSERT", "SELECT")):
                        raise PermissionError(f"Disallowed SQL form: {s[:80]}")
                    _run(s)
                # validation
                val = action["validation_sql"]
                remaining = None
                for stmt in val.split(";"):
                    s = stmt.strip()
                    if not s or s.startswith("--"):
                        continue
                    cur = _run(s)
                    row = cur.fetchone()
                    remaining = row[0] if row else None
                ok = True
                if action["action_type"] in ("delete_row", "anonymize_field", "regenerate_derivative"):
                    ok = remaining == 0
                elif action["action_type"] == "invalidate_extract":
                    ok = (remaining or 0) >= 1
                outcomes.append(
                    {
                        "sequence": action["sequence"],
                        "status": "validated" if ok else "failed",
                        "asset_urn": action["asset_urn"],
                        "validation_metric": remaining,
                    }
                )
                if not ok:
                    return outcomes, {"passed": False, "failed_sequence": action["sequence"]}
            return outcomes, {"passed": True, "failed_sequence": None}
        finally:
            con.close()
