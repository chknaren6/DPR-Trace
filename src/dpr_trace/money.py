"""Integer-paise money model — no float anywhere in the money path.

Indian money is exact to the paise. All comparisons and sums in the BOQ
checks happen on integer paise; Decimal is used only to convert cell
values read from the workbook, never binary float arithmetic.

Rounding policy (prototype-owned, documented in r-boq-01.yaml): final
amounts are quantized to the nearest paise with ROUND_HALF_UP;
intermediate products use full Decimal precision. This is standard
Indian accounting rounding — a stated policy, not tuned to any sample.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

PAISE_PER_RUPEE = 100


def _strict_decimal(value: Any) -> Decimal:
    """Convert a workbook value to Decimal without a float detour."""
    if isinstance(value, float):
        raise TypeError(
            "float values are not allowed in the money path — convert the "
            "cell value via Decimal(str(value)) first"
        )
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"cannot parse money value {value!r}") from exc


def to_paise(amount_rupees: Any) -> int:
    """Rupees (Decimal/str/int) → integer paise, half-up."""
    return quantize_to_paise(_strict_decimal(amount_rupees))


def from_paise(paise: int) -> Decimal:
    """Integer paise → Decimal rupees."""
    return Decimal(int(paise)) / Decimal(PAISE_PER_RUPEE)


def quantize_to_paise(amount_rupees: Decimal) -> int:
    """Round Decimal rupees to the nearest whole paise, half-up."""
    return int(
        (amount_rupees * PAISE_PER_RUPEE).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )


def multiply_to_paise(quantity: Any, rate: Any) -> int:
    """quantity × rate at full Decimal precision, then paise half-up."""
    return quantize_to_paise(_strict_decimal(quantity) * _strict_decimal(rate))


def half_unit_paise(displayed_decimals: int | None) -> Decimal:
    """Half the last displayed digit expressed in paise.

    At two displayed decimals the smallest display unit is one paise, so
    half a unit is 0.5 paise — any integer-paise delta is above it.
    Unknown precision yields zero tolerance.
    """
    if displayed_decimals is None:
        return Decimal(0)
    return Decimal("0.5") * Decimal(PAISE_PER_RUPEE) / (Decimal(10) ** displayed_decimals)


def format_inr(paise: int) -> str:
    """Indian digit grouping: 12345678 paise -> 'Rs 1,23,456.78'."""
    sign = "-" if paise < 0 else ""
    paise = abs(int(paise))
    rupees, rem = divmod(paise, PAISE_PER_RUPEE)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"Rs {sign}{digits}.{rem:02d}"
