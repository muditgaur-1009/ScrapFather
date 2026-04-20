"""Input type detection: is the user's input a URL or a research topic?

This is used by both the frontend (JS mirror) and the backend Consigliere.
The backend is the source of truth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

# A deliberately broad regex: we want to catch any pasted URL, even without
# the scheme (e.g. "www.example.com/page").
_URL_RE = re.compile(
    r"""^
        (?:https?://)?          # optional scheme
        (?:www\.)?              # optional www
        [a-z0-9.-]{2,}          # hostname
        (?:\.[a-z]{2,8})        # TLD
        (?:[:/][^\s]*)?         # optional path/port
    $""",
    re.VERBOSE | re.IGNORECASE,
)

_KNOWN_TLDS = {
    "com", "org", "net", "edu", "gov", "io", "ai", "co", "uk", "de",
    "fr", "jp", "cn", "ru", "br", "in", "au", "ca", "it", "es", "nl",
    "se", "no", "fi", "pl", "ch", "be", "at", "nz", "sg", "hk",
    "info", "biz", "tech", "dev", "app", "wiki",
}


def is_url(text: str) -> bool:
    """Return True if `text` looks like a URL the agent should scrape directly."""
    text = text.strip()
    # Quick sanity: no spaces in a URL
    if " " in text:
        return False
    # Explicit scheme → definitely a URL
    if re.match(r"^https?://", text, re.IGNORECASE):
        return True
    # Try to parse it
    try:
        parsed = urlparse(text if "://" in text else f"https://{text}")
        parts = parsed.hostname.rsplit(".", 1) if parsed.hostname else []
        if parts and parts[-1].lower() in _KNOWN_TLDS and len(parts[0]) >= 2:
            return True
    except Exception:  # noqa: BLE001
        pass
    # Fallback: broad regex
    return bool(_URL_RE.match(text))


def normalise_url(text: str) -> str:
    """Ensure the URL has a scheme."""
    text = text.strip()
    if not re.match(r"^https?://", text, re.IGNORECASE):
        return f"https://{text}"
    return text


@dataclass
class DetectedInput:
    raw: str
    input_type: str          # "url" | "query"
    topic: str               # for queries: the raw string; for URLs: the URL
    seed_url: str | None     # set only when input_type == "url"


def detect_input(raw: str) -> DetectedInput:
    raw = raw.strip()
    if is_url(raw):
        url = normalise_url(raw)
        return DetectedInput(raw=raw, input_type="url", topic=url, seed_url=url)
    return DetectedInput(raw=raw, input_type="query", topic=raw, seed_url=None)
