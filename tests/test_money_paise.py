"""Integer-paise money tests — the audit trail for money correctness."""

from __future__ import annotations

import unittest
from decimal import Decimal

from dpr_trace.money import (
    format_inr,
    from_paise,
    half_unit_paise,
    multiply_to_paise,
    quantize_to_paise,
    to_paise,
)
from dpr_trace.rules.severity_policy import stated_total_severity


class MoneyConversionTest(unittest.TestCase):
    def test_to_paise(self) -> None:
        self.assertEqual(to_paise(Decimal("123.45")), 12345)
        self.assertEqual(to_paise(Decimal("0.01")), 1)
        self.assertEqual(to_paise("2356525538.45"), 235652553845)
        self.assertEqual(to_paise(0), 0)

    def test_from_paise_roundtrip(self) -> None:
        self.assertEqual(from_paise(12345), Decimal("123.45"))
        self.assertEqual(to_paise(from_paise(235652553847)), 235652553847)

    def test_float_rejected(self) -> None:
        with self.assertRaises(TypeError):
            to_paise(0.1)
        with self.assertRaises(TypeError):
            multiply_to_paise(1.5, "100")

    def test_multiply_to_paise_half_up(self) -> None:
        self.assertEqual(
            multiply_to_paise(Decimal("10.5"), Decimal("123.45")), 129623
        )
        self.assertEqual(multiply_to_paise(Decimal("1"), Decimal("0.005")), 1)
        self.assertEqual(multiply_to_paise("0.1", "3"), 30)

    def test_sum_exact_no_float_drift(self) -> None:
        # The classic float trap: 0.1 + 0.2 != 0.3 in binary float.
        parts = [to_paise("0.10"), to_paise("0.20")]
        self.assertEqual(sum(parts), to_paise("0.30"))
        rows = [
            multiply_to_paise(Decimal("3"), Decimal("10.10")),
            multiply_to_paise(Decimal("2"), Decimal("20.20")),
            multiply_to_paise(Decimal("1"), Decimal("0.005")),
        ]
        self.assertEqual(sum(rows), 3030 + 4040 + 1)

    def test_quantize_half_up(self) -> None:
        self.assertEqual(quantize_to_paise(Decimal("1.005")), 101)
        self.assertEqual(quantize_to_paise(Decimal("1.004")), 100)

    def test_format_inr_indian_grouping(self) -> None:
        self.assertEqual(format_inr(100), "Rs 1.00")
        self.assertEqual(format_inr(12345678), "Rs 1,23,456.78")
        self.assertEqual(format_inr(100000000), "Rs 10,00,000.00")
        self.assertEqual(format_inr(235652553845), "Rs 2,35,65,25,538.45")
        self.assertEqual(format_inr(-250), "Rs -2.50")

    def test_half_unit_paise(self) -> None:
        self.assertEqual(half_unit_paise(2), Decimal("0.5"))
        self.assertEqual(half_unit_paise(0), Decimal("0.5") * 100)
        self.assertEqual(half_unit_paise(None), Decimal(0))


class MaterialityTierTest(unittest.TestCase):
    def test_severity_from_config_cap(self) -> None:
        cap = 100  # mirrors config materiality_cap_paise
        self.assertEqual(stated_total_severity(2, cap), "Minor")
        self.assertEqual(stated_total_severity(100, cap), "Minor")
        self.assertEqual(stated_total_severity(101, cap), "Major")
        self.assertEqual(stated_total_severity(15000, cap), "Major")

    def test_config_carries_the_cap(self) -> None:
        from pathlib import Path

        import yaml

        config = yaml.safe_load(
            Path("config/rules/r-boq-02.yaml").read_text()
        )
        self.assertIn("materiality_cap_paise", config)
        self.assertIsInstance(config["materiality_cap_paise"], int)


if __name__ == "__main__":
    unittest.main()
