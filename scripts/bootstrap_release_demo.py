#!/usr/bin/env python3
"""
bootstrap-release-demo

1) Generate deterministic examples/cases/<RELEASE_DEMO_CASE_ID>/plan.json
2) Optionally record a public URL (env RELEASE_PLAN_JSON_URL or placeholder for local)
3) Create/load fixed SQLite release case at draft with match key fields
4) Server-side is_release_demo=true only for RELEASE_DEMO_CASE_ID
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, select

from app.adapters.factory import get_adapter
from app.config import get_settings
from app.db.models import CaseStatus, DeletionCase
from app.db.session import get_engine, init_db
from app.services.artifacts import render_case_md, write_case_artifacts
from app.services.codegen import deterministic_plan_json, generate_actions
from app.services.planner import build_plan
from app.services.privacy import fingerprint_subject, mask_subject_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap the release demo case")
    parser.add_argument(
        "--public-url",
        default=None,
        help="Immutable public GitHub URL for plan.json (or set RELEASE_PLAN_JSON_URL)",
    )
    args = parser.parse_args()

    settings = get_settings()
    settings.ensure_dirs()
    init_db()

    subject = settings.demo_subject_id
    case_id = settings.release_demo_case_id
    fp = fingerprint_subject(subject, settings.case_fingerprint_secret)

    adapter = get_adapter(settings)
    graph = adapter.load_context()
    plan = build_plan(graph, "delete")
    actions = generate_actions(plan)
    plan_doc = deterministic_plan_json(case_id, "delete", plan, actions)

    # Write committed examples artifacts (deterministic plan.json)
    paths = write_case_artifacts(
        settings.examples_cases_dir,
        case_id,
        plan_doc,
        render_case_md(case_id, mask_subject_id(subject), plan_doc),
    )
    checksum = paths["checksum"]

    public_url = (
        args.public_url
        or settings.release_plan_json_url
        or f"https://raw.githubusercontent.com/example/forget-me-flow/main/examples/cases/{case_id}/plan.json"
    )

    engine = get_engine()
    with Session(engine) as session:
        existing = session.get(DeletionCase, case_id)
        if existing:
            case = existing
        else:
            case = DeletionCase(case_id=case_id)
            session.add(case)

        case.request_type = "delete"
        case.subject_fingerprint = fp
        case.fixture_env = settings.fixture_env
        case.is_release_demo = True  # ONLY path that may set this
        case.status = CaseStatus.draft.value
        case.redacted_display_id = mask_subject_id(subject)
        case.anchor_asset_urn = plan["anchor_asset_urn"]
        case.graph_snapshot_id = None  # set when plan is compiled live
        case.public_artifact_url = public_url
        case.artifact_checksum = checksum
        case.plan_json = None  # live compile fills this from draft
        case.parent_case_id = None
        case.supersedes_case_id = None
        session.add(case)
        session.commit()

    print("bootstrap-release-demo complete")
    print(f"  case_id={case_id}")
    print(f"  status=draft")
    print(f"  is_release_demo=true")
    print(f"  request_type=delete")
    print(f"  fixture_env={settings.fixture_env}")
    print(f"  fingerprint=HMAC(DEMO_SUBJECT_ID) stored (raw id not persisted)")
    print(f"  plan.json={settings.examples_cases_dir / case_id / 'plan.json'}")
    print(f"  checksum={checksum}")
    print(f"  public_artifact_url={public_url}")
    print("Next: start the API, open the release case, Compile plan → Approve → Execute → Writeback")


if __name__ == "__main__":
    main()
