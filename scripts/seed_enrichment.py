#!/usr/bin/env python3
"""Seed DuckDB sandbox + verify enrichment graph has ≥3 downstream assets."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import duckdb

from app.adapters.factory import get_adapter
from app.config import get_settings

# Live GMS search indexes often lag briefly after emit; poll before failing a take.
GMS_VERIFY_TIMEOUT_S = 60.0
GMS_VERIFY_INTERVAL_S = 3.0
MIN_DOWNSTREAM = 3


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customer (
  customer_id VARCHAR PRIMARY KEY,
  email VARCHAR,
  full_name VARCHAR,
  created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orders (
  order_id VARCHAR PRIMARY KEY,
  customer_id VARCHAR,
  amount DOUBLE,
  ordered_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS customer_order_stats (
  customer_id VARCHAR PRIMARY KEY,
  order_count INTEGER,
  lifetime_value DOUBLE
);
CREATE TABLE IF NOT EXISTS ml_customer_features (
  customer_id VARCHAR PRIMARY KEY,
  feature_vector VARCHAR
);
CREATE TABLE IF NOT EXISTS bi_extract_state (
  dashboard_key VARCHAR,
  status VARCHAR,
  note VARCHAR
);
"""


def seed() -> None:
    settings = get_settings()
    settings.ensure_dirs()
    subject = settings.demo_subject_id
    path = settings.duckdb_path
    if path.exists():
        path.unlink()

    con = duckdb.connect(str(path))
    try:
        con.execute(SCHEMA_SQL)
        con.execute(
            "INSERT INTO customer VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
            [subject, "demo@example.com", "Demo Customer"],
        )
        con.execute(
            "INSERT INTO customer VALUES ('CUST-0001', 'other@example.com', 'Other', CURRENT_TIMESTAMP)"
        )
        con.execute(
            "INSERT INTO orders VALUES ('ORD-1', ?, 42.0, CURRENT_TIMESTAMP)",
            [subject],
        )
        con.execute(
            "INSERT INTO orders VALUES ('ORD-2', 'CUST-0001', 10.0, CURRENT_TIMESTAMP)"
        )
        con.execute(
            "INSERT INTO customer_order_stats VALUES (?, 1, 42.0)",
            [subject],
        )
        con.execute(
            "INSERT INTO customer_order_stats VALUES ('CUST-0001', 1, 10.0)"
        )
        con.execute(
            "INSERT INTO ml_customer_features VALUES (?, 'v1')",
            [subject],
        )
        con.execute("DELETE FROM bi_extract_state")
    finally:
        con.close()

    adapter = get_adapter(settings)
    mode = (settings.datahub_mode or "fixture").strip().lower()
    poll = mode not in ("fixture", "")
    deadline = time.monotonic() + GMS_VERIFY_TIMEOUT_S
    attempt = 0
    graph = None
    downstream: list = []

    while True:
        attempt += 1
        try:
            graph = adapter.load_context()
            downstream = [a for a in graph.assets if a.urn != graph.anchor_urn]
        except Exception as exc:
            if not poll or time.monotonic() >= deadline:
                print(f"ERROR: DataHub context load failed: {exc}", file=sys.stderr)
                sys.exit(1)
            print(
                f"Waiting for DataHub ({mode}) after load error "
                f"(attempt {attempt}): {exc}",
                file=sys.stderr,
            )
            time.sleep(GMS_VERIFY_INTERVAL_S)
            continue

        if len(downstream) >= MIN_DOWNSTREAM:
            break
        if not poll or time.monotonic() >= deadline:
            print(
                f"ERROR: expected ≥{MIN_DOWNSTREAM} downstream assets, "
                f"found {len(downstream)} (mode={mode})",
                file=sys.stderr,
            )
            if poll:
                print(
                    "Hint: re-run `make emit-datahub`, then wait for the search index "
                    "or increase GMS_VERIFY_TIMEOUT_S.",
                    file=sys.stderr,
                )
            sys.exit(1)
        print(
            f"Waiting for DataHub lineage index: {len(downstream)}/{MIN_DOWNSTREAM} "
            f"downstream (attempt {attempt}, mode={mode})…",
            file=sys.stderr,
        )
        time.sleep(GMS_VERIFY_INTERVAL_S)

    assert graph is not None
    print(f"Seeded DuckDB at {path}")
    print(f"Verified {len(downstream)} DataHub-discovered downstream assets")
    print(f"Anchor: {graph.anchor_urn}")
    if poll and attempt > 1:
        print(f"GMS verify succeeded after {attempt} attempts (search-index lag)")


if __name__ == "__main__":
    seed()
