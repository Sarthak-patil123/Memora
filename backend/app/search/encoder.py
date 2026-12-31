"""Offline term-document encoder fitted to a pinned synthetic domain corpus."""

import math
import re
from collections.abc import Iterator, Sequence
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

DIM = 384
TOKEN = re.compile(r"\w+(?:[-.]\w+)*|[^\s\w]")
CORPUS = "1f996e43da26a929f94f1f53205fb9fb18bc4ca70bd17a0ba6a92934575ee00d"
MANIFEST = sha256(
    f"term-doc-v2/{CORPUS}/{TOKEN.pattern}/384/300/40/parser1".encode()
).hexdigest()


def split(body: str) -> Iterator[tuple[int, int]]:
    tokens = list(TOKEN.finditer(body))
    for i in range(0, len(tokens), 260):
        end = i + 300
        yield (
            tokens[i].start() if i else 0,
            len(body) if end >= len(tokens) else tokens[end - 1].end(),
        )
        if end >= len(tokens):
            break


@lru_cache(maxsize=1)
def weights() -> dict[str, list[tuple[int, float]]]:
    corpus = Path(__file__).with_name("training.txt").read_text(encoding="utf8").strip()
    if sha256(corpus.encode()).hexdigest() != CORPUS:
        raise ValueError("Unknown encoder weights")
    documents = [set(line.split()) for line in corpus.splitlines()]
    result = {}
    for term in set.union(*documents):
        positions = [i for i, doc in enumerate(documents) if term in doc]
        idf = math.log((len(documents) + 1) / (1 + len(positions)))
        result[term] = [(i, idf / math.sqrt(len(positions))) for i in positions]
    return result


def checked(vector: Sequence[float], manifest: str) -> list[float]:
    if manifest != MANIFEST:
        raise ValueError("retired encoder")
    if len(vector) != DIM or not all(map(math.isfinite, vector)) or not any(vector):
        raise ValueError("Invalid vector")
    return list(vector)


def features(text: str) -> list[str]:
    """Exact terms and learned document IDs guard against residual hash collisions."""
    table = weights()
    terms = {
        term
        for term in TOKEN.findall(text.casefold())
        if any(c.isalnum() for c in term)
    }
    return sorted(
        terms | {f"topic:{pos}" for term in terms for pos, _ in table.get(term, [])}
    )


def encode(text: str) -> list[float]:
    table = weights()
    vector = [0.0] * DIM
    for term in sorted(set(TOKEN.findall(text.casefold()))):
        for pos, value in table.get(term, []):
            vector[pos] += value
        residual = int.from_bytes(sha256(term.encode()).digest()[:4])
        vector[64 + residual % (DIM - 64)] += 1.0
    norm = math.hypot(*vector) or 1
    return checked([v / norm for v in vector], MANIFEST)


def active_manifest() -> str:
    """Return the active embedding manifest hash for the configured provider."""
    from app.ai.providers import resolve_llm_config

    cfg = resolve_llm_config()
    if cfg is None:
        return MANIFEST
    return sha256(
        f"{cfg.provider}/{cfg.embedding_model}/{cfg.embedding_dimensions}/parser1".encode()
    ).hexdigest()


def _openai_embed(
    text: str, model: str, dims: int, api_key: str, base_url: str | None = None
) -> Any:
    from openai import OpenAI

    with OpenAI(
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        timeout=20,
        max_retries=0,
    ) as client:
        return client.embeddings.create(model=model, input=text, dimensions=dims)


def embed(text: str) -> list[float]:
    """Generate a normalized embedding vector using the live provider when enabled, else local."""
    from app.ai.providers import resolve_llm_config

    cfg = resolve_llm_config()
    if cfg is None:
        return encode(text)
    response = _openai_embed(
        text,
        cfg.embedding_model,
        cfg.embedding_dimensions,
        cfg.api_key,
        base_url=cfg.base_url,
    )
    vector = list(response.data[0].embedding)
    if len(vector) != DIM or not all(map(math.isfinite, vector)) or not any(vector):
        raise ValueError("Invalid embedding vector")
    return vector
