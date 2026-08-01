#!/usr/bin/env python3
"""Emit the fiction-retail enrichment graph into a live DataHub GMS.

Requires DATAHUB_GMS_URL (default http://localhost:8080) and a running GMS
(e.g. `datahub docker quickstart`). Uses Rest.li ingestProposal — no acryl-datahub SDK.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402

TYPE_TAG_PREFIX = "forget-me-flow:type:"
TABLE_TAG_PREFIX = "forget-me-flow:table:"
ACTOR = "urn:li:corpuser:datahub"


def _proposal(entity_type: str, urn: str, aspect_name: str, value: dict) -> dict:
    return {
        "entityType": entity_type,
        "entityUrn": urn,
        "changeType": "UPSERT",
        "aspectName": aspect_name,
        "aspect": {
            "contentType": "application/json",
            "value": json.dumps(value),
        },
    }


def _schema(fields: list[str]) -> dict:
    return {
        "schemaName": "fiction",
        "platform": "urn:li:dataPlatform:duckdb",
        "version": 0,
        "hash": "",
        "platformSchema": {
            "com.linkedin.schema.OtherSchema": {"rawSchema": "duckdb"},
        },
        "fields": [
            {
                "fieldPath": f,
                "nullable": True,
                "type": {"type": {"com.linkedin.schema.StringType": {}}},
                "nativeDataType": "VARCHAR",
            }
            for f in fields
        ],
    }


def _ownership(username: str) -> dict:
    return {
        "owners": [
            {
                "owner": f"urn:li:corpuser:{username}",
                "type": "DATAOWNER",
            }
        ],
        "lastModified": {"time": int(time.time() * 1000), "actor": ACTOR},
    }


def _global_tags(*names: str) -> dict:
    return {"tags": [{"tag": f"urn:li:tag:{n}"} for n in names]}


def emit() -> None:
    settings = get_settings()
    base = (settings.datahub_gms_url or "http://localhost:8080").rstrip("/") + "/"
    headers = {"Content-Type": "application/json"}
    if settings.datahub_token:
        headers["Authorization"] = f"Bearer {settings.datahub_token}"

    anchor = settings.anchor_asset_urn
    customer = anchor
    orders = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.orders,PROD)"
    agg = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer_order_stats,PROD)"
    feature = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.ml_customer_features,PROD)"
    bi = "urn:li:dashboard:(looker,customer_ltv_overview)"

    assets = [
        (
            "dataset",
            customer,
            "fiction.customer",
            "Canonical customer dimension",
            "platform-data",
            ["PII", "identifier", f"{TYPE_TAG_PREFIX}direct_identifier_store", f"{TABLE_TAG_PREFIX}customer"],
            ["customer_id", "email", "full_name", "created_at"],
            None,
        ),
        (
            "dataset",
            orders,
            "fiction.orders",
            "Orders keyed by customer_id",
            "commerce-eng",
            ["PII", f"{TYPE_TAG_PREFIX}derived_table", f"{TABLE_TAG_PREFIX}orders"],
            ["order_id", "customer_id", "amount", "ordered_at"],
            customer,
        ),
        (
            "dataset",
            agg,
            "fiction.customer_order_stats",
            "Per-customer rollup",
            "analytics",
            [f"{TYPE_TAG_PREFIX}aggregate", f"{TABLE_TAG_PREFIX}customer_order_stats"],
            ["customer_id", "order_count", "lifetime_value"],
            orders,
        ),
        (
            "dataset",
            feature,
            "fiction.ml_customer_features",
            "Serving features for churn model",
            "ml-platform",
            ["PII", f"{TYPE_TAG_PREFIX}ml_feature", f"{TABLE_TAG_PREFIX}ml_customer_features"],
            ["customer_id", "feature_vector"],
            customer,
        ),
        (
            "dashboard",
            bi,
            "customer_ltv_overview",
            "Looker dashboard extract placeholder",
            "bi-team",
            [f"{TYPE_TAG_PREFIX}bi_extract", f"{TABLE_TAG_PREFIX}bi_extract_state"],
            [],
            agg,
        ),
    ]

    tag_names = sorted({t for a in assets for t in a[5]})
    with httpx.Client(base_url=base, headers=headers, timeout=60.0) as client:
        # Ensure users + tags exist
        for user in ("platform-data", "commerce-eng", "analytics", "ml-platform", "bi-team"):
            client.post(
                "aspects?action=ingestProposal",
                json={
                    "proposal": _proposal(
                        "corpuser",
                        f"urn:li:corpuser:{user}",
                        "corpUserInfo",
                        {"active": True, "displayName": user, "fullName": user},
                    )
                },
            ).raise_for_status()

        for tag in tag_names:
            client.post(
                "aspects?action=ingestProposal",
                json={
                    "proposal": _proposal(
                        "tag",
                        f"urn:li:tag:{tag}",
                        "tagProperties",
                        {"name": tag, "description": "Forget-Me Flow enrichment tag"},
                    )
                },
            ).raise_for_status()

        for entity_type, urn, name, desc, owner, tags, fields, upstream in assets:
            props_aspect = "datasetProperties" if entity_type == "dataset" else "dashboardInfo"
            props_value: dict
            now_ms = int(time.time() * 1000)
            stamp = {"time": now_ms, "actor": ACTOR}
            if entity_type == "dataset":
                props_value = {"name": name, "description": desc, "customProperties": {}}
            else:
                props_value = {
                    "title": name,
                    "description": desc,
                    "charts": [],
                    "datasetEdges": [],
                    "lastModified": {
                        "created": stamp,
                        "lastModified": stamp,
                    },
                }

            proposals = [
                _proposal(entity_type, urn, props_aspect, props_value),
                _proposal(entity_type, urn, "ownership", _ownership(owner)),
                _proposal(entity_type, urn, "globalTags", _global_tags(*tags)),
            ]
            if entity_type == "dataset" and fields:
                proposals.append(_proposal(entity_type, urn, "schemaMetadata", _schema(fields)))
            # Dataset→dataset edges via upstreamLineage aspect; dashboard edge via GraphQL below
            if upstream and entity_type == "dataset":
                proposals.append(
                    _proposal(
                        entity_type,
                        urn,
                        "upstreamLineage",
                        {
                            "upstreams": [
                                {
                                    "dataset": upstream,
                                    "type": "TRANSFORMED",
                                    "auditStamp": {
                                        "time": int(time.time() * 1000),
                                        "actor": ACTOR,
                                    },
                                }
                            ]
                        },
                    )
                )

            for prop in proposals:
                resp = client.post("aspects?action=ingestProposal", json={"proposal": prop})
                if resp.status_code >= 400:
                    print(f"FAIL {prop['aspectName']} on {urn}: {resp.status_code} {resp.text}", file=sys.stderr)
                    sys.exit(1)

        # Cross-type edges (dashboard ← aggregate) via GraphQL updateLineage
        lineage_edges = [
            {"upstreamUrn": customer, "downstreamUrn": orders},
            {"upstreamUrn": orders, "downstreamUrn": agg},
            {"upstreamUrn": agg, "downstreamUrn": bi},
            {"upstreamUrn": customer, "downstreamUrn": feature},
        ]
        lin = client.post(
            "api/graphql",
            json={
                "query": """
                mutation($input: UpdateLineageInput!) {
                  updateLineage(input: $input)
                }
                """,
                "variables": {
                    "input": {"edgesToAdd": lineage_edges, "edgesToRemove": []},
                },
            },
        )
        if lin.status_code >= 400 or (lin.json().get("errors")):
            print(f"WARN updateLineage: {lin.status_code} {lin.text}", file=sys.stderr)

        # Smoke-read lineage (search index may lag a few seconds)
        q = {
            "query": """
            query($urn: String!) {
              searchAcrossLineage(input: {
                urn: $urn, query: "*", count: 20, direction: DOWNSTREAM,
                orFilters: [{ and: [{ field: "degree", condition: EQUAL, values: ["1","2","3+"] }] }]
              }) {
                searchResults { entity { urn } }
              }
            }
            """,
            "variables": {"urn": customer},
        }
        g = client.post("api/graphql", json=q)
        g.raise_for_status()
        body = g.json()
        if body.get("errors"):
            print(f"WARN GraphQL lineage: {body['errors']}", file=sys.stderr)
        results = ((body.get("data") or {}).get("searchAcrossLineage") or {}).get("searchResults") or []
        print(f"Emitted enrichment graph to {base}")
        print(f"Anchor: {customer}")
        print(f"Downstream lineage hits: {len(results)}")
        if len(results) < 3:
            print(
                "WARN: expected ≥3 downstream hits; wait ~30s for the search index, then re-check "
                "with `make seed` under DATAHUB_MODE=gms.",
                file=sys.stderr,
            )


if __name__ == "__main__":
    emit()
