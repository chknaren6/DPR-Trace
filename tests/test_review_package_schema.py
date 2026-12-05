"""Portable package export fails closed on invalid schema instances."""

import unittest

from dpr_trace.export import validate_review_package


class ReviewPackageSchemaTest(unittest.TestCase):
    def test_schema_version_is_required(self) -> None:
        with self.assertRaises(ValueError):
            validate_review_package({"schema_version": "wrong"})


if __name__ == "__main__":
    unittest.main()
