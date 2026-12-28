"""Domain constants and Pydantic schemas for Specline."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_iso_date(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _ISO_DATE_RE.match(cleaned):
        raise ValueError("Date must be in YYYY-MM-DD format")
    date.fromisoformat(cleaned)
    return cleaned

NonEmptyStr120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
NonEmptyStr200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NonEmptyStr240 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
NonEmptyStr60 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
NonEmptyStr80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
NonEmptyBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

SpecStatus = Literal["draft", "review", "approved", "in_progress", "done"]
IssueStatus = Literal["backlog", "todo", "in_progress", "in_review", "done", "canceled"]
IssuePriority = Literal["no_priority", "urgent", "high", "medium", "low"]
CycleStatus = Literal["upcoming", "active", "completed"]
CommentEntityType = Literal["issue", "spec"]

SPEC_STATUSES: tuple[str, ...] = ("draft", "review", "approved", "in_progress", "done")
VERSIONED_SPEC_STATUSES: frozenset[str] = frozenset({"approved", "in_progress"})
ISSUE_STATUSES: tuple[str, ...] = (
    "backlog",
    "todo",
    "in_progress",
    "in_review",
    "done",
    "canceled",
)
ACTIVE_ISSUE_STATUSES: frozenset[str] = frozenset(
    {"backlog", "todo", "in_progress", "in_review"}
)
ISSUE_PRIORITIES: tuple[str, ...] = ("no_priority", "urgent", "high", "medium", "low")
CYCLE_STATUSES: tuple[str, ...] = ("upcoming", "active", "completed")


class ProjectCreate(BaseModel):
    key: str = Field(min_length=2, max_length=10, pattern=r"^[A-Za-z][A-Za-z0-9]*$")
    name: NonEmptyStr120
    description: str = ""
    color: str = "#6366f1"


def _reject_explicit_nulls(model: BaseModel, fields: tuple[str, ...]) -> None:
    for fname in fields:
        if fname in model.model_fields_set and getattr(model, fname) is None:
            raise ValueError(f"Field '{fname}' cannot be null")


class ProjectUpdate(BaseModel):
    name: NonEmptyStr120 | None = None
    description: str | None = None
    color: str | None = None

    @model_validator(mode="after")
    def _check_nulls(self) -> ProjectUpdate:
        _reject_explicit_nulls(self, ("name", "description", "color"))
        return self


class SpecCreate(BaseModel):
    project_id: str
    title: NonEmptyStr200
    content: str = ""
    status: SpecStatus = "draft"


class SpecUpdate(BaseModel):
    title: NonEmptyStr200 | None = None
    content: str | None = None
    status: SpecStatus | None = None
    summary: str | None = None

    @model_validator(mode="after")
    def _check_nulls(self) -> SpecUpdate:
        _reject_explicit_nulls(self, ("title", "content", "status"))
        return self


class IssueCreate(BaseModel):
    project_id: str
    title: NonEmptyStr240
    description: str = ""
    status: IssueStatus = "todo"
    priority: IssuePriority = "no_priority"
    parent_id: str | None = None
    spec_id: str | None = None
    spec_section: str | None = None
    cycle_id: str | None = None
    milestone_id: str | None = None
    label_ids: list[str] = Field(default_factory=list)


class IssueUpdate(BaseModel):
    title: NonEmptyStr240 | None = None
    description: str | None = None
    status: IssueStatus | None = None
    priority: IssuePriority | None = None
    position: float | None = Field(default=None, allow_inf_nan=False)
    parent_id: str | None = None
    spec_id: str | None = None
    spec_section: str | None = None
    cycle_id: str | None = None
    milestone_id: str | None = None
    label_ids: list[str] | None = None

    @model_validator(mode="after")
    def _check_nulls(self) -> IssueUpdate:
        _reject_explicit_nulls(
            self, ("title", "description", "status", "priority", "position", "label_ids")
        )
        return self


class DependencyCreate(BaseModel):
    blocker_id: str
    blocked_id: str


class LabelCreate(BaseModel):
    name: NonEmptyStr60
    color: str = "#8b5cf6"


class CommentCreate(BaseModel):
    entity_type: CommentEntityType
    entity_id: str
    author: NonEmptyStr80 = "user"
    body: NonEmptyBody


class CycleCreate(BaseModel):
    project_id: str
    name: NonEmptyStr120
    description: str = ""
    start_date: str | None = None
    end_date: str | None = None
    status: CycleStatus = "upcoming"

    @field_validator("start_date", "end_date")
    @classmethod
    def _parse_dates(cls, v: str | None) -> str | None:
        return _validate_iso_date(v)

    @model_validator(mode="after")
    def _check_dates(self) -> CycleCreate:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date")
        return self


class CycleUpdate(BaseModel):
    name: NonEmptyStr120 | None = None
    description: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    status: CycleStatus | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _parse_dates(cls, v: str | None) -> str | None:
        return _validate_iso_date(v)

    @model_validator(mode="after")
    def _check_fields(self) -> CycleUpdate:
        _reject_explicit_nulls(self, ("name", "description", "status"))
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date")
        return self


class MilestoneCreate(BaseModel):
    project_id: str
    name: NonEmptyStr120
    description: str = ""
    target_date: str | None = None

    @field_validator("target_date")
    @classmethod
    def _parse_date(cls, v: str | None) -> str | None:
        return _validate_iso_date(v)


class MilestoneUpdate(BaseModel):
    name: NonEmptyStr120 | None = None
    description: str | None = None
    target_date: str | None = None

    @field_validator("target_date")
    @classmethod
    def _parse_date(cls, v: str | None) -> str | None:
        return _validate_iso_date(v)

    @model_validator(mode="after")
    def _check_nulls(self) -> MilestoneUpdate:
        _reject_explicit_nulls(self, ("name", "description"))
        return self
