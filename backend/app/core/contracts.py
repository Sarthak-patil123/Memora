"""Canonical typed API contracts shared across backend modules and aligned with the frontend."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EvidenceLabel = Literal[
    "Confirmed",
    "Inferred",
    "Conflicting",
    "Unverified",
    "Outdated",
]

SourcePlatform = Literal["Jira Cloud", "Slack", "Google Meet"]

UserRole = Literal[
    "Project Owner",
    "Org Admin",
    "Incoming Employee",
    "Team Member",
]


class StrictModel(BaseModel):
    """Base schema forbidding unknown fields across all API boundaries."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceReferenceOut(StrictModel):
    """Evidence pointer back to an authorized source platform record."""

    id: str
    platform: SourcePlatform
    title: str
    excerpt: str
    author: str
    timestamp: str
    url: str


class AuditEntryOut(StrictModel):
    """Typed audit log entry matching the Settings & Access view."""

    id: UUID
    timestamp: datetime
    actor: UUID
    action: str
    resource: str
    details: dict[str, object] = Field(default_factory=dict)
