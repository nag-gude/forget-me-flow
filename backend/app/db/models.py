from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from sqlalchemy import Column, JSON, Text
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_case_id() -> str:
    return f"case-{uuid4().hex[:12]}"


class RequestType(str, Enum):
    delete = "delete"
    anonymize = "anonymize"


class CaseStatus(str, Enum):
    draft = "draft"
    planning = "planning"
    planned = "planned"
    planning_failed = "planning_failed"
    awaiting_approval = "awaiting_approval"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"
    executing = "executing"
    validated = "validated"
    failed = "failed"
    writeback_pending = "writeback_pending"
    writeback_failed = "writeback_failed"
    completed = "completed"


class AssetType(str, Enum):
    direct_identifier_store = "direct_identifier_store"
    derived_table = "derived_table"
    aggregate = "aggregate"
    bi_extract = "bi_extract"
    ml_feature = "ml_feature"
    manual_review = "manual_review"


class ActionType(str, Enum):
    delete_row = "delete_row"
    anonymize_field = "anonymize_field"
    regenerate_derivative = "regenerate_derivative"
    invalidate_extract = "invalidate_extract"
    manual_review = "manual_review"


class DeletionCase(SQLModel, table=True):
    __tablename__ = "deletion_cases"

    case_id: str = Field(primary_key=True, default_factory=new_case_id)
    request_type: str = Field(index=True)
    subject_fingerprint: str = Field(index=True)
    fixture_env: str = Field(index=True)
    anchor_asset_urn: Optional[str] = None
    status: str = Field(default=CaseStatus.draft.value, index=True)
    graph_snapshot_id: Optional[str] = None
    parent_case_id: Optional[str] = Field(default=None, index=True)
    supersedes_case_id: Optional[str] = Field(default=None, index=True)
    is_release_demo: bool = Field(default=False, index=True)
    public_artifact_url: Optional[str] = None
    artifact_checksum: Optional[str] = None
    writeback_ref: Optional[str] = None
    redacted_display_id: str = ""
    rationale: Optional[str] = None
    plan_json: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ApprovalRecord(SQLModel, table=True):
    __tablename__ = "approvals"

    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: str = Field(index=True)
    approver: str
    decision: str
    acknowledgement: bool = False
    timestamp: datetime = Field(default_factory=utcnow)
    note: Optional[str] = Field(default=None, sa_column=Column(Text))
