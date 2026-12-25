"""Independently verify a DPR Trace proof pack or a stored run.

Recomputes the content seal (RFC 6962-style Merkle root over every source,
evidence, result and finding record) and replays the hash-chained
governance ledger from the genesis anchored to that root. Nothing in the
pack is trusted: the root in ``seal.json`` is compared, not used.

    python scripts/verify_seal.py dpr-trace-proof-<run>.zip
    python scripts/verify_seal.py dpr-trace-proof-<run>.zip --record finding_…
    python scripts/verify_seal.py --database .dpr_trace/dpr_trace.sqlite --run-id run_…

Exit status 0 when the seal matches and the ledger verifies, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from dpr_trace.assurance.seal import content_seal, inclusion_proof  # noqa: E402
from dpr_trace.storage import (  # noqa: E402
    list_governance_events,
    load_review_package,
    verify_governance_chain,
)


def _from_zip(path: Path) -> tuple[dict, dict | None, list | None]:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        package = json.loads(archive.read("review_package.json"))
        stated = json.loads(archive.read("seal.json")) if "seal.json" in names else None
        ledger = json.loads(archive.read("ledger.json")) if "ledger.json" in names else None
    return package, stated, ledger


def verify(package: dict, stated: dict | None, ledger: list | None) -> dict:
    seal = content_seal(package)
    run_id = package["run"]["run_id"]
    report = {
        "run_id": run_id,
        "computed_root": seal["root"],
        "stated_root": (stated or {}).get("root"),
        "seal_match": stated is None or stated.get("root") == seal["root"],
        "leaf_count": seal["leaf_count"],
        "components": seal["components"],
        "chain": verify_governance_chain(ledger, run_id, seal["root"]) if ledger is not None else None,
    }
    report["ok"] = report["seal_match"] and (report["chain"] is None or report["chain"]["ok"])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("proof_pack", nargs="?", type=Path, help="proof pack ZIP exported from the console")
    parser.add_argument("--database", type=Path, help="verify a stored run instead of a ZIP")
    parser.add_argument("--run-id")
    parser.add_argument("--record", help="also print a Merkle inclusion proof for this record id")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    if args.proof_pack:
        package, stated, ledger = _from_zip(args.proof_pack)
    elif args.database and args.run_id:
        package = load_review_package(args.database, args.run_id)
        stated, ledger = None, list_governance_events(args.database, args.run_id)
    else:
        parser.error("give a proof pack ZIP, or --database with --run-id")

    report = verify(package, stated, ledger)
    if args.record:
        try:
            report["inclusion_proof"] = inclusion_proof(package, args.record)
        except KeyError as exc:
            report["inclusion_proof"] = {"error": str(exc)}
            report["ok"] = False
    if args.json:
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1

    mark = lambda ok: "PASS" if ok else "FAIL"
    print(f"Run            {report['run_id']}")
    print(f"Records        {report['leaf_count']} ({', '.join(f'{k} {v}' for k, v in report['components'].items())})")
    print(f"Computed root  {report['computed_root']}")
    if report["stated_root"]:
        print(f"Stated root    {report['stated_root']}  [{mark(report['seal_match'])}]")
    chain = report["chain"]
    if chain is not None:
        detail = f"{chain['verified']}/{chain['events']} entries"
        if not chain["ok"]:
            detail += f" — {chain['reason']} at seq {chain['broken_at']}"
        print(f"Ledger         {detail}  [{mark(chain['ok'])}]")
        print(f"Ledger head    {chain['head']}")
    proof = report.get("inclusion_proof")
    if proof:
        if "error" in proof:
            print(f"Inclusion      {proof['error']}  [FAIL]")
        else:
            print(f"Inclusion      {proof['kind']} {proof['record_id']} — {len(proof['path'])} sibling hashes  "
                  f"[{mark(proof['verified'])}]")
    print("VERIFIED" if report["ok"] else "VERIFICATION FAILED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
