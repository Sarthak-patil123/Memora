"""Pure field fold. Input order has no semantic meaning."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations, groupby


@dataclass(frozen=True)
class Fact:
    id: str
    field: str
    value: str | None
    at: datetime
    origin: str
    verified: bool = False
    sequence: int = 0


@dataclass(frozen=True)
class Interval:
    field: str
    start: datetime
    stop: datetime | None
    value: str | None
    label: str
    basis: tuple[str, ...]


def reduce_history(
    events: Iterable[Fact],
) -> tuple[list[Interval], list[tuple[str, str]]]:
    facts = sorted(events, key=lambda f: (f.field, f.at, f.id))
    versions = []
    conflicts = set()
    for field, stream in groupby(facts, key=lambda f: f.field):
        groups = [
            (at, list(group)) for at, group in groupby(stream, key=lambda f: f.at)
        ]
        formal: list[Fact] = []
        pending: list[Fact] = []
        for index, (at, group) in enumerate(groups):
            stop = groups[index + 1][0] if index + 1 < len(groups) else None
            authority = [f for f in group if f.origin in ("jira", "human")]
            previous = [f for f in formal if f.origin == "human"]
            if authority:
                formal = authority
            reports = [f for f in group if f.origin == "report"]
            if field == "status":
                if any(
                    f.value in ("Done", "Closed", "Reopened") or f.origin == "human"
                    for f in authority
                ):
                    pending = []
                if reports:
                    pending = reports
                reports = pending
            pool = formal or group
            corrections = [f for f in pool if f.origin == "human"]
            if corrections:
                pool = [max(corrections, key=lambda f: (f.sequence, f.id))]
            disputed = False
            if previous and authority and not corrections:
                last = max(previous, key=lambda f: (f.sequence, f.id))
                for source in authority:
                    if source.value != last.value:
                        conflicts.add(
                            (min(last.id, source.id), max(last.id, source.id))
                        )
                        disputed = True
            for a, b in combinations(
                sorted(set(pool + reports), key=lambda f: f.id), 2
            ):
                if a.value != b.value and a.origin != "human" and b.origin != "human":
                    conflicts.add((a.id, b.id))
                    disputed = True
            value = pool[0].value if len({f.value for f in pool}) == 1 else None
            label = "confirmed" if formal else "inferred"
            if field == "owner" and not all(f.verified for f in pool):
                value = None
                label = "unverified"
            if field == "blocker":
                label = "potentially unresolved"
            if field == "old_deadline":
                label = "outdated"
            if disputed:
                label = "conflicting"
            versions.append(
                Interval(
                    field,
                    at,
                    stop,
                    value,
                    label,
                    tuple(sorted({f.id for f in pool + reports})),
                )
            )
    return versions, sorted(conflicts)
