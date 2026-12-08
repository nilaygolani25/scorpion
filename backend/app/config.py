from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, List, Mapping
from dotenv import dotenv_values, load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = BACKEND_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH, override=False)

DATA_DIR = BACKEND_ROOT / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CALL_DIR = UPLOADS_DIR / "call"
PUT_DIR = UPLOADS_DIR / "put"
QUERIES_DIR = UPLOADS_DIR / "queries"
QDRANT_DIR = DATA_DIR / "qdrant"
DB_PATH = DATA_DIR / "scorpian.db"

for directory in (DATA_DIR, UPLOADS_DIR, CALL_DIR, PUT_DIR, QUERIES_DIR, QDRANT_DIR):
    directory.mkdir(parents=True, exist_ok=True)

_GEMINI_PLACEHOLDERS = {"your_google_ai_studio_api_key_here"}
_OPENAI_PLACEHOLDERS = {"your_openai_api_key_here", "your_openrouter_api_key_here"}


def parse_api_key_list(raw_value: str, placeholders: set[str] | None = None) -> List[str]:
    """Split a comma/newline/semicolon separated key string into clean, ordered keys."""
    ignored = placeholders or set()
    keys: List[str] = []
    for part in re.split(r"[,;\r\n]+", raw_value or ""):
        cleaned = part.strip().strip('"').strip("'")
        if not cleaned or cleaned in ignored:
            continue
        if cleaned not in keys:
            keys.append(cleaned)
    return keys


def _extract_keys_from_mapping(
    source: Mapping[str, str | None],
    prefixes: tuple[str, ...],
    placeholders: set[str],
) -> List[str]:
    ordered: List[str] = []

    def _add_from_raw(raw: str) -> None:
        for k in parse_api_key_list(raw, placeholders=placeholders):
            if k not in ordered:
                ordered.append(k)

    for prefix in prefixes:
        _add_from_raw(source.get(prefix) or "")
        _add_from_raw(source.get(f"{prefix}S") or "")

        # Collect numbered keys like PREFIX_1, PREFIX_2, ... in numeric order
        numbered: List[tuple[int, str]] = []
        pattern = re.compile(rf"^{re.escape(prefix)}_(\d+)$")
        for env_name, env_val in source.items():
            match = pattern.match(env_name)
            if match and env_val:
                numbered.append((int(match.group(1)), env_val))
        for _, env_val in sorted(numbered, key=lambda item: item[0]):
            _add_from_raw(env_val)

    return ordered


def _collect_env_keys(prefixes: tuple[str, ...], placeholders: set[str]) -> List[str]:
    # Prefer keys explicitly defined inside backend/.env so stale OS/process env vars never shadow .env edits
    if ENV_PATH.exists():
        dotenv_map = dotenv_values(ENV_PATH)
        file_keys = _extract_keys_from_mapping(dotenv_map, prefixes, placeholders)
        if file_keys:
            return file_keys

    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return _extract_keys_from_mapping(os.environ, prefixes, placeholders)


def get_gemini_api_keys() -> List[str]:
    """Return all configured Google AI Studio / Gemini API keys in priority order."""
    return _collect_env_keys(("GEMINI_API_KEY",), _GEMINI_PLACEHOLDERS)


def get_gemini_api_key() -> str:
    """Return primary GEMINI_API_KEY from environment (or reload .env if updated)."""
    keys = get_gemini_api_keys()
    return keys[0] if keys else ""


def get_openai_api_keys() -> List[str]:
    """Return all configured OpenAI / OpenRouter API keys in priority order."""
    return _collect_env_keys(("OPENAI_API_KEY", "OPENROUTER_API_KEY"), _OPENAI_PLACEHOLDERS)


def get_openai_api_key() -> str:
    """Return primary OPENAI_API_KEY / OPENROUTER_API_KEY from environment."""
    keys = get_openai_api_keys()
    return keys[0] if keys else ""


def get_admin_credentials() -> tuple[str, str]:
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    username = (os.getenv("ADMIN_USERNAME") or "scorpian").strip()
    password = (os.getenv("ADMIN_PASSWORD") or "n737").strip()
    return username, password


def get_jwt_secret() -> str:
    return (os.getenv("JWT_SECRET") or "scorpian-local-secret-key-change-me").strip()


def get_embedding_model() -> str:
    return (os.getenv("EMBEDDING_MODEL") or "gemini-embedding-2").strip()


def get_vision_model() -> str:
    return (os.getenv("VISION_MODEL") or "gpt-4.1").strip()


def get_embedding_dim() -> int:
    try:
        return int(os.getenv("EMBEDDING_DIM") or "1536")
    except ValueError:
        return 1536


def get_qdrant_config() -> dict[str, Any]:
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    url = (os.getenv("QDRANT_URL") or "").strip()
    api_key = (os.getenv("QDRANT_API_KEY") or "").strip()
    if url.startswith("https://your-cluster-id"):
        url = ""
    if api_key == "your_qdrant_cloud_api_key_here":
        api_key = ""
    require_cloud = (os.getenv("QDRANT_REQUIRE_CLOUD") or "true").strip().lower() in ("1", "true", "yes")
    return {
        "url": url,
        "api_key": api_key,
        "collection": (os.getenv("QDRANT_COLLECTION") or "scorpian_patterns").strip(),
        "require_cloud": require_cloud,
    }
