from copy import deepcopy
import json
from pathlib import Path
import unittest

from backend.app.derivative import simulation_multibatch as mb
from backend.app.derivative.pricing_model_registry import VERSION, pricing_routes


class PricingRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[2] / "仿真数据/湖南裕能业务原型_v2.json"
        cls.case = json.loads(path.read_bytes())
        cls.series = mb._keyed(cls.case["quotes"]["series"])
        cls.quotes = mb._quote_terms(cls.case, cls.series)

    def scan(self, quotes, case=None):
        case = self.case if case is None else case
        return pricing_routes(case, self.series, quotes, mb._digest(case))

    def test_routes_are_a_sidecar_and_do_not_claim_cross_model_validation(self):
        before = deepcopy(self.quotes)
        audit = self.scan(self.quotes)
        self.assertEqual(self.quotes, before)
        self.assertEqual(audit["input_hash"], mb._digest(self.case))
        self.assertEqual(audit["version"], VERSION)
        self.assertEqual(set(self.quotes), set(audit["by_quote"]))
        self.assertEqual({q["product"] for q in self.quotes.values()}, set(mb.PRODUCT_NAMES))
        for key, quote in self.quotes.items():
            route = audit["by_quote"][key]
            product = quote["product"]
            if product == "FUTURE":
                self.assertEqual(route["comparison_status"], "NOT_APPLICABLE")
                continue
            self.assertEqual(route["comparison_status"], "NOT_RUN")
            self.assertEqual(route["model_id"], "LOGNORMAL_FUTURES")
            self.assertEqual(route["comparison_model_id"], "BACHELIER")
            if product == "OTC_COLLAR":
                self.assertEqual(route["method_id"], "BLACK76")
            elif quote["exercise_style"] == "AMERICAN":
                self.assertEqual(route["reference_method_id"], "FUTURES_FINITE_DIFFERENCE")
            else:
                self.assertEqual(route["reference_method_id"], "FULL_PATH_MONTE_CARLO")

    def test_incompatible_structures_are_rejected(self):
        for product, patch in (
            ("FUTURE", {"strike_cny_per_tonne": 20}),
            ("FUTURE", {"product": "UNKNOWN"}),
            ("OTC_COLLAR", {"exercise_style": "AMERICAN"}),
            ("OTC_COLLAR", {"sold_right": "CALL"}),
            ("LISTED_COLLAR", {"sold_strike": -2}),
            ("AMERICAN_CALL", {"strike_cny_per_tonne": float("nan")}),
            ("AMERICAN_CALL", {"right": "PUT"}),
            ("AMERICAN_CALL", {"venue": "OTC"}),
            ("AMERICAN_CALL", {"expiry": "2020-01-01"}),
            ("OTC_ASIAN_CALL", {"observation_dates": []}),
            ("OTC_ASIAN_CALL", {"barrier_type": "UP_IN"}),
            ("OTC_BARRIER_CALL", {"touch_rule": "STRICT"}),
            ("OTC_BARRIER_CALL", {"barrier_type": "DOWN_IN"}),
        ):
            with self.subTest(product=product, patch=patch), self.assertRaises(ValueError):
                q = next(v for v in self.quotes.values() if v["product"] == product and v["direction"] == 1)
                key = q["quote_id"].replace(product, patch.get("product", product))
                self.scan({key: {**q, **patch, "quote_id": key}})

    def test_invalid_market_inputs_or_real_cases_cannot_use_simulation_routes(self):
        for name, value in (("classification", "VERIFIED"), ("currency", "USD")):
            with self.subTest(field=name), self.assertRaises(ValueError):
                self.scan(self.quotes, {**self.case, name: value})
        for value in (-0.1, True, float("inf")):
            case = deepcopy(self.case)
            case["quotes"]["implied_volatility"] = value
            with self.subTest(volatility=value), self.assertRaisesRegex(ValueError, "参数无效"):
                pricing_routes(case, self.series, self.quotes, "test")

    def test_quote_keys_are_bound_to_terms(self):
        with self.assertRaisesRegex(ValueError, "报价编号"):
            self.scan({"wrong": next(iter(self.quotes.values()))})
