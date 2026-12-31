"""Simulated organization connector backed by local .txt transcripts and issue files."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.connectors.simulated import Invalid
from app.ingestion.normalize import Observation

StreamName = Literal["meetings", "slack", "jira"]

_UTTERANCE_RE = re.compile(
    r"^\[(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}))\]\s+"
    r"(?P<speaker>[a-zA-Z0-9_.-]+):\s+(?P<text>.+)$"
)


class OrgMember(BaseModel):
    """Member entry in a simulated organization manifest."""

    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    role: Literal["owner", "member"]


class OrgManifest(BaseModel):
    """Top-level manifest for a .txt-based simulated organization."""

    model_config = ConfigDict(extra="forbid", strict=True)
    org_name: str = Field(min_length=1)
    project_key: str = Field(min_length=1, pattern=r"^[A-Z][A-Z0-9]*$")
    project_name: str = Field(min_length=1)
    members: list[OrgMember]
    streams: dict[StreamName, list[str]]


@dataclass(frozen=True)
class Page:
    """Paginated slice of normalized observations."""

    items: tuple[Observation, ...]
    next_cursor: int | None


def _parse_iso_utc(raw: str) -> datetime:
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise Invalid(f"Invalid timestamp: {raw}") from exc
    if dt.tzinfo is None:
        raise Invalid(f"Timestamp missing timezone: {raw}")
    return dt.astimezone(UTC)


def _parse_utterance_line(
    line: str,
    *,
    kind: Literal["turn", "message"],
    external_prefix: str,
    index: int,
) -> Observation:
    match = _UTTERANCE_RE.match(line)
    if not match:
        raise Invalid(f"Malformed transcript line: {line!r}")
    ts = _parse_iso_utc(match.group("ts"))
    speaker = match.group("speaker")
    text = match.group("text").strip()
    return Observation(
        kind=kind,
        external=f"{external_prefix}:{index}",
        event=ts,
        principal=speaker,
        data={"text": text, "speaker": speaker},
    )


def _parse_issue_line(
    line: str, *, project_key: str, default_ts: datetime
) -> Observation:
    parts = [part.strip() for part in line.split("|")]
    if len(parts) != 7:
        raise Invalid(f"Expected 7 pipe-delimited fields in issue line: {line!r}")
    key, title, status, owner, due, depends_on, description = parts
    if not key.startswith(f"{project_key}-") or not title or not status:
        raise Invalid(f"Invalid issue fields for project {project_key}: {line!r}")
    return Observation(
        kind="issue",
        external=key,
        event=default_ts,
        principal=owner or None,
        data={
            "key": key,
            "title": title,
            "status": status,
            "due": due or None,
            "depends_on": depends_on or None,
            "text": description,
        },
    )


class TxtOrgConnector:
    """Reads a simulated organization's .txt transcripts, chat logs, and issues."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def manifest(self) -> OrgManifest:
        manifest_path = self.root / "org.json"
        if not manifest_path.is_file():
            raise Invalid(f"Missing manifest: {manifest_path}")
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            return OrgManifest.model_validate(payload)
        except (OSError, ValueError, ValidationError) as exc:
            raise Invalid("Invalid simulated organization manifest") from exc

    def _resolve_file(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(self.root) or not candidate.is_file():
            raise Invalid(f"Unsafe or missing stream file: {relative_path}")
        return candidate

    def _load_stream(self, stream: StreamName) -> list[Observation]:
        manifest = self.manifest()
        observations: list[Observation] = []
        for rel_path in manifest.streams.get(stream, []):
            file_path = self._resolve_file(rel_path)
            lines = [
                raw.strip()
                for raw in file_path.read_text(encoding="utf-8").splitlines()
                if raw.strip() and not raw.strip().startswith("#")
            ]
            if stream == "jira":
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime, UTC)
                for line in lines:
                    observations.append(
                        _parse_issue_line(
                            line,
                            project_key=manifest.project_key,
                            default_ts=mtime,
                        )
                    )
            else:
                kind: Literal["turn", "message"] = (
                    "turn" if stream == "meetings" else "message"
                )
                for idx, line in enumerate(lines, start=1):
                    observations.append(
                        _parse_utterance_line(
                            line,
                            kind=kind,
                            external_prefix=f"{file_path.stem}",
                            index=idx,
                        )
                    )
        return observations

    def page(
        self, stream: StreamName, cursor: int = 0, limit: int = 50
    ) -> Page:
        if cursor < 0 or limit < 1:
            raise Invalid("Invalid pagination parameters")
        all_items = self._load_stream(stream)
        sliced = tuple(all_items[cursor : cursor + limit])
        next_cursor = cursor + limit if cursor + limit < len(all_items) else None
        return Page(items=sliced, next_cursor=next_cursor)
