from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.adapters.base import (
    CaseMetadataWriter,
    ContextGraph,
    DeletionCaseSummary,
    GraphAsset,
    LineageEdge,
    WritebackRef,
)
from app.config import Settings


class FixtureDataHubAdapter:
    """Deterministic enrichment graph for local demo / tests (DATAHUB_MODE=fixture)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._store_path = settings.sqlite_path.parent / "fixture_writebacks.json"
        self._store: dict[str, dict[str, Any]] = {}
        if self._store_path.exists():
            self._store = json.loads(self._store_path.read_text())

    def load_context(self, identifier_hint: str = "customer_id") -> ContextGraph:
        anchor = self.settings.anchor_asset_urn
        customer = GraphAsset(
            urn=anchor,
            name="fiction.customer",
            asset_type="direct_identifier_store",
            owner="platform-data",
            tags=["PII", "identifier"],
            fields=["customer_id", "email", "full_name", "created_at"],
            description="Canonical customer dimension",
            table_name="customer",
        )
        orders = GraphAsset(
            urn="urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.orders,PROD)",
            name="fiction.orders",
            asset_type="derived_table",
            owner="commerce-eng",
            tags=["PII"],
            fields=["order_id", "customer_id", "amount", "ordered_at"],
            description="Orders keyed by customer_id",
            table_name="orders",
        )
        agg = GraphAsset(
            urn="urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer_order_stats,PROD)",
            name="fiction.customer_order_stats",
            asset_type="aggregate",
            owner="analytics",
            tags=[],
            fields=["customer_id", "order_count", "lifetime_value"],
            description="Per-customer rollup",
            table_name="customer_order_stats",
        )
        bi = GraphAsset(
            urn="urn:li:dashboard:(looker,customer_ltv_overview)",
            name="customer_ltv_overview",
            asset_type="bi_extract",
            owner="bi-team",
            tags=[],
            fields=[],
            description="Looker dashboard extract placeholder",
            table_name="bi_extract_state",
        )
        feature = GraphAsset(
            urn="urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.ml_customer_features,PROD)",
            name="fiction.ml_customer_features",
            asset_type="ml_feature",
            owner="ml-platform",
            tags=["PII"],
            fields=["customer_id", "feature_vector"],
            description="Serving features for churn model",
            table_name="ml_customer_features",
        )
        assets = [customer, orders, agg, bi, feature]
        edges = [
            LineageEdge(customer.urn, orders.urn),
            LineageEdge(orders.urn, agg.urn),
            LineageEdge(agg.urn, bi.urn),
            LineageEdge(customer.urn, feature.urn),
        ]
        return ContextGraph(
            snapshot_id="fixture-enrichment-v1",
            assets=assets,
            edges=edges,
            identifier_field=identifier_hint,
            anchor_urn=anchor,
        )

    def write(self, summary: DeletionCaseSummary) -> WritebackRef:
        if not summary.public_artifact_url.startswith(("https://", "http://")):
            raise ValueError("public_artifact_url must be an http(s) URL")
        if "file://" in summary.public_artifact_url or summary.public_artifact_url.startswith("/"):
            raise ValueError("local filesystem paths are not allowed as public artifact URLs")
        key = f"{summary.anchor_asset_urn}::{summary.case_id}"
        recorded = datetime.now(timezone.utc).isoformat()
        payload = {
            "case_id": summary.case_id,
            "request_type": summary.request_type,
            "status": summary.status,
            "anchor_asset_urn": summary.anchor_asset_urn,
            "public_artifact_url": summary.public_artifact_url,
            "artifact_checksum": summary.artifact_checksum,
            "graph_snapshot_id": summary.graph_snapshot_id,
            "fixture_env": summary.fixture_env,
            "recorded_at": recorded,
        }
        self._store[key] = payload
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        self._store_path.write_text(json.dumps(self._store, indent=2, sort_keys=True))
        return WritebackRef(
            urn_or_id=key,
            anchor_asset_urn=summary.anchor_asset_urn,
            mechanism="fixture_structured_property",
            checksum=summary.artifact_checksum,
            public_artifact_url=summary.public_artifact_url,
            recorded_at=recorded,
        )

    def read(self, ref: WritebackRef) -> DeletionCaseSummary | None:
        raw = self._store.get(ref.urn_or_id)
        if not raw:
            # reload from disk
            if self._store_path.exists():
                self._store = json.loads(self._store_path.read_text())
                raw = self._store.get(ref.urn_or_id)
        if not raw:
            return None
        return DeletionCaseSummary(
            case_id=raw["case_id"],
            request_type=raw["request_type"],
            status=raw["status"],
            anchor_asset_urn=raw["anchor_asset_urn"],
            public_artifact_url=raw["public_artifact_url"],
            artifact_checksum=raw["artifact_checksum"],
            graph_snapshot_id=raw["graph_snapshot_id"],
            fixture_env=raw["fixture_env"],
        )

