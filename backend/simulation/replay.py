"""Offline replay engine. Only the CLI/test harness starts an HTTP double."""

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Literal
from urllib.parse import urlencode

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.connectors.simulated import (
    SELECTORS,
    Invalid,
    Limited,
    Page,
    Provider,
    Revoked,
    Unavailable,
    decode,
)

ROOT = Path(__file__).resolve().parent
SCENARIOS = [
    "S02",
    "S03",
    "S04",
    "S05",
    "S06",
    "S07",
    "S08",
    "S09",
    "S10",
    "S11",
    "S12",
    "S13",
    "S21",
    "S24",
    "S25",
    "S26",
    "S27",
    "S30",
    "S33",
    "S34",
]
Mode = Literal["file", "http"]


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Provider
    stream: str
    at: int = Field(ge=0)
    file: str | None = None
    cursor: str | None = None
    status: int = 200
    retry_after: int = 0
    fault: Literal["timeout", "disconnect", "absent"] | None = None


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    clock: AwareDatetime
    seed: int
    steps: list[Step] = Field(min_length=1, max_length=256)


def load(name: str) -> Scenario:
    if name not in SCENARIOS:
        raise Invalid("Unknown scenario")
    try:
        scenario = Scenario.model_validate_json(
            (ROOT / "scenarios" / (name + ".json")).read_bytes()
        )
        if scenario.id != name:
            raise Invalid
        return scenario
    except (OSError, ValueError) as exc:
        raise Invalid("Invalid manifest") from exc


@dataclass(frozen=True)
class Packet:
    status: int
    retry_after: int
    raw: bytes


def fixture(step: Step) -> Packet:
    if step.fault == "timeout":
        return Packet(504, 0, b"{}")
    if step.fault == "absent":
        return Packet(503, 0, b"{}")
    if step.fault:
        raise Unavailable(step.fault)
    if step.status != 200:
        return Packet(step.status, step.retry_after, b"{}")
    if not step.file:
        raise Invalid
    root = (ROOT / "fixtures" / step.provider).resolve()
    path = (ROOT / "fixtures" / step.file).resolve()
    if not path.is_relative_to(root) or path.suffix != ".json":
        raise Invalid("Invalid fixture path")
    try:
        with path.open("rb") as handle:
            raw = handle.read(1048577)
        if len(raw) > 1048576:
            raise Invalid
        return Packet(200, 0, raw)
    except OSError as exc:
        raise Unavailable("Fixture unavailable") from exc


def route(index: int, step: Step) -> str:
    param = {"jira": "nextPageToken", "slack": "cursor", "meet": "pageToken"}[
        step.provider
    ]
    query = urlencode({"step": index, param: step.cursor or ""})
    return f"/{step.provider}/{step.stream}?{query}"


@contextmanager
def double(steps: list[Step]) -> Iterator[int]:
    routes = {route(i, s): s for i, s in enumerate(steps)}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            step = routes.get(self.path)
            if step is None:
                self.send_error(404)
                return
            try:
                packet = fixture(step)
            except Invalid:
                self.send_error(422)
                return
            except Unavailable:
                if step.fault == "disconnect":
                    self.close_connection = True
                    return
                self.send_error(504 if step.fault == "timeout" else 503)
                return
            self.send_response(packet.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(packet.raw)))
            self.send_header("Retry-After", str(packet.retry_after))
            self.end_headers()
            self.wfile.write(packet.raw)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def fetch(port: int, index: int, step: Step) -> Packet:
    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", route(index, step))
        response = conn.getresponse()
        return Packet(
            response.status,
            int(response.getheader("Retry-After", "0")),
            response.read(),
        )
    except (OSError, HTTPException) as exc:
        raise Unavailable from exc
    finally:
        conn.close()


class MockConnector:
    """One immutable provider delivery at a fixed point in the virtual clock."""

    def __init__(self, step: Step, index: int, observed: datetime, port: int | None):
        self.step = step
        self.index = index
        self.observed = observed
        self.port = port
        self.packet: Packet | None = None

    def page(
        self,
        selection: str,
        stream: str,
        cursor: str | None = None,
        since: datetime | None = None,
    ) -> Page:
        s = self.step
        if selection != SELECTORS[s.provider]:
            raise Revoked
        if stream != s.stream or cursor != s.cursor:
            raise Invalid("Unexpected stream or cursor")
        if since and self.observed <= since:
            return Page((), (), None, self.observed, b"")
        packet = fixture(s) if self.port is None else fetch(self.port, self.index, s)
        self.packet = packet
        if packet.status == 429:
            raise Limited(packet.retry_after)
        if packet.status in (401, 403):
            raise Revoked
        if packet.status >= 500:
            raise Unavailable
        if packet.status != 200:
            raise Invalid
        items, ids, next_cursor = decode(s.provider, stream, packet.raw)
        if next_cursor and next_cursor == cursor:
            raise Invalid("Repeated cursor")
        return Page(items, ids, next_cursor, self.observed, packet.raw)


class Delivery(BaseModel):
    provider: Provider
    stream: str
    at: datetime
    cursor: str | None
    next_cursor: str | None = None
    ids: tuple[str, ...] = ()
    error: str | None = None
    status: int | None = None
    retry_after: int = 0
    payload_hash: str | None = None


class Replay(BaseModel):
    events: list[Delivery]
    digest: str


def run(
    scenario: Scenario, port: int | None = None, since: datetime | None = None
) -> Replay:
    events = []
    issued: dict[tuple[str, str], set[str]] = {}
    for i, s in sorted(enumerate(scenario.steps), key=lambda entry: entry[1].at):
        at = scenario.clock + timedelta(seconds=s.at)
        stream = (s.provider, s.stream)
        if s.cursor and s.cursor not in issued.get(stream, set()):
            raise Invalid("Cursor was never issued")
        adapter = MockConnector(s, i, at, port)
        event = Delivery(provider=s.provider, stream=s.stream, at=at, cursor=s.cursor)
        try:
            page = adapter.page(SELECTORS[s.provider], s.stream, s.cursor)
            event.ids = page.ids
            event.next_cursor = page.next_cursor
            if page.next_cursor:
                issued.setdefault(stream, set()).add(page.next_cursor)
        except (Invalid, Revoked, Limited, Unavailable) as exc:
            event.error = type(exc).__name__.lower()
        if adapter.packet:
            event.status = adapter.packet.status
            event.retry_after = adapter.packet.retry_after
            event.payload_hash = sha256(adapter.packet.raw).hexdigest()
        if since is None or at > since:
            events.append(event)
    payload = json.dumps(
        [event.model_dump(mode="json") for event in events], sort_keys=True
    )
    return Replay(events=events, digest=sha256(payload.encode()).hexdigest())


def replay(name: str, mode: Mode, since: datetime | None = None) -> Replay:
    scenario = load(name)
    if mode == "file":
        return run(scenario, since=since)
    if mode != "http":
        raise Invalid("Unsupported transport")
    with double(scenario.steps) as port:
        return run(scenario, port, since)


def compare(name: str) -> Replay:
    result = replay(name, "file")
    if result != replay(name, "http"):
        raise Invalid(f"Transport mismatch for {name}")
    return result


if __name__ == "__main__":
    for name in sys.argv[1:] or SCENARIOS:
        result = compare(name)
        print(name, len(result.events), result.digest)
