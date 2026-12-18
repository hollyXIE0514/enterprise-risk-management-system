"""Independent enterprise-cash oracle for the all_products combination terms."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from all_products import _matrix, build_scenario
from combination_vertical import run_combination_vertical
from simulate import _digest

ORACLE = json.loads((HERE / "单企业组合期权独立答案.json").read_text(encoding="utf-8"))
PRODUCTS = {p["product_code"]: p for p in _matrix()["products"]}


def fixture(key):
    code, structure = key.split("__", 1)
    return build_scenario(PRODUCTS[code], structure)


def rehash(f):
    raw = f["input_bundle"]
    raw["input_hash"] = _digest(raw)
    f["scenario_set"]["base_input_hash"] = raw["input_hash"]
    f["scenario_set"]["input_hash"] = _digest(f["scenario_set"])


class CombinationVerticalTests(unittest.TestCase):
    def test_all_thirteen_shapes_use_term_legs_quotes_and_enterprise_baseline(self):
        self.assertEqual(len(ORACLE["cases"]), 13)
        for key, expected in ORACLE["cases"].items():
            with self.subTest(key=key):
                f = fixture(key)
                result = run_combination_vertical(f)
                self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertEqual(result["product_support_status"], "PLANNED")
                self.assertEqual(result["company_id"], f["input_bundle"]["company_id"])
                self.assertEqual(result["generation_id"], f["input_bundle"]["generation_id"])
                self.assertEqual(result["residual_tonnes"], 40)
                self.assertEqual(result["premium_cny"], expected["premium_cny"])
                self.assertEqual(result["fee_cny"], expected["fee_cny"])
                for name, base in (("BASE", -4000000), ("UP", -4800000),
                                   ("DOWN", -3200000)):
                    self.assertEqual(result["scenarios"][name]["baseline_cny"], base)
                    self.assertEqual(result["scenarios"][name]["option_payoff_cny"],
                                     expected["payoff_cny"][name])
                    self.assertEqual(result["scenarios"][name]["adopted_cny"],
                                     expected["adopted_cny"][name])
                legs = f["input_bundle"]["terms_catalog"][0]["fields"]["leg_terms"]["value"]
                self.assertEqual(len(result["leg_cashflows"]), len(legs))
                for index, (leg, cash) in enumerate(zip(legs, result["leg_cashflows"]), 1):
                    self.assertEqual(cash["side"], leg["side"])
                    self.assertEqual(cash["ratio"], leg["ratio"])
                    self.assertEqual(cash["quote_id"],
                                     f"SYN_LEG_{index}_{'ASK' if leg['side'] == 'LONG' else 'BID'}")

    def test_fee_and_quote_refs_are_explicit_in_central_term(self):
        f = fixture("BEAR_SPREAD__BEAR_PUT")
        terms = f["input_bundle"]["terms_catalog"][0]["fields"]["premium_and_fees"]["value"]
        self.assertEqual(terms["premium_derivation"], "SUM_EXECUTABLE_LEG_QUOTES")
        self.assertEqual(terms["fee_application"], "PER_LEG_LOT")
        self.assertEqual(len(terms["leg_quote_refs"]), 2)
        self.assertEqual(terms["fee_quote_ref"], "SYN_COMBO_FEE_PER_LEG_LOT")

    def test_quote_and_term_negative_cases_stop_even_with_rehashed_input(self):
        key = "STRADDLE__CALL_AND_PUT_SAME_STRIKE"
        defects = {
            "missing_leg": lambda f: f["input_bundle"]["terms_catalog"][0]["fields"]["leg_terms"]["value"].pop(),
            "cross_company": lambda f: f["risk_case_bundle"].__setitem__("company_id", "OTHER"),
            "wrong_quote_side": lambda f: next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] == "SYN_LEG_2_ASK").__setitem__("quote_kind", "EXECUTABLE_BID"),
            "missing_bid": lambda f: f["input_bundle"]["market_snapshots"][0]["quotes"].__setitem__(slice(None), [q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] != "SYN_LEG_1_BID"]),
            "wrong_leg_instrument": lambda f: next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] == "SYN_LEG_1_ASK")["fields"]["quote_convention"]["value"].__setitem__("instrument_ref", "OTHER"),
            "insufficient_depth": lambda f: next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] == "SYN_LEG_1_ASK")["fields"]["quoted_quantity"].__setitem__("value", 1),
            "missing_premium": lambda f: next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] == "SYN_LEG_1_ASK")["fields"]["price_or_volatility"].__setitem__("value", None),
            "wrong_quantity": lambda f: f["input_bundle"]["terms_catalog"][0]["fields"]["notional_schedule"]["value"]["rows"][0].__setitem__("quantity", 39),
            "wrong_fee_rule": lambda f: f["input_bundle"]["terms_catalog"][0]["fields"]["premium_and_fees"]["value"].__setitem__("fee_application", "UNKNOWN"),
            "wrong_quote_ref": lambda f: f["input_bundle"]["terms_catalog"][0]["fields"]["premium_and_fees"]["value"]["leg_quote_refs"][0].__setitem__("ask_quote_ref", "SYN_OPTION_ASK"),
            "wrong_fee_instrument": lambda f: next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"] if q["quote_id"] == "SYN_COMBO_FEE_PER_LEG_LOT")["fields"]["quote_convention"]["value"].__setitem__("instrument_ref", "OTHER"),
        }
        for name, mutate in defects.items():
            with self.subTest(name=name):
                f = fixture(key)
                mutate(f)
                rehash(f)
                self.assertEqual(run_combination_vertical(f)["status"], "INPUT_REJECTED")

    def test_premium_changes_with_actual_ask_and_short_bid(self):
        for key, quote_id, delta in (
            ("STRADDLE__CALL_AND_PUT_SAME_STRIKE", "SYN_LEG_1_ASK", 40),
            ("BULL_SPREAD__BULL_CALL", "SYN_LEG_2_BID", -40),
        ):
            with self.subTest(key=key):
                f = fixture(key)
                before = run_combination_vertical(f)
                quote = next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"]
                             if q["quote_id"] == quote_id)
                quote["fields"]["price_or_volatility"]["value"] += 1
                rehash(f)
                after = run_combination_vertical(f)
                self.assertEqual(after["status"], "TEST_ONLY_CALCULATED", after)
                self.assertEqual(after["premium_cny"] - before["premium_cny"], delta)
                self.assertEqual(after["scenarios"]["BASE"]["adopted_cny"] -
                                 before["scenarios"]["BASE"]["adopted_cny"], -delta)

    def test_crossed_quote_and_changed_payoff_expression_stop(self):
        key = "BULL_SPREAD__BULL_CALL"
        for defect in ("crossed", "payoff"):
            with self.subTest(defect=defect):
                f = fixture(key)
                if defect == "crossed":
                    quote = next(q for q in f["input_bundle"]["market_snapshots"][0]["quotes"]
                                 if q["quote_id"] == "SYN_LEG_1_BID")
                    quote["fields"]["price_or_volatility"]["value"] = 10000
                else:
                    expression = f["input_bundle"]["terms_catalog"][0]["fields"][
                        "payoff_definition"]["value"]["expression"]
                    expression["args"][0]["args"][0]["value"] = 2
                rehash(f)
                self.assertEqual(run_combination_vertical(f)["status"], "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
