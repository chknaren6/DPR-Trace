"""Content seal — a Merkle root over a run's immutable records.

The seal fingerprints everything a validation run produced that must
never change afterwards: run metadata, source-file identities, every
evidence record, every check result and the immutable part of every
finding. Mutable review state (``review_status``) is deliberately left
out — reviewer activity is covered by the hash-chained governance ledger,
whose genesis entry is anchored to this root.

Construction follows RFC 6962 domain separation: leaf = SHA-256(0x00 ||
data), node = SHA-256(0x01 || left || right). Leaves are sorted so the
root is independent of storage order; an odd node is carried up a level
unchanged. Any single record can be proven to belong to a sealed run with
an inclusion proof that a third party verifies without the database.
"""

from __future__ import annotations

import json
from collections import Counter
from hashlib import sha256
from typing import Any

SEAL_ALGORITHM = "sha256-merkle-rfc6962-sorted-v1"
_MUTABLE_FINDING_FIELDS = frozenset({"review_status"})


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, no whitespace, UTF-8 preserved."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def _leaf_hash(kind: str, record: Any) -> bytes:
    payload = f"{kind}|{canonical_json(record)}".encode()
    return sha256(b"\x00" + payload).digest()


def _node_hash(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right).digest()


def seal_leaves(package: dict[str, Any]) -> list[tuple[str, str, bytes]]:
    """Return ``(kind, record_id, leaf_hash)`` for every sealed record, sorted."""
    leaves: list[tuple[str, str, bytes]] = []
    run = package["run"]
    leaves.append(("run", str(run["run_id"]), _leaf_hash("run", run)))
    for source in package.get("source_files", []):
        leaves.append(
            ("source", str(source["source_file_id"]), _leaf_hash("source", source))
        )
    for item in package.get("evidence", []):
        leaves.append(
            ("evidence", str(item["evidence_id"]), _leaf_hash("evidence", item))
        )
    for result in package.get("check_results", []):
        leaves.append(
            ("result", str(result["result_id"]), _leaf_hash("result", result))
        )
    for finding in package.get("findings", []):
        immutable = {
            key: value
            for key, value in finding.items()
            if key not in _MUTABLE_FINDING_FIELDS
        }
        leaves.append(
            ("finding", str(finding["finding_id"]), _leaf_hash("finding", immutable))
        )
    leaves.sort(key=lambda leaf: leaf[2])
    return leaves


def _levels(leaf_hashes: list[bytes]) -> list[list[bytes]]:
    if not leaf_hashes:
        return [[sha256(b"").digest()]]
    levels = [list(leaf_hashes)]
    while len(levels[-1]) > 1:
        current = levels[-1]
        upper = [
            _node_hash(current[index], current[index + 1])
            for index in range(0, len(current) - 1, 2)
        ]
        if len(current) % 2:
            upper.append(current[-1])
        levels.append(upper)
    return levels


def merkle_root(leaf_hashes: list[bytes]) -> str:
    return _levels(leaf_hashes)[-1][0].hex()


def content_seal(package: dict[str, Any]) -> dict[str, Any]:
    """Seal summary for display and export: root, leaf count, components."""
    leaves = seal_leaves(package)
    return {
        "algorithm": SEAL_ALGORITHM,
        "root": merkle_root([leaf[2] for leaf in leaves]),
        "leaf_count": len(leaves),
        "components": dict(Counter(leaf[0] for leaf in leaves)),
        "excluded": sorted(_MUTABLE_FINDING_FIELDS),
        "run_id": package["run"]["run_id"],
    }


def inclusion_proof(package: dict[str, Any], record_id: str) -> dict[str, Any]:
    """Merkle audit path proving one record belongs to the sealed run."""
    leaves = seal_leaves(package)
    index = next(
        (position for position, leaf in enumerate(leaves) if leaf[1] == record_id),
        None,
    )
    if index is None:
        raise KeyError(f"Record is not part of this run's seal: {record_id}")
    levels = _levels([leaf[2] for leaf in leaves])
    path: list[dict[str, str]] = []
    position = index
    for level in levels[:-1]:
        if position % 2 == 1:
            path.append({"side": "L", "hash": level[position - 1].hex()})
        elif position + 1 < len(level):
            path.append({"side": "R", "hash": level[position + 1].hex()})
        position //= 2
    root = levels[-1][0].hex()
    leaf_hex = leaves[index][2].hex()
    return {
        "record_id": record_id,
        "kind": leaves[index][0],
        "leaf": leaf_hex,
        "path": path,
        "root": root,
        "verified": verify_inclusion(leaf_hex, path, root),
        "algorithm": SEAL_ALGORITHM,
    }


def verify_inclusion(leaf_hex: str, path: list[dict[str, str]], root_hex: str) -> bool:
    """Fold an audit path back to the root — no database required."""
    try:
        node = bytes.fromhex(leaf_hex)
        for step in path:
            sibling = bytes.fromhex(step["hash"])
            node = (
                _node_hash(sibling, node)
                if step["side"] == "L"
                else _node_hash(node, sibling)
            )
    except (KeyError, TypeError, ValueError):
        return False
    return node.hex() == root_hex


def verify_package_seal(package: dict[str, Any], expected_root: str) -> dict[str, Any]:
    """Recompute the seal of an exported package and compare to a stated root."""
    seal = content_seal(package)
    return {
        "expected_root": expected_root,
        "computed_root": seal["root"],
        "match": seal["root"] == expected_root,
        "leaf_count": seal["leaf_count"],
        "components": seal["components"],
    }
