from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class GraphAsset:
    urn: str
    name: str
    asset_type: str  # maps to AssetType values
    owner: str | None
    tags: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    description: str = ""
    table_name: str | None = None  # duckdb table for sandbox


@dataclass
class LineageEdge:
    upstream_urn: str
    downstream_urn: str


@dataclass
class ContextGraph:
    snapshot_id: str
    assets: list[GraphAsset]
    edges: list[LineageEdge]
    identifier_field: str = "customer_id"
    anchor_urn: str = ""


@dataclass
class DeletionCaseSummary:
    case_id: str
    request_type: str
    status: str
    anchor_asset_urn: str
    public_artifact_url: str
    artifact_checksum: str
    graph_snapshot_id: str
    fixture_env: str


@dataclass
class WritebackRef:
    urn_or_id: str
    anchor_asset_urn: str
    mechanism: str
    checksum: str
    public_artifact_url: str
    recorded_at: str


class DataHubReader(Protocol):
    def load_context(self, identifier_hint: str = "customer_id") -> ContextGraph: ...


class CaseMetadataWriter(Protocol):
    def write(self, summary: DeletionCaseSummary) -> WritebackRef: ...

    def read(self, ref: WritebackRef) -> DeletionCaseSummary | None: ...
