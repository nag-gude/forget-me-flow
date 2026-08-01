from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class CreateCaseRequest(BaseModel):
    subject_id: str = Field(min_length=1, max_length=128)
    request_type: Literal["delete", "anonymize"] = "delete"
    rationale: Optional[str] = Field(default=None, max_length=2000)
    # is_release_demo is intentionally omitted — server-controlled only


class ApproveRequest(BaseModel):
    approver: str = Field(min_length=1, max_length=200)
    acknowledgement: bool
    sandbox_only_acknowledged: bool


class RejectRequest(BaseModel):
    approver: str = Field(min_length=1, max_length=200)
    note: Optional[str] = None


class ImpactNodeOut(BaseModel):
    asset_urn: str
    asset_type: str
    action: str
    owner: Optional[str]
    confidence: float
    path: list[str]
    blockers: list[str]
    evidence: str


class PlanActionOut(BaseModel):
    sequence: int
    action_type: str
    asset_urn: str
    sql: str
    validation_sql: str
    rollback_note: str
    status: str = "pending"


class CaseOut(BaseModel):
    case_id: str
    request_type: str
    status: str
    redacted_display_id: str
    fixture_env: str
    anchor_asset_urn: Optional[str] = None
    graph_snapshot_id: Optional[str] = None
    parent_case_id: Optional[str] = None
    supersedes_case_id: Optional[str] = None
    is_release_demo: bool = False
    public_artifact_url: Optional[str] = None
    artifact_checksum: Optional[str] = None
    writeback_ref: Optional[str] = None
    rationale: Optional[str] = None
    created_at: str
    # never include subject_fingerprint


class MatchResponse(BaseModel):
    matched: bool = True
    case_id: str
    match_status: Literal["current", "stale"]
    match_kind: Literal["completed", "non_completed"]
    redacted_display_id: str
    status: str


class CreateCaseResponse(BaseModel):
    case_id: str
    redacted_display_id: str
    status: str
    matched: bool = False
    match_status: Optional[str] = None
    match_kind: Optional[str] = None


class PlanResponse(BaseModel):
    case_id: str
    status: str
    anchor_asset_urn: str
    graph_snapshot_id: str
    nodes: list[ImpactNodeOut]
    actions: list[PlanActionOut]
    blockers: list[str]
    confidence_summary: dict[str, Any]
    trust_view: dict[str, Any]
    artifact_paths: dict[str, str]


class ExecuteResponse(BaseModel):
    case_id: str
    status: str
    outcomes: list[dict[str, Any]]
    validation: dict[str, Any]


class WritebackResponse(BaseModel):
    case_id: str
    status: str
    writeback_ref: str
    public_artifact_url: str
    checksum: str
    anchor_asset_urn: str


class RecomputeResponse(BaseModel):
    case_id: str
    parent_case_id: str
    supersedes_case_id: str
    status: str
    redacted_display_id: str
