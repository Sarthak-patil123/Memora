import json
import os
from dataclasses import asdict, dataclass
from hashlib import sha256
from time import monotonic
from typing import Any, ClassVar, Literal, Protocol

from redis import Redis

from app.extraction.contracts import PROMPT, CandidateBatch, Segment


@dataclass(frozen=True)
class Result:
    body: object
    inputs: int
    outputs: int
    finish: str
    reference: str
    latency_ms: int = 0


class Provider(Protocol):
    def structured(self, segment: Segment) -> Result: ...


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class Recorded:
    # Templates use local revision bindings, never a caller-provided provider output.
    recordings: ClassVar[dict[str, tuple[tuple[str, str], ...]]] = {
        digest("Confirm gateway keys before release."): (
            ("task", "Confirm gateway keys before release."),
        ),
        digest(
            "PAY-1 launch is at risk. Hold the release because gateway keys are missing."
        ): (
            ("risk", "PAY-1 launch is at risk."),
            ("rationale", "gateway keys are missing."),
        ),
        digest("Review milestone on December 12. Do not assign an owner yet."): (
            ("milestone", "Review milestone on December 12."),
        ),
        digest("PAY-1 looks fixed. Did the gateway team confirm?"): (
            ("question", "Did the gateway team confirm?"),
        ),
        digest("Waiting on PAY-2"): (("blocker", "Waiting on PAY-2"),),
    }

    def structured(self, segment: Segment) -> Result:
        key = digest(segment.text)
        recording = self.recordings.get(key)
        if recording is None:
            return Result(None, 0, 0, "mock_miss", key)
        items = []
        for kind, quote in recording:
            start = segment.start + segment.text.index(quote)
            span = {
                "revision": segment.revision,
                "start": start,
                "stop": start + len(quote),
                "quote": quote,
            }
            items.append(
                {
                    "kind": kind,
                    "subject": segment.subject,
                    "value": quote,
                    "evidence": [span],
                }
            )
        return Result({"items": items}, 64, 96 * len(items), "stop", key)


def schema() -> dict[str, Any]:
    result = CandidateBatch.model_json_schema()
    union = result["properties"]["items"]["items"]
    # A single wire enum keeps the strict request compact. Revalidate the union locally.
    defs = result["$defs"]
    statement = defs.pop("Statement")
    kinds = statement["properties"]["kind"]["enum"]
    kinds.extend(defs.pop("Reference")["properties"]["kind"]["enum"])
    kinds.append(defs.pop("DateProposal")["properties"]["kind"]["const"])
    union.clear()
    union.update(statement)

    def trim(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("title", None)
            for child in node.values():
                trim(child)

    trim(result)
    return result


@dataclass(frozen=True)
class LLMConfig:
    """Resolved live LLM and embedding configuration."""

    provider: Literal["openai", "gemini"]
    api_key: str
    base_url: str
    chat_model: str
    embedding_model: str
    embedding_dimensions: int


def resolve_llm_config(*, require_external_flag: bool = True) -> LLMConfig | None:
    """Resolve OpenAI-compatible config for OpenAI or Gemini, or None when disabled."""
    if os.getenv("CI"):
        return None
    if require_external_flag and os.getenv("EXTERNAL_AI_ENABLED", "false").lower() not in (
        "true",
        "1",
        "yes",
    ):
        return None
    provider = os.getenv("MODEL_PROVIDER", "mock").lower()
    dims = int(os.getenv("OPENAI_EMBEDDING_DIMENSIONS", "384"))
    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            return None
        return LLMConfig(
            provider="gemini",
            api_key=api_key,
            base_url=os.getenv(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai/",
            ),
            chat_model=os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash"),
            embedding_model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
            embedding_dimensions=dims,
        )
    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            return None
        return LLMConfig(
            provider="openai",
            api_key=api_key,
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            chat_model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4.1-mini"),
            embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            embedding_dimensions=dims,
        )
    return None


@dataclass(frozen=True)
class GPT:
    model: str

    def structured(self, segment: Segment) -> Result:
        from openai import OpenAI

        data = json.dumps(asdict(segment), ensure_ascii=False)
        # Budget conservatively by encoded bytes, including the schema and framing.
        if (
            len(data.encode())
            + len(PROMPT.encode())
            + len(json.dumps(schema()).encode())
            + 300
            > 3000
        ):
            return Result(None, 0, 0, "input_limit", "")
        with Redis.from_url(
            os.environ["EXTRACTION_REDIS_URL"],
            socket_timeout=2,
            socket_connect_timeout=2,
        ) as cache:
            with cache.pipeline() as pipe:
                count = (
                    pipe.incr("memora:extract:rpm")
                    .expire("memora:extract:rpm", 60, nx=True)
                    .execute()[0]
                )
            if count > 5:
                return Result(None, 0, 0, "rate_limit", "")
        cfg = resolve_llm_config(require_external_flag=False)
        api_key = cfg.api_key if cfg else os.environ["OPENAI_API_KEY"]
        base_url = cfg.base_url if cfg else "https://api.openai.com/v1"
        start = monotonic()
        with OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=20,
            max_retries=0,
        ) as client:
            response = client.chat.completions.create(
                model=self.model,
                store=False,
                max_completion_tokens=800,
                messages=[
                    {"role": "system", "content": PROMPT},
                    {"role": "user", "content": data},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "proposals",
                        "strict": True,
                        "schema": schema(),
                    },
                },
            )
        usage = response.usage
        if not usage:
            raise ValueError("missing_meter")
        choice = response.choices[0]
        reason = "refusal" if choice.message.refusal else choice.finish_reason
        try:
            body = json.loads(choice.message.content or "null")
        except ValueError:
            body = None
        return Result(
            body,
            usage.prompt_tokens,
            usage.completion_tokens,
            reason,
            response.id,
            int(1000 * (monotonic() - start)),
        )
