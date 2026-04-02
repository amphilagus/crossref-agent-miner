"""Shared schemas for agent tool inputs/outputs."""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ErrorCode(str, Enum):
    """Standardized error codes for all tools."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"
    NOT_FOUND = "NOT_FOUND"
    EMPTY_RESULT = "EMPTY_RESULT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ErrorInfo(BaseModel):
    """Standardized error payload."""

    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    message: str
    retryable: bool = False
    hint: Optional[str] = None


class ToolMeta(BaseModel):
    """Standard metadata payload for every tool response."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    source: str = "crossref"
    count: int = 0
    next_cursor: Optional[str] = None
    elapsed_ms: int = 0


class ToolEnvelope(BaseModel):
    """Unified response envelope for all tools."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[ErrorInfo] = None
    meta: ToolMeta
    trace: List[Dict[str, Any]] = Field(default_factory=list)


class WorkRecord(BaseModel):
    """Normalized Crossref work payload."""

    model_config = ConfigDict(extra="forbid")

    doi: str
    title: Optional[str] = None
    authors: List[str] = Field(default_factory=list)
    published: Optional[str] = None
    journal: Optional[str] = None
    abstract: Optional[str] = None
    url: Optional[str] = None
    citation_count: int = 0
    issn: Optional[str] = None
    eissn: Optional[str] = None
    work_type: Optional[str] = None
    publisher: Optional[str] = None
    references: List[str] = Field(default_factory=list)
    relation: Dict[str, Any] = Field(default_factory=dict)
    license: List[str] = Field(default_factory=list)
    subject: List[str] = Field(default_factory=list)
    source: str = "crossref"


class GetWorkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doi: str = Field(..., min_length=3)


class SearchWorksInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1)
    filters: Dict[str, Any] = Field(default_factory=dict)
    cursor: str = "*"
    rows: int = Field(default=100, ge=1, le=1000)
    sort: Optional[str] = None
    order: Optional[Literal["asc", "desc"]] = None
    persist: bool = False
    dataset_id: Optional[str] = None


class ScanTopicInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=1)
    from_date: Optional[str] = None
    until_date: Optional[str] = None
    filters: Dict[str, Any] = Field(default_factory=dict)
    max_records: int = Field(default=500, ge=1)
    rows: int = Field(default=100, ge=1, le=1000)
    dataset_id: Optional[str] = None


class ExpandReferencesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_doi: str = Field(..., min_length=3)
    depth: int = Field(default=1, ge=1, le=3)
    max_nodes: int = Field(default=100, ge=1, le=2000)


class ExportDatasetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(..., min_length=1)
    format: Literal["jsonl", "csv", "bibtex"] = "jsonl"


class FetchAbstractInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doi: str = Field(..., min_length=3)
    agent_requested_abstract: bool = True
    allow_web_fallback: bool = True
