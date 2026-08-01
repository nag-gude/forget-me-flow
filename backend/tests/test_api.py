from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

# Ensure backend on path via pyproject pythonpath

from app.config import get_settings
from app.db.session import get_engine, reset_engine
from app.main import create_app
from app.services.codegen import generate_actions
from app.services.planner import build_plan
from app.adapters.factory import get_adapter
from app.services.privacy import fingerprint_subject, redact_text


@pytest.fixture()
def client(tmp_path, monkeypatch):
    get_settings.cache_clear()
    reset_engine()
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "cases.db"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "sandbox.duckdb"))
    monkeypatch.setenv("RUNTIME_CASES_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("EXAMPLES_CASES_DIR", str(tmp_path / "examples"))
    monkeypatch.setenv("CASE_FINGERPRINT_SECRET", "test-secret")
    monkeypatch.setenv("DEMO_SANDBOX", "true")
    monkeypatch.setenv("DEMO_SUBJECT_ID", "CUST-0042")
    monkeypatch.setenv("RELEASE_DEMO_CASE_ID", "case-release-demo-001")
    monkeypatch.setenv("FIXTURE_ENV", "fiction-retail-enrichment")
    get_settings.cache_clear()
    reset_engine()
    settings = get_settings()
    settings.ensure_dirs()

    # seed duckdb
    import duckdb

    con = duckdb.connect(str(settings.duckdb_path))
    con.execute(
        """
        CREATE TABLE customer (customer_id VARCHAR PRIMARY KEY, email VARCHAR, full_name VARCHAR, created_at TIMESTAMP);
        CREATE TABLE orders (order_id VARCHAR PRIMARY KEY, customer_id VARCHAR, amount DOUBLE, ordered_at TIMESTAMP);
        CREATE TABLE customer_order_stats (customer_id VARCHAR PRIMARY KEY, order_count INTEGER, lifetime_value DOUBLE);
        CREATE TABLE ml_customer_features (customer_id VARCHAR PRIMARY KEY, feature_vector VARCHAR);
        CREATE TABLE bi_extract_state (dashboard_key VARCHAR, status VARCHAR, note VARCHAR);
        INSERT INTO customer VALUES ('CUST-0042', 'a@b.c', 'Demo', CURRENT_TIMESTAMP);
        INSERT INTO orders VALUES ('O1', 'CUST-0042', 1.0, CURRENT_TIMESTAMP);
        INSERT INTO customer_order_stats VALUES ('CUST-0042', 1, 1.0);
        INSERT INTO ml_customer_features VALUES ('CUST-0042', 'v');
        """
    )
    con.close()

    SQLModel.metadata.drop_all(get_engine())
    SQLModel.metadata.create_all(get_engine())
    app = create_app()
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_sql_uses_dollar_params_not_colon():
    settings = get_settings()
    graph = get_adapter(settings).load_context()
    plan = build_plan(graph, "delete")
    actions = generate_actions(plan)
    blob = json.dumps(actions)
    assert "$subject_id" in blob
    assert ":subject_id" not in blob
    assert "CUST-0042" not in blob


def test_create_plan_approve_execute(client: TestClient):
    r = client.post("/api/cases", json={"subject_id": "CUST-0042", "request_type": "delete"})
    assert r.status_code in (200, 202)
    body = r.json()
    assert "fingerprint" not in json.dumps(body)
    case_id = body["case_id"]
    assert body["redacted_display_id"].startswith("CUST")

    p = client.post(f"/api/cases/{case_id}/plan")
    assert p.status_code == 200
    plan = p.json()
    assert plan["confidence_summary"]["downstream_count"] >= 3
    assert plan["trust_view"]["scope_from_datahub"] is True
    assert "$subject_id" in json.dumps(plan["actions"])

    a = client.post(
        f"/api/cases/{case_id}/approve",
        json={
            "approver": "judge@example.com",
            "acknowledgement": True,
            "sandbox_only_acknowledged": True,
        },
    )
    assert a.status_code == 200
    assert a.json()["status"] == "approved"

    e = client.post(f"/api/cases/{case_id}/execute", json={"subject_id": "CUST-0042"})
    assert e.status_code == 200
    assert e.json()["status"] == "validated"
    assert e.json()["validation"]["passed"] is True

    # non-release writeback rejected
    w = client.post(f"/api/cases/{case_id}/writeback")
    assert w.status_code == 409


def test_execute_without_approval_409(client: TestClient):
    r = client.post("/api/cases", json={"subject_id": "CUST-0042", "request_type": "delete"})
    case_id = r.json()["case_id"]
    client.post(f"/api/cases/{case_id}/plan")
    e = client.post(f"/api/cases/{case_id}/execute", json={"subject_id": "CUST-0042"})
    assert e.status_code == 409


def test_validation_error_redacts_subject(client: TestClient):
    # Force validation error with long invalid type — body may echo fields
    r = client.post("/api/cases", json={"subject_id": "CUST-0042", "request_type": "nope"})
    assert r.status_code == 422
    assert "CUST-0042" not in r.text


def test_recompute_creates_new_id(client: TestClient):
    r = client.post("/api/cases", json={"subject_id": "CUST-0042", "request_type": "delete"})
    case_id = r.json()["case_id"]
    rc = client.post(f"/api/cases/{case_id}/recompute")
    assert rc.status_code == 200
    body = rc.json()
    assert body["case_id"] != case_id
    assert body["parent_case_id"] == case_id
    assert body["supersedes_case_id"] == case_id
    detail = client.get(f"/api/cases/{body['case_id']}")
    assert detail.json()["is_release_demo"] is False


def test_redact_helper():
    assert "CUST-0042" not in redact_text("id=CUST-0042")
    assert fingerprint_subject("CUST-0042", "s") == fingerprint_subject("CUST-0042", "s")
