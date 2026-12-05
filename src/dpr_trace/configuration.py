"""Load and validate the manifests and rule packs used by a validation run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


class ConfigurationError(ValueError):
    """Raised when a manifest is incomplete or internally inconsistent."""


def load_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ConfigurationError(f"Expected a JSON object in {path}")
    return data


def load_yaml(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ConfigurationError(f"Expected a YAML mapping in {path}")
    return data


def load_validation_configuration(
    source_manifest_path: str | Path,
    scope_manifest_path: str | Path,
    rule_pack_path: str | Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    sources = load_json(source_manifest_path)
    scope = load_yaml(scope_manifest_path)
    rule = load_yaml(rule_pack_path)
    validate_configuration(sources, scope, rule)
    return sources, scope, rule


def load_boq_rule(path: str | Path) -> dict[str, Any]:
    return load_yaml(path)


def validate_configuration(
    source_manifest: dict[str, Any],
    scope_manifest: dict[str, Any],
    rule_pack: dict[str, Any],
) -> None:
    source_records = source_manifest.get("sources")
    if not isinstance(source_records, list) or not source_records:
        raise ConfigurationError("Source manifest must contain a non-empty sources list")
    sources_by_id = {item.get("source_id"): item for item in source_records}
    if None in sources_by_id or len(sources_by_id) != len(source_records):
        raise ConfigurationError("Source IDs must be present and unique")
    for source_id, item in sources_by_id.items():
        digest = str(item.get("sha256", ""))
        if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest.lower()):
            raise ConfigurationError(f"Source {source_id!r} has an invalid SHA-256")
        if int(item.get("page_count", 0)) < 1 or not item.get("file_name"):
            raise ConfigurationError(f"Source {source_id!r} needs a filename and positive page count")
    all_source_ids = set(sources_by_id)
    for item in source_manifest.get("inventory", []):
        source_id = item.get("source_id")
        digest = str(item.get("sha256", ""))
        if not source_id or source_id in all_source_ids:
            raise ConfigurationError("Inventory source IDs must be present and globally unique")
        if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest.lower()):
            raise ConfigurationError(f"Inventory item {source_id!r} has an invalid SHA-256")
        if not isinstance(item.get("sheet_names"), list):
            raise ConfigurationError(f"Inventory item {source_id!r} must record worksheet names")
        all_source_ids.add(source_id)

    boq_scope = scope_manifest.get("boq_check")
    if boq_scope and boq_scope.get("source_inventory_id") not in all_source_ids:
        raise ConfigurationError("BOQ scope references an unknown inventory source")

    role_sources = scope_manifest.get("source_ids_by_role", {})
    for role, source_id in role_sources.items():
        if source_id not in sources_by_id:
            raise ConfigurationError(f"Scope role {role!r} references unknown source {source_id!r}")
        if sources_by_id[source_id].get("role") != role:
            raise ConfigurationError(f"Source role mismatch for {source_id!r}")

    tables = scope_manifest.get("tables")
    if not isinstance(tables, list) or not tables:
        raise ConfigurationError("Scope manifest must contain a non-empty tables list")
    table_ids = {table.get("table_id") for table in tables}
    if None in table_ids or len(table_ids) != len(tables):
        raise ConfigurationError("Table IDs must be present and unique")
    for table in tables:
        role = table.get("role")
        if role not in role_sources:
            raise ConfigurationError(f"Table {table.get('table_id')!r} has unknown role {role!r}")
        if not table.get("structure_type") or not table.get("pages"):
            raise ConfigurationError(f"Table {table.get('table_id')!r} needs type and page scope")
        for page_spec in table["pages"]:
            if int(page_spec.get("page", 0)) < 1:
                raise ConfigurationError(f"Table {table['table_id']!r} has invalid PDF page")
            if page_spec.get("require_start") and not page_spec.get("start_after"):
                raise ConfigurationError(f"Table {table['table_id']!r} requires a start anchor")
            if page_spec.get("require_stop") and not page_spec.get("stop_before"):
                raise ConfigurationError(f"Table {table['table_id']!r} requires a stop anchor")

    comparisons = scope_manifest.get("comparisons", [])
    comparison_ids = [item.get("group_id") for item in comparisons]
    if None in comparison_ids or len(set(comparison_ids)) != len(comparison_ids):
        raise ConfigurationError("Comparison group IDs must be present and unique")
    for comparison in comparisons:
        for key in ("left_table_id", "right_table_id"):
            if comparison.get(key) not in table_ids:
                raise ConfigurationError(
                    f"Comparison {comparison.get('group_id')!r} references unknown {key}"
                )
        check_type = comparison.get("check_type")
        if check_type is not None and check_type != "presence":
            raise ConfigurationError(
                f"Comparison {comparison.get('group_id')!r} check_type must be 'presence' when set"
            )
        if check_type == "presence":
            if not comparison.get("rule_id"):
                raise ConfigurationError(
                    f"Comparison {comparison.get('group_id')!r} needs a rule_id for its rule pack"
                )
        elif comparison.get("rule_id") != rule_pack.get("rule_id"):
            raise ConfigurationError(
                f"Comparison {comparison.get('group_id')!r} does not reference the loaded rule"
            )
        if comparison.get("span_check") is not None and not isinstance(comparison["span_check"], bool):
            raise ConfigurationError(
                f"Comparison {comparison.get('group_id')!r} span_check must be true or false"
            )

    roles = set(scope_manifest.get("source_ids_by_role", {}))
    count_groups = scope_manifest.get("declared_count_checks", [])
    group_ids = [item.get("group_id") for item in count_groups]
    if None in group_ids or len(set(group_ids)) != len(group_ids):
        raise ConfigurationError("Declared-count group IDs must be present and unique")
    for group in count_groups:
        for entry in group.get("declared", []):
            if entry.get("role") not in roles:
                raise ConfigurationError(
                    f"Declared count {entry.get('count_id')!r} references unknown role"
                )
            if not entry.get("anchor") or "declared_total" not in entry:
                raise ConfigurationError(
                    f"Declared count {entry.get('count_id')!r} needs anchor and declared_total"
                )
        for table_ref in group.get("detail_tables", []):
            if table_ref not in table_ids:
                raise ConfigurationError(
                    f"Declared-count group {group.get('group_id')!r} references unknown table"
                )

    coverage_scope = scope_manifest.get("coverage_check")
    if coverage_scope is not None:
        configured = coverage_scope.get("tables", "all")
        if configured != "all":
            unknown = [tid for tid in configured if tid not in table_ids]
            if unknown:
                raise ConfigurationError(
                    f"Coverage check references unknown tables: {unknown}"
                )
    if rule_pack.get("tested_field") in rule_pack.get("identity_fields", []):
        raise ConfigurationError("The tested field cannot be used as an identity field")
    if not rule_pack.get("rule_id") or not rule_pack.get("version"):
        raise ConfigurationError("Rule pack needs rule_id and version")
    if not rule_pack.get("severity_policy_version"):
        raise ConfigurationError("Rule pack needs a versioned severity policy reference")
    if not isinstance(rule_pack.get("identity_fields"), list) or not rule_pack["identity_fields"]:
        raise ConfigurationError("Rule pack needs at least one configured identity field")


def validate_boq_rule(rule_pack: dict[str, Any], scope_manifest: dict[str, Any]) -> None:
    if rule_pack.get("rule_id") != "R-BOQ-01" or not rule_pack.get("version"):
        raise ConfigurationError("BOQ rule pack needs R-BOQ-01 and a version")
    if rule_pack.get("sheet_name") != scope_manifest.get("boq_check", {}).get("sheet_name"):
        raise ConfigurationError("BOQ rule worksheet differs from the configured run scope")
    if rule_pack.get("rounding_source") != "amount_cell_number_format":
        raise ConfigurationError("BOQ rounding must be read from the source amount-cell format")
    if int(rule_pack.get("required_evidence_count", 0)) != 3:
        raise ConfigurationError("R-BOQ-01 requires exactly three cited cells per assessed row")
    if int(rule_pack.get("header_scan_rows", 0)) < 1:
        raise ConfigurationError("BOQ rule must scan at least one header row")
    headers = rule_pack.get("headers")
    if not isinstance(headers, dict):
        raise ConfigurationError("BOQ rule must configure source header labels")
    for field in ("description", "quantity", "rate", "amount"):
        if not headers.get(field):
            raise ConfigurationError(f"BOQ rule is missing header aliases for {field}")
