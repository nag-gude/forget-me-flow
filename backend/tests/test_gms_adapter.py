"""Unit tests for DataHubGmsAdapter against a mocked GMS (no live DataHub required)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.adapters.base import DeletionCaseSummary
from app.adapters.factory import get_adapter
from app.adapters.gms import DataHubGmsAdapter
from app.config import Settings


ANCHOR = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer,PROD)"
ORDERS = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.orders,PROD)"
AGG = "urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer_order_stats,PROD)"
BI = "urn:li:dashboard:(looker,customer_ltv_overview)"


def _entity(urn: str, name: str, asset_type: str, table: str, owner: str, fields: list[str]):
    return {
        "urn": urn,
        "type": "DATASET" if "dataset" in urn else "DASHBOARD",
        "name": name,
        "properties": {"name": name, "description": name},
        "ownership": {"owners": [{"owner": {"username": owner}}]},
        "tags": {
            "tags": [
                {"tag": {"name": f"forget-me-flow:type:{asset_type}"}},
                {"tag": {"name": f"forget-me-flow:table:{table}"}},
                {"tag": {"name": "PII"}},
            ]
        },
        "schemaMetadata": {"fields": [{"fieldPath": f} for f in fields]},
        "institutionalMemory": {"elements": []},
    }


def _transport(handler):
    return httpx.MockTransport(handler)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        datahub_mode="gms",
        datahub_gms_url="http://datahub.test:8080",
        anchor_asset_urn=ANCHOR,
        sqlite_path=tmp_path / "cases.db",
        duckdb_path=tmp_path / "sandbox.duckdb",
        runtime_cases_dir=tmp_path / "runtime",
        case_fingerprint_secret="test-secret",
    )


def test_factory_returns_fixture_by_default(tmp_path):
    s = Settings(
        datahub_mode="fixture",
        sqlite_path=tmp_path / "cases.db",
        duckdb_path=tmp_path / "s.duckdb",
        runtime_cases_dir=tmp_path / "r",
    )
    from app.adapters.fixture import FixtureDataHubAdapter

    assert isinstance(get_adapter(s), FixtureDataHubAdapter)


def test_gms_load_context_builds_graph(settings):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        body = json.loads(request.content.decode())
        q = body.get("query", "")
        urn = (body.get("variables") or {}).get("urn")
        if "searchAcrossLineage" in q:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "searchAcrossLineage": {
                            "searchResults": [
                                {
                                    "degree": 1,
                                    "entity": _entity(
                                        ORDERS, "fiction.orders", "derived_table", "orders", "commerce-eng",
                                        ["order_id", "customer_id"],
                                    ),
                                    "paths": [{"path": [{"urn": ANCHOR}, {"urn": ORDERS}]}],
                                },
                                {
                                    "degree": 2,
                                    "entity": _entity(
                                        AGG, "fiction.customer_order_stats", "aggregate",
                                        "customer_order_stats", "analytics",
                                        ["customer_id", "order_count"],
                                    ),
                                    "paths": [{"path": [{"urn": ANCHOR}, {"urn": ORDERS}, {"urn": AGG}]}],
                                },
                                {
                                    "degree": 3,
                                    "entity": _entity(
                                        BI, "customer_ltv_overview", "bi_extract", "bi_extract_state",
                                        "bi-team", [],
                                    ),
                                    "paths": [
                                        {"path": [{"urn": ANCHOR}, {"urn": ORDERS}, {"urn": AGG}, {"urn": BI}]}
                                    ],
                                },
                            ]
                        }
                    }
                },
            )
        if "entity(" in q or "Entity" in q:
            if urn == ANCHOR:
                ent = _entity(
                    ANCHOR, "fiction.customer", "direct_identifier_store", "customer",
                    "platform-data", ["customer_id", "email"],
                )
            elif urn == ORDERS:
                ent = _entity(ORDERS, "fiction.orders", "derived_table", "orders", "commerce-eng", ["order_id"])
            else:
                ent = _entity(urn, urn, "derived_table", "t", "owner", [])
            return httpx.Response(200, json={"data": {"entity": ent}})
        return httpx.Response(500, json={"errors": [{"message": f"unexpected: {q[:80]}"}]})

    client = httpx.Client(base_url="http://datahub.test:8080/", transport=_transport(handler))
    adapter = DataHubGmsAdapter(settings, client=client)
    graph = adapter.load_context()
    assert graph.anchor_urn == ANCHOR
    assert graph.snapshot_id.startswith("gms-")
    assert len(graph.assets) >= 4
    assert len(graph.edges) >= 3
    assert any(a.asset_type == "aggregate" for a in graph.assets)
    client.close()


def test_gms_write_read_institutional_memory(settings):
    store: dict[str, list] = {"elements": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("aspects") or "ingestProposal" in str(request.url):
            prop = json.loads(request.content.decode())["proposal"]
            if prop["aspectName"] == "institutionalMemory":
                store["elements"] = json.loads(prop["aspect"]["value"])["elements"]
            return httpx.Response(200, json={"value": True})
        body = json.loads(request.content.decode())
        q = body.get("query", "")
        if "entity" in q.lower():
            return httpx.Response(
                200,
                json={
                    "data": {
                        "entity": {
                            "urn": ANCHOR,
                            "type": "DATASET",
                            "properties": {"name": "fiction.customer"},
                            "ownership": {"owners": []},
                            "tags": {"tags": []},
                            "schemaMetadata": {"fields": []},
                            "institutionalMemory": {
                                "elements": [
                                    {
                                        "url": e["url"],
                                        "description": e["description"],
                                        "created": {"time": 1, "actor": "urn:li:corpuser:datahub"},
                                    }
                                    for e in store["elements"]
                                ]
                            },
                        }
                    }
                },
            )
        return httpx.Response(500, text="unexpected")

    client = httpx.Client(base_url="http://datahub.test:8080/", transport=_transport(handler))
    adapter = DataHubGmsAdapter(settings, client=client)
    summary = DeletionCaseSummary(
        case_id="case-release-demo-001",
        request_type="delete",
        status="completed",
        anchor_asset_urn=ANCHOR,
        public_artifact_url="https://raw.githubusercontent.com/example/repo/main/plan.json",
        artifact_checksum="a" * 64,
        graph_snapshot_id="gms-test",
        fixture_env="fiction-retail-enrichment",
    )
    ref = adapter.write(summary)
    assert ref.mechanism == "gms_institutional_memory"
    read_back = adapter.read(ref)
    assert read_back is not None
    assert read_back.case_id == "case-release-demo-001"
    assert read_back.artifact_checksum == "a" * 64
    client.close()
