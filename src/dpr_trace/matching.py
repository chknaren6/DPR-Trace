"""Rule-specific candidate matching; the tested field cannot be an identity key."""

from dataclasses import dataclass
from typing import Any, Mapping

from dpr_trace.models import MatchStatus


@dataclass(frozen=True)
class MatchProfile:
    rule_id: str
    identity_fields: tuple[str, ...]
    tested_field: str
    stable_id_fields: tuple[str, ...] = ()
    confirm_unique_attribute_match: bool = False

    def validate(self) -> None:
        if self.tested_field in self.identity_fields:
            raise ValueError(
                f"Tested field {self.tested_field!r} cannot also identify a match"
            )


@dataclass(frozen=True)
class MatchDecision:
    status: MatchStatus
    basis: dict[str, Any]
    candidate_ids: tuple[str, ...]


def find_candidates(
    left: Mapping[str, Any],
    right_rows: list[Mapping[str, Any]],
    profile: MatchProfile,
    id_field: str = "record_id",
) -> MatchDecision:
    """Return a transparent match decision using only the configured identity fields."""
    profile.validate()
    if not profile.identity_fields:
        return MatchDecision(MatchStatus.UNMATCHED, {}, ())

    matches = [
        row
        for row in right_rows
        if all(
            left.get(field) not in (None, "")
            and row.get(field) not in (None, "")
            and left.get(field) == row.get(field)
            for field in profile.identity_fields
        )
    ]
    candidate_ids = tuple(str(row.get(id_field, "")) for row in matches)
    basis = {
        "identity_fields": list(profile.identity_fields),
        "tested_field_excluded": profile.tested_field,
    }

    if len(matches) == 1:
        has_stable_id = any(
            left.get(field) not in (None, "")
            and matches[0].get(field) == left.get(field)
            for field in profile.stable_id_fields
        )
        status = (
            MatchStatus.CONFIRMED_MATCH
            if has_stable_id or profile.confirm_unique_attribute_match
            else MatchStatus.CANDIDATE_MATCH
        )
        return MatchDecision(status, basis, candidate_ids)

    if matches:
        return MatchDecision(MatchStatus.CANDIDATE_MATCH, basis, candidate_ids)
    return MatchDecision(MatchStatus.UNMATCHED, basis, ())
