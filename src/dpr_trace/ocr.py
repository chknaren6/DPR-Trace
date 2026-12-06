"""Experimental OCR path — honest stub, never auto-confirms.

Tesseract is optional. When it is absent the function abstains rather
than guessing; when it runs, output is quality-gated LOW and must be
confirmed by an officer before it can inform any check.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any


def _tesseract_cmd() -> str | None:
    """Resolve the tesseract binary: env override first, then PATH."""
    configured = os.environ.get("DPR_TRACE_TESSERACT_CMD")
    if configured:
        return configured if Path(configured).is_file() else None
    return shutil.which("tesseract")


def ocr_available() -> tuple[bool, str]:
    """Report whether the OCR path can run on this machine."""
    try:
        import pytesseract  # noqa: PLC0415, F401
    except ImportError:
        return False, "pytesseract is not installed in this environment"
    if not _tesseract_cmd():
        return False, "tesseract binary not found on PATH"
    return True, "tesseract available"


def ocr_crop(image_path: str | Path) -> dict[str, Any]:
    """OCR a drawing crop. Returns text + confidence, or an abstention."""
    available, reason = ocr_available()
    if not available:
        return {
            "status": "NOT_ASSESSED",
            "reason": reason,
            "text": None,
            "confidence": None,
            "quality": "LOW",
        }
    import pytesseract  # noqa: PLC0415

    cmd = _tesseract_cmd()
    if not cmd:
        return {
            "status": "NOT_ASSESSED",
            "reason": "tesseract binary not found on PATH",
            "text": None,
            "confidence": None,
            "quality": "LOW",
        }
    try:
        from PIL import Image  # noqa: PLC0415

        pytesseract.pytesseract.tesseract_cmd = cmd
        data = pytesseract.image_to_data(
            Image.open(str(image_path)), output_type=pytesseract.Output.DICT
        )
        words = [w for w in data["text"] if w.strip()]
        confidences = [
            int(c) for w, c in zip(data["text"], data["conf"], strict=False)
            if w.strip() and int(c) >= 0
        ]
        return {
            "status": "OCR_COMPLETE",
            "reason": (
                "OCR output is provisional — officer must confirm before "
                "it informs any check"
            ),
            "text": " ".join(words),
            "confidence": (
                round(sum(confidences) / len(confidences), 1)
                if confidences
                else 0.0
            ),
            "quality": "LOW",
        }
    except Exception as exc:  # unreadable crop, bad image, tesseract error
        return {
            "status": "NOT_ASSESSED",
            "reason": f"OCR failed: {exc}",
            "text": None,
            "confidence": None,
            "quality": "LOW",
        }
