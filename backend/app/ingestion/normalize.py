from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.connectors.simulated import Invalid


@dataclass(frozen=True)
class Observation:
    kind: str
    external: str
    event: datetime
    principal: str | None
    data: dict[str, Any]
    deleted: bool = False


def instant(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise Invalid
    return dt.astimezone(UTC)


def slack_time(value: str) -> datetime:
    seconds, fraction = value.split(".")
    if not seconds.isdigit() or not fraction.isdigit() or len(fraction) > 6:
        raise Invalid
    return datetime.fromtimestamp(int(seconds), UTC).replace(
        microsecond=int(fraction.ljust(6, "0"))
    )


def rich(node: Any) -> str:
    if isinstance(node, str):
        return node
    if node["type"] == "text":
        return str(node["text"])
    if node["type"] == "hardBreak":
        return "\n"
    separator = "\n" if node["type"] in ("doc", "bulletList", "orderedList") else ""
    return separator.join(rich(child) for child in node.get("content", []))


def normalize(
    stream: str, external: str, item: dict[str, Any], observed: datetime, selector: str
) -> Observation:
    if stream in ("issues", "detail"):
        f = item["fields"]
        if f["project"]["key"] != selector or not item["key"].startswith(
            selector + "-"
        ):
            raise Invalid
        return Observation(
            "issue",
            external,
            instant(f["updated"]),
            (f.get("assignee") or {}).get("accountId"),
            {
                "key": item["key"],
                "title": f["summary"],
                "status": f["status"]["name"],
                "due": f.get("duedate"),
                "text": rich(f.get("description") or ""),
            },
        )
    if stream in ("history", "replies", "events"):
        if stream == "events":
            e = item["event"]
            if e["channel"] != selector:
                raise Invalid
            if e["subtype"] == "message_deleted":
                slack_time(e["deleted_ts"])
                return Observation(
                    "message",
                    e["deleted_ts"],
                    datetime.fromtimestamp(item["event_time"], UTC),
                    None,
                    {},
                    True,
                )
            item = e["message"]
        if item.get("channel", selector) != selector:
            raise Invalid
        ts = item["ts"]
        return Observation(
            "message",
            ts,
            slack_time(item.get("edited", {}).get("ts", ts)),
            item["user"],
            {"text": item["text"], "thread": item.get("thread_ts", ts)},
        )
    if stream == "entries":
        if not external.startswith(selector + "/") or not item[
            "participant"
        ].startswith(selector + "/participants/"):
            raise Invalid
        return Observation(
            "turn",
            external,
            instant(item["startTime"]),
            item["participant"],
            {"text": item["text"], "end": instant(item["endTime"]).isoformat()},
        )
    if stream == "permalink" and external != selector:
        raise Invalid
    if stream == "comments":
        return Observation(
            stream,
            external,
            instant(item["created"]),
            item["author"]["accountId"],
            {"text": rich(item["body"])},
        )
    timestamp = item.get("created") or item.get("startTime")
    return Observation(
        stream, external, instant(timestamp) if timestamp else observed, None, {}
    )
