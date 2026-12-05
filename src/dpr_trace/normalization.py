"""Strict normalizers. Raw source text is always retained separately."""

import re
from dataclasses import dataclass


_CHAINAGE_PATTERN = re.compile(r"^\s*(\d{1,3})\s*\+\s*(\d{1,3})\s*$")


@dataclass(frozen=True)
class NormalizedChainage:
    raw_text: str
    metres: int
    rule_id: str = "CHAINAGE_KM_PLUS_M_V1"


def normalize_chainage(raw_text: str) -> NormalizedChainage:
    """Convert a `km+metres` chainage such as `136+305` into integer metres."""
    match = _CHAINAGE_PATTERN.fullmatch(raw_text)
    if not match:
        raise ValueError(f"Unsupported chainage format: {raw_text!r}")

    kilometres, metres = (int(value) for value in match.groups())
    if metres >= 1000:
        raise ValueError(f"Chainage metre component must be below 1000: {raw_text!r}")

    return NormalizedChainage(
        raw_text=raw_text,
        metres=kilometres * 1000 + metres,
    )
