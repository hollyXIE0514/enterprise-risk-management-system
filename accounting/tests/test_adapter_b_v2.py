"""B（Derivative）v2.0 → HAA 适配器测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, bundles, db, mode  # noqa: E402
from server.upstream.adapter_b_v2 import to_hAA_derivatives, to_payload  # noqa: E402


class AdapterBV2Tests(unittest.TestCase):
    def test_normalize_quantity_and_contract(self):
        bundle = json.loads((ROOT / "examples" / "upstream-b-v2-synthetic.json").read_text(encoding="utf-8"))
        out = to_hAA_derivatives(bundle)
        exposure = out["exposures"][0]
        self.assertEqual(exposure["designated_quantity"]["value"], 40)
        self.assertEqual(exposure["available_for_designation"]["value"], 60)
        self.assertEqual(exposure["hedged_item"]["kind"], "forecast")
        self.assertEqual(exposure["hedged_item"]["hedge_type"], "cash_flow")
        self.assertEqual(exposure["hedged_item"]["risk"], "commodity")
        terms = out["proposals"][0]["contract_terms"]
        self.assertEqual(terms["notional"], "40")
        self.assertEqual(terms["notional_amount"], "4000000")
        self.assertEqual(terms["instrument_kind"], "futures")
        self.assertEqual(out["model_runs"][0]["validation_status"], "CHECKED")

    def test_authoritative_a_and_current_b_as_of_mismatch_rejected(self):
        case = json.loads((ROOT / "examples" / "case-a-v2-authoritative.json").read_text(encoding="utf-8"))
        bundle = json.loads((ROOT / "examples" / "upstream-b-v2-synthetic.json").read_text(encoding="utf-8"))
        with self.assertRaises(bundles.BundleError):
            bundles.validate_derivatives(bundle, case)

    def test_import_b_v2_creates_40_ton_relation(self):
        case = json.loads((ROOT / "examples" / "case-a-v2-synthetic.json").read_text(encoding="utf-8"))
        bundle = json.loads((ROOT / "examples" / "upstream-b-v2-synthetic.json").read_text(encoding="utf-8"))
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = db.init(path, demo=False, admin_password="demo1234")
            mode.set_override("connected")
            try:
                user = auth.authenticate(conn, "admin", "demo1234")
                result = bundles.import_package(conn, to_payload(case, bundle), user)
                self.assertEqual(len(result["relations"]), 1)
                self.assertEqual(result["relations"][0]["eligibleQuantity"], "40")
                self.assertEqual(result["relations"][0]["ratio"], "1.0000")
                row = conn.execute("SELECT notional FROM exposure").fetchone()
                self.assertEqual(str(row["notional"]), "40")
                valuation = conn.execute("SELECT instrument_fv, hedged_pv, source FROM valuation").fetchone()
                self.assertEqual(str(valuation["instrument_fv"]), "400000")
                self.assertEqual(str(valuation["hedged_pv"]), "-400000")
                self.assertEqual(valuation["source"], "上游模型")
            finally:
                conn.close()
        finally:
            mode.clear_override()
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
