"""LLM + embedder wiring.

CrewAI talks to Ollama via LiteLLM under the hood (`ollama/<model>`).
For embeddings we call the Ollama HTTP API directly.
"""

from __future__ import annotations

from functools import lru_cache

import httpx
from crewai import LLM

from scrapfather.config import get_settings


@lru_cache
def get_llm() -> LLM:
    s = get_settings()
    return LLM(
        model=f"ollama/{s.ollama_model}",
        base_url=s.ollama_base_url,
        temperature=0.2,
    )


class OllamaEmbedder:
    """Minimal sync embedder using the Ollama /api/embeddings endpoint."""

    def __init__(self, base_url: str, model: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = httpx.Client(timeout=60.0)

    def embed(self, text: str) -> list[float]:
        resp = self._client.post(
            f"{self._base_url}/api/embeddings",
            json={"model": self._model, "prompt": text},
        )
        resp.raise_for_status()
        data = resp.json()
        return list(data["embedding"])

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]

    def close(self) -> None:
        self._client.close()


@lru_cache
def get_embedder() -> OllamaEmbedder:
    s = get_settings()
    return OllamaEmbedder(s.ollama_base_url, s.ollama_embed_model)
