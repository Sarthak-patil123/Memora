import pytest

from .scoring import Case, Prediction, score


def test_unauthorized_citation():
    case = Case("status", {"Done": frozenset({"a"})}, frozenset({"a"}))
    assert score([(case, Prediction({"Done": ("a",)}))])["correct"] == 1
    with pytest.raises(ValueError, match="unauthorized"):
        score([(case, Prediction({"Done": ("a", "foreign")}))])


def test_score_controls():
    case = Case("status", {"Done": frozenset({"a"})}, frozenset({"a", "b"}))
    for result in [
        Prediction({}),
        Prediction({"Done": ()}),
        Prediction({"Done": ("b",)}),
        Prediction({"Other": ("a",)}),
    ]:
        assert score([(case, result)])["correct"] == 0
    with pytest.raises(ValueError):
        score([])


def test_counterbalance():
    from .scoring import onboarding

    assert onboarding([])["raw"]["median_seconds"] is None
    assert not onboarding([])["balanced"]
    for invalid in (float("nan"), float("inf"), True, -1, 0):
        with pytest.raises(ValueError):
            onboarding([("AB", 10, True, invalid, True)])
    with pytest.raises(ValueError):
        onboarding([("BA", 10, "false", 10, True)])
    comparison = onboarding([("AB", 20, True, 10, True), ("BA", 15, False, 14, True)])
    assert comparison["balanced"] and comparison["raw"]["correct"] == 1
    assert comparison["assisted"]["median_seconds"] == 12
    assert comparison["raw"]["accuracy"] == 0.5
    assert comparison["assisted"]["accuracy"] == 1
    assert onboarding([])["raw"]["accuracy"] is None
