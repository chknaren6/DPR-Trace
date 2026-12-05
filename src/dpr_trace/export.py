"""Portable Review Package serialization."""

import json
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "dpr-trace-review-package-v1.0"


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def build_review_package(
    project_reference: str | None,
    run: Any,
    source_files: list[Any],
    results: list[Any],
    findings: list[Any],
    evidence: list[Any],
    review_events: list[Any],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "project_reference": project_reference,
        "run": _jsonable(run),
        "source_files": _jsonable(source_files),
        "check_results": _jsonable(results),
        "findings": _jsonable(findings),
        "evidence": _jsonable(evidence),
        "review_events": _jsonable(review_events),
    }


def write_json_package(package: dict[str, Any], destination: str | Path) -> None:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
