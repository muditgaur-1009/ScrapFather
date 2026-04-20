"""Runtime configuration, read from .env at the repo root."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives at the repo root, three levels above this file:
#   apps/api/scrapfather/config.py -> apps/api -> apps -> repo root
_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    ollama_embed_model: str = "nomic-embed-text"

    # --- Search ---
    searxng_base_url: str = "http://localhost:8888"
    enable_ddgs_fallback: bool = True

    # --- Storage ---
    data_dir: Path = Field(default=_REPO_ROOT / "data")
    db_path: Path = Field(default=_REPO_ROOT / "data" / "scrapfather.db")
    raw_dir: Path = Field(default=_REPO_ROOT / "data" / "raw")

    # --- Research budget ---
    max_sources_per_job: int = 15
    max_scrapes_per_query: int = 4
    max_search_queries: int = 6
    scrape_timeout_sec: int = 30

    # --- HTTP server ---
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    # --- MCP ---
    mcp_fetch_cmd: str = "uvx mcp-server-fetch"
    mcp_duckduckgo_cmd: str = "uvx duckduckgo-mcp-server"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
