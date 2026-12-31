"""Synthetic provider contracts. Transport selection is outside the decoders."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

Provider = Literal["jira", "slack", "meet"]
SELECTORS = {"jira": "PAY", "slack": "C1", "meet": "conferenceRecords/M"}
LABELS = {
    "jira": "Jira · Payments",
    "slack": "Slack · #payments",
    "meet": "Meet · Release review",
}


class Invalid(Exception):
    pass


class Unavailable(Exception):
    pass


class Revoked(Exception):
    pass


class Limited(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


class Native(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


class Status(Native):
    name: str = Field(min_length=1)


class Project(Native):
    key: Literal["PAY"]


class Fields(Native):
    summary: str = Field(min_length=1)
    status: Status
    project: Project
    updated: str


class Issue(Native):
    id: str
    key: str = Field(pattern=r"^PAY-[0-9]+$")
    fields: Fields


class Search(Native):
    issues: list[Issue]
    isLast: bool
    nextPageToken: str | None = None


class Message(Native):
    ts: str = Field(pattern=r"^\d+\.\d+$")
    text: str
    user: str


class Messages(Native):
    messages: list[Message]
    response_metadata: dict[str, str]


class Entry(Native):
    name: str = Field(pattern=r"^conferenceRecords/M/transcripts/[^/]+/entries/[^/]+$")
    participant: str = Field(pattern=r"^conferenceRecords/M/participants/[^/]+$")
    text: str
    startTime: str
    endTime: str


class Entries(Native):
    transcriptEntries: list[Entry]
    nextPageToken: str | None = None


@dataclass(frozen=True)
class Page:
    items: tuple[dict[str, Any], ...]
    ids: tuple[str, ...]
    next_cursor: str | None
    observed_at: datetime
    raw: bytes

    @property
    def complete(self) -> bool:
        return self.next_cursor is None


class Connector(Protocol):
    def page(
        self,
        selection: str,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
    ) -> Page: ...


# Envelope field, identity field, required nested properties.
EXTRA: dict[tuple[str, str], tuple[str, str, tuple[str, ...]]] = {
    ("jira", "detail"): ("", "id", ("fields",)),
    ("jira", "project"): ("", "id", ("key", "name")),
    ("jira", "transitions"): ("transitions", "id", ("name", "to")),
    ("jira", "comments"): ("comments", "id", ("author", "body", "created")),
    ("jira", "changelog"): ("values", "id", ("created", "items")),
    ("slack", "channel"): ("channel", "id", ("name",)),
    ("slack", "user"): ("user", "id", ("real_name",)),
    ("slack", "permalink"): ("", "channel", ("permalink",)),
    ("slack", "events"): ("", "event_id", ("event",)),
    ("meet", "conference"): ("", "name", ("startTime",)),
    ("meet", "participants"): ("participants", "name", ("signedinUser",)),
    ("meet", "sessions"): ("participantSessions", "name", ("startTime",)),
    ("meet", "transcripts"): ("transcripts", "name", ("state",)),
    ("meet", "notes"): ("smartNotes", "name", ("state",)),
}


def decode(
    provider: str, stream: str, raw: bytes
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...], str | None]:
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise Invalid
        cursor = None
        key = "id"
        if provider == "slack" and stream != "events" and data.get("ok") is not True:
            if data.get("error") in ("not_authed", "not_in_channel", "token_revoked"):
                raise Revoked
            raise Invalid
        if (provider, stream) == ("jira", "issues"):
            search = Search.model_validate(data)
            cursor = search.nextPageToken
            if search.isLast == bool(cursor):
                raise Invalid
            items = data["issues"]
        elif provider == "slack" and stream in ("history", "replies"):
            result = Messages.model_validate(data)
            cursor = result.response_metadata["next_cursor"] or None
            if data.get("has_more") and not cursor:
                raise Invalid
            items = data["messages"]
            key = "ts"
            if stream == "replies" and any(
                m.get("thread_ts") != "1796115100.000001" for m in items
            ):
                raise Invalid
        elif (provider, stream) == ("meet", "entries"):
            entries = Entries.model_validate(data)
            for entry in entries.transcriptEntries:
                if datetime.fromisoformat(entry.startTime) >= datetime.fromisoformat(
                    entry.endTime
                ):
                    raise Invalid
            cursor = entries.nextPageToken
            items = data["transcriptEntries"]
            key = "name"
        else:
            envelope, key, required = EXTRA[provider, stream]
            value = data[envelope] if envelope else data
            items = value if isinstance(value, list) else [value]
            for item in items:
                if not isinstance(item, dict) or not all(item.get(k) for k in required):
                    raise Invalid
                if provider == "meet" and not (
                    item[key] == SELECTORS["meet"]
                    or item[key].startswith("conferenceRecords/M/")
                ):
                    raise Invalid
                if stream == "detail":
                    Issue.model_validate(item)
                if stream == "comments" and not item["author"]["accountId"]:
                    raise Invalid
                if stream == "project" and item["key"] != "PAY":
                    raise Invalid
                if stream == "channel" and (
                    item["id"] != "C1"
                    or item.get("is_private") is not False
                    or item.get("is_im") is not False
                ):
                    raise Invalid
                if stream == "events":
                    event = item["event"]
                    if event["channel"] != "C1":
                        raise Revoked
                    if event["subtype"] == "message_changed":
                        Message.model_validate(event["message"])
                    elif (
                        event["subtype"] != "message_deleted" or not event["deleted_ts"]
                    ):
                        raise Invalid
            if provider == "meet":
                cursor = data.get("nextPageToken")
            if stream in ("comments", "changelog"):
                end = data["startAt"] + len(items)
                if end < data["total"]:
                    cursor = str(end)
        ids = tuple(item[key] for item in items)
        if not all(isinstance(i, str) and i for i in ids) or (
            cursor is not None and (not isinstance(cursor, str) or not cursor)
        ):
            raise Invalid
        return tuple(items), ids, cursor
    except (TypeError, KeyError, ValueError, ValidationError, AttributeError) as exc:
        raise Invalid("Invalid native page") from exc
