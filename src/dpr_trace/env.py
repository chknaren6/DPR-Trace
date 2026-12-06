"""Load ``.env`` once for all entry points (app + scripts).

Keys are read from the environment, never from code. A ``.env`` file is
convenience only — real environment variables always win (``override=False``).
"""

from __future__ import annotations

import os
from pathlib import Path

_loaded = False
_llm_error = ""


def load_env() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    for root in (Path.cwd(), *Path(__file__).resolve().parents):
        candidate = root / ".env"
        if candidate.is_file():
            load_dotenv(candidate, override=False)
            return
    load_dotenv(override=False)


def set_llm_error(message: str) -> None:
    """Providers record fallback reasons here; ``llm_status`` shows them.

    A provider that cannot initialise or is swapped for the deterministic
    narrator explains why through this slot — the UI never pretends a
    deterministic draft is an LLM output.
    """
    global _llm_error
    _llm_error = message


def llm_status() -> dict[str, object]:
    """Snapshot of narration configuration for the sidebar status card.

    Returns provider/model names, whether a key is configured (never the
    key itself) and the reason narration is deterministic, if it is.
    """
    load_env()
    requested = (os.environ.get("LLM_PROVIDER") or "").strip().casefold()
    gemini_key = bool(os.environ.get("GEMINI_API_KEY"))
    openai_key = bool(os.environ.get("OPENAI_API_KEY"))
    if requested in ("", "auto"):
        if gemini_key:
            provider = "gemini"
        elif openai_key:
            provider = "openai"
        else:
            provider = "deterministic"
    else:
        provider = requested

    key_present = False
    if provider == "gemini":
        model = (
            os.environ.get("LLM_MODEL")
            or os.environ.get("GEMINI_MODEL")
            or "gemini-3.5-flash-lite"
        )
        key_present = gemini_key
    elif provider == "openai":
        model = os.environ.get("LLM_MODEL") or "gpt-4o-mini"
        key_present = openai_key
    elif provider == "ollama":
        model = os.environ.get("OLLAMA_MODEL") or "llama3.1"
        key_present = True  # local endpoint, no key material
    else:
        provider = "deterministic"
        model = "templates"

    error = _llm_error
    if provider == "gemini" and not gemini_key:
        error = error or "GEMINI_API_KEY missing"
    elif provider == "openai" and not openai_key:
        error = error or "OPENAI_API_KEY missing"
    elif provider == "deterministic" and not _llm_error:
        error = (
            "no LLM key configured — set GEMINI_API_KEY or OPENAI_API_KEY "
            "to enable LLM narration"
        )
    llm_active = provider in ("gemini", "openai", "ollama") and not error
    return {
        "provider": provider,
        "model": model,
        "key_present": key_present,
        "mode": "llm" if llm_active else "deterministic",
        "error": error,
    }
