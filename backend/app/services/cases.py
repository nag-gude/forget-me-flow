from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException
from sqlmodel import Session, col, select

from app.adapters.base import DeletionCaseSummary
from app.adapters.factory import get_adapter
from app.config import Settings
from app.db.models import ApprovalRecord, CaseStatus, DeletionCase, new_case_id
from app.services.artifacts import render_case_md, write_case_artifacts
from app.services.codegen import deterministic_plan_json, generate_actions
from app.services.planner import build_plan
from app.services.privacy import fingerprint_subject, mask_subject_id
from app.services.sandbox import SandboxExecutor


COMPLETED = CaseStatus.completed.value


class CaseService:
    def __init__(self, session: Session, settings: Settings):
        self.session = session
        self.settings = settings
        self.adapter = get_adapter(settings)

    def _fp(self, subject_id: str) -> str:
        return fingerprint_subject(subject_id, self.settings.case_fingerprint_secret)

    def find_match(self, subject_id: str, request_type: str) -> Optional[DeletionCase]:
        fp = self._fp(subject_id)
        rows = list(
            self.session.exec(
                select(DeletionCase).where(
                    DeletionCase.subject_fingerprint == fp,
                    DeletionCase.request_type == request_type,
                    DeletionCase.fixture_env == self.settings.fixture_env,
                )
            ).all()
        )
        if not rows:
            return None
        completed = [r for r in rows if r.status == COMPLETED]
        if completed:
            return sorted(completed, key=lambda r: r.created_at, reverse=True)[0]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)[0]

    def match_status(self, case: DeletionCase) -> tuple[str, str]:
        live = self.adapter.load_context().snapshot_id
        status = "current" if case.graph_snapshot_id == live else "stale"
        if case.graph_snapshot_id is None:
            status = "current" if case.status in (CaseStatus.draft.value, CaseStatus.planning.value) else "stale"
        kind = "completed" if case.status == COMPLETED else "non_completed"
        return status, kind

    def create_or_match(
        self, subject_id: str, request_type: str, rationale: str | None
    ) -> tuple[DeletionCase, bool, str | None, str | None]:
        existing = self.find_match(subject_id, request_type)
        if existing:
            ms, mk = self.match_status(existing)
            return existing, True, ms, mk

        case = DeletionCase(
            case_id=new_case_id(),
            request_type=request_type,
            subject_fingerprint=self._fp(subject_id),
            fixture_env=self.settings.fixture_env,
            status=CaseStatus.draft.value,
            is_release_demo=False,
            redacted_display_id=mask_subject_id(subject_id),
            rationale=rationale,
        )
        self.session.add(case)
        self.session.commit()
        self.session.refresh(case)
        return case, False, None, None

    def get_case(self, case_id: str) -> DeletionCase:
        case = self.session.get(DeletionCase, case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        return case

    def compile_plan(self, case_id: str) -> dict[str, Any]:
        case = self.get_case(case_id)
        if case.status not in (
            CaseStatus.draft.value,
            CaseStatus.planning_failed.value,
            CaseStatus.planned.value,
            CaseStatus.awaiting_approval.value,
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot compile plan from status={case.status}",
            )
        case.status = CaseStatus.planning.value
        self.session.add(case)
        self.session.commit()

        try:
            graph = self.adapter.load_context()
            plan = build_plan(graph, case.request_type)
            if plan["confidence_summary"]["downstream_count"] < 3:
                raise RuntimeError("Expected at least 3 DataHub-discovered downstream assets")
            actions = generate_actions(plan)
            plan_doc = deterministic_plan_json(case.case_id, case.request_type, plan, actions)
            paths = write_case_artifacts(
                self.settings.runtime_cases_dir,
                case.case_id,
                plan_doc,
                render_case_md(case.case_id, case.redacted_display_id, plan_doc),
            )
            case.anchor_asset_urn = plan["anchor_asset_urn"]
            case.graph_snapshot_id = plan["graph_snapshot_id"]
            case.plan_json = {"plan": plan_doc, "artifact_paths": paths}
            case.artifact_checksum = paths["checksum"]
            case.status = CaseStatus.awaiting_approval.value
            case.updated_at = datetime.now(timezone.utc)
            self.session.add(case)
            self.session.commit()
            self.session.refresh(case)

            trust_view = {
                "scope_from_datahub": True,
                "deterministic_policy": True,
                "parameterized_sql": True,
                "sandbox_only_until_approve": True,
                "node_count": plan["confidence_summary"]["node_count"],
                "downstream_count": plan["confidence_summary"]["downstream_count"],
                "blocker_count": plan["confidence_summary"]["blocker_count"],
                "claims_completeness": False,
            }
            return {
                "case": case,
                "nodes": plan_doc["nodes"],
                "actions": plan_doc["actions"],
                "blockers": plan_doc["blockers"],
                "confidence_summary": plan_doc["confidence_summary"],
                "trust_view": trust_view,
                "artifact_paths": paths,
            }
        except Exception as exc:
            case.status = CaseStatus.planning_failed.value
            self.session.add(case)
            self.session.commit()
            raise HTTPException(status_code=500, detail=f"Planning failed: {exc}") from exc

    def approve(self, case_id: str, approver: str, acknowledgement: bool, sandbox_ack: bool) -> DeletionCase:
        case = self.get_case(case_id)
        if case.status != CaseStatus.awaiting_approval.value:
            raise HTTPException(status_code=409, detail="Case is not awaiting approval")
        if not acknowledgement or not sandbox_ack:
            raise HTTPException(status_code=400, detail="Sandbox acknowledgement required")
        rec = ApprovalRecord(
            case_id=case.case_id,
            approver=approver,
            decision="approved",
            acknowledgement=True,
        )
        case.status = CaseStatus.approved.value
        case.updated_at = datetime.now(timezone.utc)
        self.session.add(rec)
        self.session.add(case)
        self.session.commit()
        self.session.refresh(case)
        return case

    def reject(self, case_id: str, approver: str, note: str | None) -> DeletionCase:
        case = self.get_case(case_id)
        if case.status != CaseStatus.awaiting_approval.value:
            raise HTTPException(status_code=409, detail="Case is not awaiting approval")
        rec = ApprovalRecord(
            case_id=case.case_id,
            approver=approver,
            decision="rejected",
            acknowledgement=False,
            note=note,
        )
        case.status = CaseStatus.rejected.value
        self.session.add(rec)
        self.session.add(case)
        self.session.commit()
        self.session.refresh(case)
        return case

    def execute(self, case_id: str, subject_id: str) -> dict[str, Any]:
        case = self.get_case(case_id)
        if case.status != CaseStatus.approved.value:
            raise HTTPException(status_code=409, detail="Execute requires approved status")
        # Verify fingerprint matches provided transient subject without storing it
        if self._fp(subject_id) != case.subject_fingerprint:
            raise HTTPException(status_code=400, detail="Subject does not match case")
        if not case.plan_json:
            raise HTTPException(status_code=400, detail="Plan missing")

        case.status = CaseStatus.executing.value
        self.session.add(case)
        self.session.commit()

        actions = case.plan_json["plan"]["actions"]
        executor = SandboxExecutor(self.settings)
        outcomes, validation = executor.execute_plan(actions, subject_id)
        if validation.get("passed"):
            case.status = CaseStatus.validated.value
        else:
            case.status = CaseStatus.failed.value
        case.updated_at = datetime.now(timezone.utc)
        case.plan_json = {
            **case.plan_json,
            "execution": {"outcomes": outcomes, "validation": validation},
        }
        self.session.add(case)
        self.session.commit()
        self.session.refresh(case)
        return {"case": case, "outcomes": outcomes, "validation": validation}

    def writeback(self, case_id: str) -> dict[str, Any]:
        case = self.get_case(case_id)
        if not case.is_release_demo:
            raise HTTPException(status_code=409, detail="Writeback allowed only for release demo case")
        if case.status not in (CaseStatus.validated.value, CaseStatus.writeback_failed.value, CaseStatus.writeback_pending.value):
            raise HTTPException(status_code=409, detail="Case must be validated before writeback")
        if not case.public_artifact_url:
            raise HTTPException(status_code=400, detail="Release case missing public_artifact_url")
        if not case.artifact_checksum:
            raise HTTPException(status_code=400, detail="Missing artifact checksum")
        if not case.anchor_asset_urn:
            raise HTTPException(status_code=400, detail="Missing anchor_asset_urn")

        case.status = CaseStatus.writeback_pending.value
        self.session.add(case)
        self.session.commit()

        summary = DeletionCaseSummary(
            case_id=case.case_id,
            request_type=case.request_type,
            status=CaseStatus.completed.value,
            anchor_asset_urn=case.anchor_asset_urn,
            public_artifact_url=case.public_artifact_url,
            artifact_checksum=case.artifact_checksum,
            graph_snapshot_id=case.graph_snapshot_id or "",
            fixture_env=case.fixture_env,
        )
        try:
            ref = self.adapter.write(summary)
            read_back = self.adapter.read(ref)
            if not read_back or read_back.case_id != case.case_id:
                raise RuntimeError("Read-after-write failed")
            case.writeback_ref = ref.urn_or_id
            case.status = CaseStatus.completed.value
            case.updated_at = datetime.now(timezone.utc)
            self.session.add(case)
            self.session.commit()
            self.session.refresh(case)
            return {"case": case, "ref": ref}
        except Exception as exc:
            case.status = CaseStatus.writeback_failed.value
            self.session.add(case)
            self.session.commit()
            raise HTTPException(status_code=502, detail=f"Writeback failed: {exc}") from exc

    def recompute(self, case_id: str) -> DeletionCase:
        prior = self.get_case(case_id)
        successor = DeletionCase(
            case_id=new_case_id(),
            request_type=prior.request_type,
            subject_fingerprint=prior.subject_fingerprint,
            fixture_env=prior.fixture_env,
            status=CaseStatus.draft.value,
            is_release_demo=False,  # successors never release-demo
            parent_case_id=prior.case_id,
            supersedes_case_id=prior.case_id,
            redacted_display_id=prior.redacted_display_id,
            rationale=prior.rationale,
        )
        self.session.add(successor)
        self.session.commit()
        self.session.refresh(successor)
        return successor

    def case_to_dict(self, case: DeletionCase) -> dict[str, Any]:
        return {
            "case_id": case.case_id,
            "request_type": case.request_type,
            "status": case.status,
            "redacted_display_id": case.redacted_display_id,
            "fixture_env": case.fixture_env,
            "anchor_asset_urn": case.anchor_asset_urn,
            "graph_snapshot_id": case.graph_snapshot_id,
            "parent_case_id": case.parent_case_id,
            "supersedes_case_id": case.supersedes_case_id,
            "is_release_demo": case.is_release_demo,
            "public_artifact_url": case.public_artifact_url,
            "artifact_checksum": case.artifact_checksum,
            "writeback_ref": case.writeback_ref,
            "rationale": case.rationale,
            "created_at": case.created_at.isoformat(),
            "plan": case.plan_json,
        }
