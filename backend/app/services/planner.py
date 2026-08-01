from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from app.adapters.base import ContextGraph, GraphAsset
from app.db.models import ActionType, AssetType


CONFIDENCE_OWNER = 0.25
CONFIDENCE_TAG = 0.25
CONFIDENCE_LINEAGE = 0.3
CONFIDENCE_BASE = 0.2
MANUAL_REVIEW_THRESHOLD = 0.55


def _score(asset: GraphAsset, has_lineage_edge: bool) -> float:
    score = CONFIDENCE_BASE
    if asset.owner:
        score += CONFIDENCE_OWNER
    if asset.tags:
        score += CONFIDENCE_TAG
    if has_lineage_edge:
        score += CONFIDENCE_LINEAGE
    return round(min(score, 1.0), 2)


def _default_action(asset_type: str, request_type: str) -> str:
    if asset_type == AssetType.aggregate.value:
        return ActionType.regenerate_derivative.value
    if asset_type == AssetType.bi_extract.value:
        return ActionType.invalidate_extract.value
    if request_type == "anonymize":
        if asset_type in (
            AssetType.direct_identifier_store.value,
            AssetType.derived_table.value,
            AssetType.ml_feature.value,
        ):
            return ActionType.anonymize_field.value
        return ActionType.regenerate_derivative.value
    # delete
    if asset_type in (
        AssetType.direct_identifier_store.value,
        AssetType.derived_table.value,
        AssetType.ml_feature.value,
    ):
        return ActionType.delete_row.value
    return ActionType.manual_review.value


def _paths_from_anchor(graph: ContextGraph) -> dict[str, list[str]]:
    children: dict[str, list[str]] = defaultdict(list)
    for e in graph.edges:
        children[e.upstream_urn].append(e.downstream_urn)

    paths: dict[str, list[str]] = {graph.anchor_urn: [graph.anchor_urn]}
    q: deque[str] = deque([graph.anchor_urn])
    while q:
        cur = q.popleft()
        for nxt in children.get(cur, []):
            if nxt not in paths:
                paths[nxt] = paths[cur] + [nxt]
                q.append(nxt)
    return paths


def _topo_order(graph: ContextGraph) -> list[str]:
    """Upstream (sources) before downstream."""
    children: dict[str, list[str]] = defaultdict(list)
    indeg: dict[str, int] = {a.urn: 0 for a in graph.assets}
    for e in graph.edges:
        children[e.upstream_urn].append(e.downstream_urn)
        indeg[e.downstream_urn] = indeg.get(e.downstream_urn, 0) + 1
        indeg.setdefault(e.upstream_urn, indeg.get(e.upstream_urn, 0))

    q = deque([u for u, d in indeg.items() if d == 0])
    ordered: list[str] = []
    while q:
        u = q.popleft()
        ordered.append(u)
        for v in children.get(u, []):
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    # append any orphans
    for a in graph.assets:
        if a.urn not in ordered:
            ordered.append(a.urn)
    return ordered


def build_plan(graph: ContextGraph, request_type: str) -> dict[str, Any]:
    by_urn = {a.urn: a for a in graph.assets}
    connected = set()
    for e in graph.edges:
        connected.add(e.upstream_urn)
        connected.add(e.downstream_urn)
    paths = _paths_from_anchor(graph)
    order = _topo_order(graph)

    # Keep only anchor + DataHub-discovered downstream (reachable from anchor)
    discoverable = {u for u, p in paths.items() if u == graph.anchor_urn or len(p) > 1}
    # Ensure we always have >=3 downstream when fixture is correct
    nodes: list[dict[str, Any]] = []
    blockers: list[str] = []

    for urn in order:
        if urn not in discoverable:
            continue
        asset = by_urn[urn]
        conf = _score(asset, urn in connected)
        action = _default_action(asset.asset_type, request_type)
        node_blockers: list[str] = []
        if not asset.owner:
            node_blockers.append("missing_owner")
            action = ActionType.manual_review.value
        if conf < MANUAL_REVIEW_THRESHOLD:
            node_blockers.append("low_confidence")
            action = ActionType.manual_review.value
        if node_blockers:
            blockers.extend([f"{urn}:{b}" for b in node_blockers])
        nodes.append(
            {
                "asset_urn": urn,
                "asset_type": asset.asset_type,
                "action": action,
                "owner": asset.owner,
                "confidence": conf,
                "path": paths.get(urn, [urn]),
                "blockers": node_blockers,
                "evidence": f"DataHub-discovered via lineage from anchor; tags={asset.tags}",
                "table_name": asset.table_name,
                "name": asset.name,
            }
        )

    # Execution order: row-level sources first, then aggregates, then BI
    def sort_key(n: dict[str, Any]) -> tuple[int, int]:
        t = n["asset_type"]
        if t in (AssetType.direct_identifier_store.value, AssetType.derived_table.value, AssetType.ml_feature.value):
            bucket = 0
        elif t == AssetType.aggregate.value:
            bucket = 1
        else:
            bucket = 2
        return (bucket, len(n["path"]))

    nodes_sorted = sorted(nodes, key=sort_key)
    return {
        "graph_snapshot_id": graph.snapshot_id,
        "anchor_asset_urn": graph.anchor_urn,
        "identifier_field": graph.identifier_field,
        "nodes": nodes_sorted,
        "blockers": blockers,
        "confidence_summary": {
            "node_count": len(nodes_sorted),
            "downstream_count": max(0, len(nodes_sorted) - 1),
            "blocker_count": len(blockers),
            "avg_confidence": round(
                sum(n["confidence"] for n in nodes_sorted) / max(len(nodes_sorted), 1), 2
            ),
        },
    }
