"""Load ``.env`` once for all entry points (app + scripts).

Keys are read from the environment, never from code. A ``.env`` file is
convenience only — real environment variables always win (``override=False``).
"""

from __future__ import annotations

from pathlib import Path

_loaded = False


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
