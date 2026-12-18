import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from simulate import _digest


HERE = Path(__file__).resolve().parent
OUTPUT_NAME = "DerivativesBundle.json"


class HedgeAccountingDeliveryTests(unittest.TestCase):
    def setUp(self):
        runtime = HERE.parent / "runtime"
        runtime.mkdir(exist_ok=True)
        self.output = Path(tempfile.mkdtemp(prefix="derivative-hedge-test-", dir=runtime))
        self.bundle_path = self.output / OUTPUT_NAME
        self.addCleanup(self.bundle_path.unlink, missing_ok=True)

    def run_delivery(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(HERE / "run_hedge_accounting_bundle.py"),
             "--output-dir", str(self.output), *map(str, args)],
            capture_output=True, encoding="utf-8", timeout=30,
        )

    def save_input(self, name, value):
        path = self.output / name
        self.addCleanup(path.unlink, missing_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def accounting_fixture(self):
        return json.loads((HERE / "hedge_accounting_fixture.json").read_text(encoding="utf-8"))

    def test_delivers_reconciled_simulation_with_both_checked_values(self):
        run = self.run_delivery()
        self.assertEqual(run.returncode, 0, run.stderr)
        payload = self.bundle_path.read_bytes()
        bundle = json.loads(payload)
        receipt = json.loads(run.stdout)
        self.assertEqual(receipt["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(receipt["bundle_id"], bundle["bundle_id"])
        self.assertEqual(bundle["classification"], "SYNTHETIC_TEST_ONLY")
        self.assertEqual(bundle["case_bundle_id"], "SYN_COMPLETE_CASE_001")
        self.assertEqual(bundle["generation_id"], "SYN_COMPLETE_GENERATION_001")
        exposure, = bundle["exposures"]
        self.assertEqual((exposure["quantity"], exposure["locked_quantity"],
                          exposure["open_quantity"], exposure["hedge_existing"],
                          exposure["unreconciled_quantity"], exposure["designated_quantity"]),
                         (90, 20, 70, 10, 0, 40))
        self.assertEqual(exposure["hedged_item"]["hedge_type"], "CASH_FLOW_HEDGE")
        contract = bundle["contract_terms"]
        self.assertEqual((contract["notional"], contract["direction"], contract["multiplier"]),
                         (4_000_000, "BUY", 1))
        proposal, = bundle["proposals"]
        model, = bundle["model_runs"]
        self.assertEqual(proposal["branch_status"], "QUANTIFIED")
        self.assertEqual(proposal["exposure_id"], exposure["exposure_id"])
        self.assertEqual(proposal["model_run_id"], model["model_run_id"])
        self.assertEqual(proposal["contract_id"], contract["contract_id"])
        self.assertEqual(model["validation_status"], "CHECKED")
        self.assertEqual((model["results"]["instrument_fv"], model["results"]["hedged_pv"]),
                         (400_000, -400_000))

    def test_retry_keeps_same_bytes_and_leaves_v1_output_untouched(self):
        saved_report = self.output / "计算结果.json"
        self.addCleanup(saved_report.unlink, missing_ok=True)
        saved_report.write_bytes(b'{"v1":true}\n')
        first = self.run_delivery()
        self.assertEqual(first.returncode, 0, first.stderr)
        original = self.bundle_path.read_bytes()
        second = self.run_delivery()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(self.bundle_path.read_bytes(), original)
        self.assertEqual(saved_report.read_bytes(), b'{"v1":true}\n')

    def test_rejects_a_bundle_from_another_generation(self):
        case = self.accounting_fixture()["case_analysis_bundle"]
        case["generation_id"] = "STALE_GENERATION"
        run = self.run_delivery("--case-bundle", self.save_input("case.json", case))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("CASE_BUNDLE_MISMATCH", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_a_bundle_without_a_supported_case(self):
        case = self.accounting_fixture()["case_analysis_bundle"]
        case["outcome"] = "NEED_MORE_DATA"
        run = self.run_delivery("--case-bundle", self.save_input("case.json", case))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("CASE_NOT_READY", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_missing_hedged_mark(self):
        fixture = self.accounting_fixture()
        del fixture["measurement"]["hedged_item_price_end"]
        fixture["input_hash"] = _digest(fixture)
        run = self.run_delivery("--accounting-fixture", self.save_input("incomplete.json", fixture))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("hedged_item_price_end", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_tampered_accounting_fixture(self):
        fixture = self.accounting_fixture()
        fixture["measurement"]["hedged_item_price_end"] = 110_001
        run = self.run_delivery("--accounting-fixture", self.save_input("tampered.json", fixture))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("ACCOUNTING_FIXTURE_HASH_MISMATCH", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_two_sided_amount_that_disagrees_with_the_independent_answer(self):
        fixture = self.accounting_fixture()
        fixture["expected"]["hedged_pv"] = -399_999
        fixture["input_hash"] = _digest(fixture)
        run = self.run_delivery("--accounting-fixture", self.save_input("oracle.json", fixture))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("INDEPENDENT_VALUE_MISMATCH:hedged_pv", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_links_bundle_to_the_case_content_actually_consumed(self):
        case = self.accounting_fixture()["case_analysis_bundle"]
        run = self.run_delivery("--case-bundle", self.save_input("upstream.json", case))
        self.assertEqual(run.returncode, 0, run.stderr)
        bundle = json.loads(self.bundle_path.read_bytes())
        self.assertEqual(bundle["case_content_sha256"], _digest(case))

    def test_blocks_changed_case_content_under_the_same_bundle_id(self):
        case = self.accounting_fixture()["case_analysis_bundle"]
        case["company_name"] = "替换后的测试主体名称"
        run = self.run_delivery("--case-bundle", self.save_input("changed-case.json", case))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("CASE_CONTENT_MISMATCH", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_old_trade_and_measurement_fixture_with_new_input(self):
        base = json.loads((HERE / "单企业业务基线.json").read_text(encoding="utf-8"))
        raw = base["input_bundle"]
        raw["input_version"] += 1
        raw["input_hash"] = _digest(raw)
        scenarios = base["scenario_set"]
        scenarios["base_input_hash"] = raw["input_hash"]
        scenarios["input_hash"] = _digest(scenarios)
        run = self.run_delivery("--fixture", self.save_input("changed-input.json", base))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("ACCOUNTING_EVIDENCE_INPUT_MISMATCH", run.stderr)
        self.assertFalse(self.bundle_path.exists())

    def test_blocks_unsupported_designation(self):
        fixture = self.accounting_fixture()
        fixture["designation"]["hedge_type"] = "FAIR_VALUE_HEDGE"
        fixture["input_hash"] = _digest(fixture)
        run = self.run_delivery("--accounting-fixture", self.save_input("unsupported.json", fixture))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("UNSUPPORTED_DESIGNATION_OR_INSTRUMENT", run.stderr)

    def test_blocks_incompatible_business_terms_even_after_refreezing(self):
        for field, value in (("currency", "USD"), ("delivery_schedule", {"date": "2031-07-01"})):
            with self.subTest(field=field):
                base = json.loads((HERE / "单企业业务基线.json").read_text(encoding="utf-8"))
                raw = base["input_bundle"]
                raw["exposure_inputs"][0]["business_legs"][0]["fields"][field]["value"] = value
                raw["input_hash"] = _digest(raw)
                scenarios = base["scenario_set"]
                scenarios["base_input_hash"] = raw["input_hash"]
                scenarios["input_hash"] = _digest(scenarios)
                accounting = self.accounting_fixture()
                accounting["base_input_hash"] = raw["input_hash"]
                accounting["scenario_set_hash"] = scenarios["input_hash"]
                accounting["input_hash"] = _digest(accounting)
                run = self.run_delivery("--fixture", self.save_input(f"base-{field}.json", base),
                                        "--accounting-fixture", self.save_input(f"accounting-{field}.json", accounting))
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn("HEDGED_ITEM_BASIS_MISMATCH", run.stderr)
                self.assertFalse(self.bundle_path.exists())

    def test_does_not_replace_a_different_bundle(self):
        self.bundle_path.write_bytes(b'{"bundle_id":"another-run"}\n')
        run = self.run_delivery()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("OUTPUT_CONFLICT", run.stderr)
        self.assertEqual(self.bundle_path.read_bytes(), b'{"bundle_id":"another-run"}\n')
