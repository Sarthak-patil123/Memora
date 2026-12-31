"""Offline label comparisons. Callers bind allowed IDs from the authorization oracle."""

from collections import Counter
from dataclasses import dataclass
from math import isfinite
from statistics import median


@dataclass(frozen=True)
class Case:
    category: str
    expected: dict[str, frozenset[str]]
    allowed: frozenset[str]
    abstain: bool = False


@dataclass(frozen=True)
class Prediction:
    claims: dict[str, tuple[str, ...]]
    abstained: bool = False


def score(run: list[tuple[Case, Prediction]]) -> dict[str, int]:
    if not run:
        raise ValueError("empty run")
    totals = Counter(
        cases=len(run),
        correct=0,
        complete=0,
        claims=0,
        covered=0,
        supported=0,
        references=0,
        valid=0,
    )
    for case, result in run:
        if any(not ids or not ids <= case.allowed for ids in case.expected.values()):
            raise ValueError("invalid labels")
        complete = set(case.expected) == set(result.claims)
        exact = (
            set(case.expected) == set(result.claims)
            and case.abstain == result.abstained
        )
        for claim, refs in result.claims.items():
            if not set(refs) <= case.allowed:
                raise ValueError("unauthorized citation")
            expected = case.expected.get(claim, frozenset())
            supported = (
                bool(refs) and set(refs) == expected and len(set(refs)) == len(refs)
            )
            complete &= supported
            exact &= supported
            totals.update(
                claims=1,
                covered=int(bool(refs)),
                supported=int(supported),
                references=len(refs),
                valid=sum(r in expected for r in refs),
            )
        totals["complete"] += int(complete)
        totals["correct"] += int(exact)
    return dict(totals)


def onboarding(pairs: list[tuple[str, float, bool, float, bool]]) -> dict:
    """Order, raw seconds, raw correct, assisted seconds, assisted correct. No identities."""
    orders = Counter(row[0] for row in pairs)
    if set(orders) - {"AB", "BA"} or any(
        type(seconds) not in (int, float)
        or not isfinite(seconds)
        or seconds <= 0
        or not isinstance(correct, bool)
        for _, raw, raw_ok, assisted, assisted_ok in pairs
        for seconds, correct in ((raw, raw_ok), (assisted, assisted_ok))
    ):
        raise ValueError("invalid trial")
    result = {
        "participants": len(pairs),
        "balanced": bool(pairs) and orders["AB"] == orders["BA"],
        "orders": dict(orders),
    }
    for name, index in [("raw", 1), ("assisted", 3)]:
        valid = [r[index] for r in pairs if r[index + 1]]
        result[name] = {
            "correct": len(valid),
            "accuracy": len(valid) / len(pairs) if pairs else None,
            "median_seconds": median(valid) if valid else None,
        }
    return result
