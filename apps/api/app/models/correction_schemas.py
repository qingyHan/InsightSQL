from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CorrectionRepositoryEntryRead(BaseModel):
    id: str
    tenant_id: str = "default"
    datasource_id: str
    trigger: str
    error_type: str | None = None
    primary_category: str | None = None
    categories: list[str] = Field(default_factory=list)
    strategy_text: str = ""
    usage_count: int = 0
    success_count: int = 0
    latest_session_id: str | None = None
    issue_snapshot: dict[str, Any] = Field(default_factory=dict)
    fix_snapshot: dict[str, Any] = Field(default_factory=dict)
    sample_payload: dict[str, Any] = Field(default_factory=dict)
    last_applied_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CorrectionRepositoryListRead(BaseModel):
    total_count: int = 0
    top_category: str | None = None
    entries: list[CorrectionRepositoryEntryRead] = Field(default_factory=list)
