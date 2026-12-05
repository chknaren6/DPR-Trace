"""Keep sample-specific expected values and locations out of production code."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SourceHardcodingGuardTest(unittest.TestCase):
    def test_sample_chainages_and_table_labels_are_not_in_source(self) -> None:
        forbidden = (
            "121325", "136305", "140305", "121+325", "136+305", "140+305",
            "Table 6-9", "Table 6-11",
            "NH-753B", "NH 753B",
        )
        for source_path in (ROOT / "src").rglob("*.py"):
            source = source_path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, source, f"{token!r} is hardcoded in {source_path}")


if __name__ == "__main__":
    unittest.main()
