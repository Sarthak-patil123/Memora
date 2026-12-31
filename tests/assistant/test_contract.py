from app.assistant.answer import UNCERTAIN, Claim, validate


def test_unsupported_closure():
    supported = Claim(
        text="PAY-1 is Blocked.",
        label="confirmed",
        citation_ids=["a"],
        as_of="2026-12-01T09:01:00Z",
    )
    assert validate([supported], [supported], {"a"}).claims == [supported]
    invented = supported.model_copy(update={"text": "PAY-1 is resolved."})
    rejected = validate([invented], [supported], {"a"})
    assert (
        not rejected.claims
        and "not confirmed in the available records" in rejected.gaps[0]
    )
    assert validate([supported], [supported], set()).gaps == [UNCERTAIN]


def test_context_limits():
    from app.assistant.answer import NARROW

    claim = Claim(
        text="a " * 701,
        label="quoted",
        citation_ids=["a"],
        as_of="2026-12-01T09:01:00Z",
    )
    assert validate([claim], [claim], {"a"}).gaps == [NARROW]
    ids = [str(i) for i in range(9)]
    wide = claim.model_copy(update={"text": "test", "citation_ids": ids})
    assert validate([wide], [wide], set(ids)).gaps == [NARROW]


def test_live_assistant_grounding_rejects_unauthorized_citations(monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace as Row
    from uuid import uuid4

    from app.assistant import answer

    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "true")
    monkeypatch.setenv("ALLOW_PAID_ASSISTANT", "yes")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-only")
    monkeypatch.delenv("CI", raising=False)

    cid = str(uuid4())
    now = datetime.now(UTC)
    sources = {
        cid: Row(
            id=cid,
            excerpt="PAY-102 passed load tests at 620 RPS.",
            event_at=now,
            stable_key="PAY-102",
        )
    }
    fallback = [answer.quote(sources[cid])]

    # 1. Valid synthesized claim with authorized citation ID succeeds
    monkeypatch.setattr(
        answer,
        "_openai_answer",
        lambda question, context, model, api_key: {
            "claims": [
                {
                    "text": "PAY-102 passed load tests at 620 RPS.",
                    "label": "confirmed",
                    "citation_ids": [cid],
                    "as_of": now.isoformat(),
                }
            ],
            "gaps": [],
        },
    )
    res = answer.synthesize_grounded("Did PAY-102 pass load testing?", sources, fallback)
    assert len(res.claims) == 1
    assert res.claims[0].citation_ids == [cid]

    # 2. Synthesized claim with unauthorized citation ID falls back to extractive quotes
    monkeypatch.setattr(
        answer,
        "_openai_answer",
        lambda question, context, model, api_key: {
            "claims": [
                {
                    "text": "Fabricated claim.",
                    "label": "confirmed",
                    "citation_ids": [str(uuid4())],
                    "as_of": now.isoformat(),
                }
            ],
            "gaps": [],
        },
    )
    res_fallback = answer.synthesize_grounded(
        "Did PAY-102 pass load testing?", sources, fallback
    )
    assert res_fallback.claims == fallback


def test_gemini_assistant_uses_gemini_key(monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace as Row
    from uuid import uuid4

    from app.assistant import answer

    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "true")
    monkeypatch.setenv("ALLOW_PAID_ASSISTANT", "yes")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-only")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CI", raising=False)

    cid = str(uuid4())
    now = datetime.now(UTC)
    sources = {cid: Row(id=cid, excerpt="PAY-101 ready.", event_at=now, stable_key="PAY-101")}
    fallback = [answer.quote(sources[cid])]
    called: list[str] = []

    def fake_call(question, context, model, api_key, base_url=None):
        called.append(f"{api_key}@{base_url}")
        return {
            "claims": [
                {
                    "text": "PAY-101 is ready.",
                    "label": "confirmed",
                    "citation_ids": [cid],
                    "as_of": now.isoformat(),
                }
            ],
            "gaps": [],
        }

    monkeypatch.setattr(answer, "_openai_answer", fake_call)
    res = answer.synthesize_grounded("Status of PAY-101?", sources, fallback)
    assert len(res.claims) == 1
    assert called and "AIza-test-only" in called[0] and "generativelanguage.googleapis.com" in called[0]
