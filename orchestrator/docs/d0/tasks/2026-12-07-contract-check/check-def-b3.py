"""DEF-B3 self-check: pair the candidate DerivativesBundle with A's delivered bundle.

Usage:
    python check-def-b3.py <candidate_derivatives.json> <A_case_bundle.json>

Exit 0 + "ALL GATES PASS" when every frozen gate is clean; non-zero with the
failing gate name and rule ids otherwise. Requires no third-party packages.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from bundle_contract import check_chain  # noqa: E402

ENVELOPE_FIELDS = ("schema_version", "bundle_id", "task_id", "company_id",
                   "generation_id", "input_version", "input_hash", "producer_node")
TERMS_FIELDS = ("contract_id", "notional", "currency", "start", "end", "counterparty", "credit_rating")


def fail(gate, detail):
    print(f"GATE FAIL: {gate}\n  {detail}")
    sys.exit(1)


def main() -> int:
    deriv_path, case_path = sys.argv[1], sys.argv[2]
    deriv = json.loads(Path(deriv_path).read_text(encoding="utf-8"))
    case = json.loads(Path(case_path).read_text(encoding="utf-8"))

    if deriv.get("kind") != "DerivativesBundle":
        fail("GATE 0 kind", f"kind={deriv.get('kind')!r}")
    missing = [f for f in ENVELOPE_FIELDS if deriv.get(f) in (None, "")]
    if missing:
        fail("GATE 0 envelope", f"missing fields: {missing}")

    for gate, field in (("GATE 1 schema_version", "schema_version"),
                        ("GATE 2 task_id", "task_id"),
                        ("GATE 3 generation_id", "generation_id")):
        if deriv.get(field) != case.get(field):
            fail(gate, f"derivatives {field}={deriv.get(field)!r} != case {case.get(field)!r}")
    if deriv.get("schema_version") != "1.0":
        fail("GATE 1 schema_version", f"M1 frozen value is '1.0', got {deriv.get('schema_version')!r}")
    if deriv.get("case_bundle_id") != case.get("bundle_id"):
        fail("GATE 3b case_bundle_id",
             f"{deriv.get('case_bundle_id')!r} != case bundle_id {case.get('bundle_id')!r}")
    if str(deriv.get("as_of"))[:10] != str(case.get("as_of"))[:10]:
        fail("GATE 3c as_of", f"{deriv.get('as_of')!r} vs case {case.get('as_of')!r} (day-level compare)")

    violations = [v for v in check_chain(case, deriv)]
    if violations:
        fail("GATE 4 check_chain", "; ".join(f"{v.rule}: {v.detail}" for v in violations))

    print("ALL GATES PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
