"""Configurable, rule-specific row matching with explicit degradation."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from dpr_trace.adapters.pdf_tables import StructureRow
from dpr_trace.models import MatchStatus


@dataclass(frozen=True)
class RowPair:
    left: StructureRow
    right: StructureRow
    status: MatchStatus
    basis: dict[str, Any]


@dataclass(frozen=True)
class PairingResult:
    pairs: tuple[RowPair, ...]
    unmatched_left: tuple[StructureRow, ...]
    unmatched_right: tuple[StructureRow, ...]
    identity_fields_used: tuple[str, ...]
    identity_fields_dropped: dict[str, str]


def pair_rows(
    left_rows: tuple[StructureRow, ...],
    right_rows: tuple[StructureRow, ...],
    rule_config: dict[str, Any],
) -> PairingResult:
    """Pair rows using only configured, non-tested attributes.

    Identity availability is evaluated per pair. A more specific row can still
    be considered, but a partial row that creates an overlapping candidate keeps
    the pair from becoming confirmed. Repeated signatures stay ambiguous; a
    sequence can only produce candidate matches when the configured sequence
    policy is enabled and the two scopes have equal row counts.
    """
    tested_field = str(rule_config["tested_field"])
    configured_fields = tuple(str(field) for field in rule_config.get("identity_fields", []))
    if not configured_fields:
        raise ValueError("At least one identity field must be configured")
    if tested_field in configured_fields:
        raise ValueError("The tested field cannot be used as an identity field")

    left = tuple(sorted(left_rows, key=_sequence_sort_key))
    right = tuple(sorted(right_rows, key=_sequence_sort_key))
    left_available = {
        id(row): tuple(
            field for field in configured_fields
            if row.attributes.get(field) not in (None, "")
        )
        for row in left
    }
    right_available = {
        id(row): tuple(
            field for field in configured_fields
            if row.attributes.get(field) not in (None, "")
        )
        for row in right
    }
    used_fields: set[str] = set()
    dropped_fields: dict[str, str] = {}
    pairs: list[RowPair] = []
    used_left: set[int] = set()
    used_right: set[int] = set()

    # Build pair candidates only where all shared available identity values agree.
    candidate_edges: dict[int, list[tuple[int, tuple[str, ...]]]] = defaultdict(list)
    reverse_edges: dict[int, list[tuple[int, tuple[str, ...]]]] = defaultdict(list)
    for left_index, left_row in enumerate(left):
        for right_index, right_row in enumerate(right):
            fields = tuple(
                field for field in configured_fields
                if field in left_available[id(left_row)]
                and field in right_available[id(right_row)]
            )
            if not fields:
                continue
            if all(
                left_row.attributes.get(field) == right_row.attributes.get(field)
                for field in fields
            ):
                candidate_edges[left_index].append((right_index, fields))
                reverse_edges[right_index].append((left_index, fields))

    confirmed_status = MatchStatus(
        str(rule_config.get("unique_attribute_match", "CONFIRMED_MATCH"))
    )
    if confirmed_status != MatchStatus.CONFIRMED_MATCH:
        raise ValueError("Unique attribute matches must use CONFIRMED_MATCH")

    for left_index, edges in candidate_edges.items():
        if len(edges) != 1:
            continue
        right_index, fields = edges[0]
        reverse = reverse_edges[right_index]
        # Require a mutually unique edge on the same identity field set.
        if len(reverse) != 1 or reverse[0][0] != left_index or reverse[0][1] != fields:
            continue
        left_row, right_row = left[left_index], right[right_index]
        pairs.append(RowPair(
            left=left_row,
            right=right_row,
            status=confirmed_status,
            basis=_basis(
                left_row, right_row, configured_fields, fields, tested_field,
                match_basis="UNIQUE_ATTRIBUTE_MATCH",
                supporting_fields=(),
                candidate_ids=(right_row.record_id,),
            ),
        ))
        used_left.add(left_index)
        used_right.add(right_index)
        used_fields.update(fields)

    # Repeated rows can be presented as candidates only when the whole repeated
    # signature and sequence align across both configured scopes.
    supporting_fields = tuple(
        field for field in rule_config.get("supporting_fields", [])
        if field != tested_field
    )
    allow_sequence = (
        rule_config.get("sequence_pairing") == "candidate_only"
        and "sequence_number" in supporting_fields
        and len(left) == len(right)
    )
    if allow_sequence:
        candidate_status = MatchStatus(
            str(rule_config.get("ambiguous_attribute_match", "CANDIDATE_MATCH"))
        )
        if candidate_status != MatchStatus.CANDIDATE_MATCH:
            raise ValueError("Ambiguous attribute matches must remain CANDIDATE_MATCH")
        complete_fields = tuple(
            field for field in configured_fields
            if all(row.attributes.get(field) not in (None, "") for row in left + right)
        )
        if complete_fields:
            left_signatures = [_signature(row, complete_fields) for row in left]
            right_signatures = [_signature(row, complete_fields) for row in right]
            left_counts = Counter(left_signatures)
            right_counts = Counter(right_signatures)
            right_indices: dict[tuple[Any, ...], list[int]] = defaultdict(list)
            for index, signature in enumerate(right_signatures):
                right_indices[signature].append(index)
            for left_index, right_index in zip(range(len(left)), range(len(right)), strict=True):
                if left_index in used_left or right_index in used_right:
                    continue
                left_row, right_row = left[left_index], right[right_index]
                signature = left_signatures[left_index]
                if (
                    signature != right_signatures[right_index]
                    or left_counts[signature] < 2
                    or right_counts[signature] < 2
                    or left_row.sequence_number is None
                    or left_row.sequence_number != right_row.sequence_number
                ):
                    continue
                candidate_ids = tuple(
                    right[index].record_id for index in right_indices[signature]
                )
                pairs.append(RowPair(
                    left=left_row,
                    right=right_row,
                    status=candidate_status,
                    basis=_basis(
                        left_row, right_row, configured_fields, complete_fields,
                        tested_field, match_basis="SEQUENCE_CANDIDATE",
                        supporting_fields=("sequence_number",),
                        candidate_ids=candidate_ids,
                    ),
                ))
                used_left.add(left_index)
                used_right.add(right_index)
                used_fields.update(complete_fields)

    for field in configured_fields:
        if field not in used_fields:
            dropped_fields[field] = "NOT_AVAILABLE_OR_NOT_DISCRIMINATING_FOR_MATCHED_ROWS"

    pairs.sort(key=lambda pair: _sequence_sort_key(pair.left))
    comparable_pairs = [
        pair for pair in pairs
        if pair.left.evidence.normalized_value is not None
        and pair.right.evidence.normalized_value is not None
    ]
    equal_tested_values = sum(
        pair.left.evidence.normalized_value == pair.right.evidence.normalized_value
        for pair in comparable_pairs
    )
    pairs = [
        RowPair(
            left=pair.left,
            right=pair.right,
            status=pair.status,
            basis={
                **pair.basis,
                "supporting_context": {
                    "tested_field_used_only_after_pairing": tested_field,
                    "peer_pairs_with_equal_tested_value": equal_tested_values,
                    "peer_pair_count_with_values": len(comparable_pairs),
                    "note": "This is supporting context after matching; it is not an identity field.",
                },
            },
        )
        for pair in pairs
    ]
    return PairingResult(
        pairs=tuple(pairs),
        unmatched_left=tuple(row for index, row in enumerate(left) if index not in used_left),
        unmatched_right=tuple(row for index, row in enumerate(right) if index not in used_right),
        identity_fields_used=tuple(field for field in configured_fields if field in used_fields),
        identity_fields_dropped=dropped_fields,
    )


def _sequence_sort_key(row: StructureRow) -> tuple[bool, int, int]:
    sequence = row.sequence_number
    return (sequence is None, sequence or 0, row.evidence.page)


def _signature(row: StructureRow, fields: tuple[str, ...]) -> tuple[Any, ...]:
    return tuple(row.attributes.get(field) for field in fields)


def _basis(
    left: StructureRow,
    right: StructureRow,
    configured_fields: tuple[str, ...],
    identity_fields: tuple[str, ...],
    tested_field: str,
    match_basis: str,
    supporting_fields: tuple[str, ...],
    candidate_ids: tuple[str, ...],
) -> dict[str, Any]:
    missing = [
        field for field in configured_fields
        if field not in identity_fields
        or left.attributes.get(field) in (None, "")
        or right.attributes.get(field) in (None, "")
    ]
    return {
        "match_basis": match_basis,
        "identity_fields_configured": list(configured_fields),
        "identity_fields_used": list(identity_fields),
        "identity_fields_dropped": {
            field: "MISSING_OR_NOT_USED_FOR_THIS_PAIR" for field in missing
        },
        "identity_values": {
            field: {"left": left.attributes.get(field), "right": right.attributes.get(field)}
            for field in identity_fields
        },
        "supporting_fields_used": list(supporting_fields),
        "supporting_values": {
            field: {
                "left": left.attributes.get(field),
                "right": right.attributes.get(field),
            }
            for field in supporting_fields
        },
        "tested_field_excluded": tested_field,
        "identity_evidence_ids": [left.evidence.evidence_id, right.evidence.evidence_id],
        "candidate_ids": list(candidate_ids),
        "officer_confirmation_required": match_basis != "UNIQUE_ATTRIBUTE_MATCH",
    }
