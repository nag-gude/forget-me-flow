from __future__ import annotations

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.schemas import (
    ApproveRequest,
    CaseOut,
    CreateCaseRequest,
    CreateCaseResponse,
    ExecuteResponse,
    MatchResponse,
    PlanResponse,
    RecomputeResponse,
    RejectRequest,
    WritebackResponse,
)
from app.config import Settings, get_settings
from app.db.session import get_session
from app.services.cases import CaseService

router = APIRouter(prefix="/api")


def service(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CaseService:
    return CaseService(session, settings)


@router.get("/health")
def health():
    return {"ok": True, "service": "forget-me-flow"}


@router.post("/cases", response_model=CreateCaseResponse | MatchResponse)
def create_case(body: CreateCaseRequest, svc: Annotated[CaseService, Depends(service)]):
    case, matched, match_status, match_kind = svc.create_or_match(
        body.subject_id, body.request_type, body.rationale
    )
    if matched:
        return MatchResponse(
            case_id=case.case_id,
            match_status=match_status or "current",
            match_kind=match_kind or "non_completed",
            redacted_display_id=case.redacted_display_id,
            status=case.status,
        )
    return CreateCaseResponse(
        case_id=case.case_id,
        redacted_display_id=case.redacted_display_id,
        status=case.status,
        matched=False,
    )


@router.get("/cases/{case_id}", response_model=CaseOut)
def get_case(case_id: str, svc: Annotated[CaseService, Depends(service)]):
    case = svc.get_case(case_id)
    return CaseOut(**{k: v for k, v in svc.case_to_dict(case).items() if k != "plan"})


@router.post("/cases/{case_id}/plan", response_model=PlanResponse)
def plan_case(case_id: str, svc: Annotated[CaseService, Depends(service)]):
    result = svc.compile_plan(case_id)
    case = result["case"]
    return PlanResponse(
        case_id=case.case_id,
        status=case.status,
        anchor_asset_urn=case.anchor_asset_urn or "",
        graph_snapshot_id=case.graph_snapshot_id or "",
        nodes=result["nodes"],
        actions=result["actions"],
        blockers=result["blockers"],
        confidence_summary=result["confidence_summary"],
        trust_view=result["trust_view"],
        artifact_paths=result["artifact_paths"],
    )


class ExecuteRequest(BaseModel):
    subject_id: str = Field(min_length=1, max_length=128)


@router.post("/cases/{case_id}/approve", response_model=CaseOut)
def approve_case(
    case_id: str, body: ApproveRequest, svc: Annotated[CaseService, Depends(service)]
):
    case = svc.approve(
        case_id, body.approver, body.acknowledgement, body.sandbox_only_acknowledged
    )
    return CaseOut(**{k: v for k, v in svc.case_to_dict(case).items() if k != "plan"})


@router.post("/cases/{case_id}/reject", response_model=CaseOut)
def reject_case(case_id: str, body: RejectRequest, svc: Annotated[CaseService, Depends(service)]):
    case = svc.reject(case_id, body.approver, body.note)
    return CaseOut(**{k: v for k, v in svc.case_to_dict(case).items() if k != "plan"})


@router.post("/cases/{case_id}/execute", response_model=ExecuteResponse)
def execute_case(
    case_id: str, body: ExecuteRequest, svc: Annotated[CaseService, Depends(service)]
):
    result = svc.execute(case_id, body.subject_id)
    case = result["case"]
    return ExecuteResponse(
        case_id=case.case_id,
        status=case.status,
        outcomes=result["outcomes"],
        validation=result["validation"],
    )


@router.post("/cases/{case_id}/writeback", response_model=WritebackResponse)
def writeback_case(case_id: str, svc: Annotated[CaseService, Depends(service)]):
    result = svc.writeback(case_id)
    case = result["case"]
    ref = result["ref"]
    return WritebackResponse(
        case_id=case.case_id,
        status=case.status,
        writeback_ref=ref.urn_or_id,
        public_artifact_url=ref.public_artifact_url,
        checksum=ref.checksum,
        anchor_asset_urn=ref.anchor_asset_urn,
    )


@router.post("/cases/{case_id}/recompute", response_model=RecomputeResponse)
def recompute_case(case_id: str, svc: Annotated[CaseService, Depends(service)]):
    successor = svc.recompute(case_id)
    return RecomputeResponse(
        case_id=successor.case_id,
        parent_case_id=successor.parent_case_id or case_id,
        supersedes_case_id=successor.supersedes_case_id or case_id,
        status=successor.status,
        redacted_display_id=successor.redacted_display_id,
    )


@router.get("/cases/{case_id}/detail")
def case_detail(case_id: str, svc: Annotated[CaseService, Depends(service)]):
    """Full non-sensitive case including plan (no fingerprint)."""
    case = svc.get_case(case_id)
    return svc.case_to_dict(case)
