"""Deliver the standalone synthetic DerivativesBundle for HedgeAccounting."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from futures_vertical import run_futures_vertical
from simulate import _digest, validation_projection
from app.derivative.hedge_accounting_bundle import prepare_hedge_accounting_bundle


HERE = Path(__file__).resolve().parent


def _read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path.name}")
    return value


def _publish(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".DerivativesBundle-", suffix=".tmp", delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        except OSError:
            file.close()
            pending.unlink()
            raise
    try:
        if os.name == "nt":
            pending.rename(path)  # Windows rename fails if the destination exists.
        else:
            os.link(pending, path)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError(f"OUTPUT_CONFLICT:{path.name}") from None
    finally:
        pending.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成套期会计仿真联调包")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--fixture", type=Path, default=HERE / "单企业业务基线.json")
    parser.add_argument("--accounting-fixture", type=Path, default=HERE / "hedge_accounting_fixture.json")
    parser.add_argument("--case-bundle", type=Path, help="A 本轮合成 CaseAnalysisBundle，默认使用联调夹具内的正例")
    args = parser.parse_args()
    try:
        fixture = _read_object(args.fixture)
        accounting = _read_object(args.accounting_fixture)
        if accounting.get("input_hash") != _digest(accounting):
            raise ValueError("ACCOUNTING_FIXTURE_HASH_MISMATCH")
        case = _read_object(args.case_bundle) if args.case_bundle else accounting["case_analysis_bundle"]
        raw = fixture["input_bundle"]
        if (accounting.get("base_input_hash") != raw["input_hash"] or
                accounting.get("scenario_set_hash") != fixture["scenario_set"]["input_hash"]):
            raise ValueError("ACCOUNTING_EVIDENCE_INPUT_MISMATCH")
        projected = validation_projection(fixture)
        result = run_futures_vertical(fixture, candidate_term_id=accounting["trade"]["term_id"])
        if result["status"] != "TEST_ONLY_CALCULATED":
            raise ValueError("FUTURES_FIXTURE_REJECTED:" + ",".join(result["issues"]))
        bundle = prepare_hedge_accounting_bundle(raw, projected, case, accounting, result)
        payload = (json.dumps(bundle, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("utf-8")
        path = args.output_dir.resolve() / "DerivativesBundle.json"
        _publish(path, payload)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        print(json.dumps({"status": "BLOCKED", "reason": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 1
    print(json.dumps({"status": "DELIVERED", "path": str(path), "bundle_id": bundle["bundle_id"],
                      "generation_id": bundle["generation_id"], "sha256": sha256(payload).hexdigest()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
