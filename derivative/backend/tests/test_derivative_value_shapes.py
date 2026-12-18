"""Only structure and abstract references; no RiskCase case or quotes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.value_shapes import check_object_value


class ValueShapeTests(unittest.TestCase):
    def test_formula_accepts_bounded_reference_node(self):
        formula = {"expression_kind": "SCALAR", "result_unit": "price_unit",
                   "result_currency": None, "rounding_rule": "NONE",
                   "expression": {"op": "FIELD_REF", "ref_id": "source_field",
                                  "unit": "price_unit", "currency": None}}
        self.assertTrue(check_object_value("price_formula", formula).accepted)
        formula["expression"] = "some executable formula"
        self.assertFalse(check_object_value("price_formula", formula).accepted)

    def test_unknown_operation_and_missing_underlying_keys_rejected(self):
        formula = {"expression_kind": "SCALAR", "result_unit": "unit",
                   "result_currency": None, "rounding_rule": "NONE",
                   "expression": {"op": "EXEC", "args": []}}
        self.assertFalse(check_object_value("payoff_definition", formula).accepted)
        self.assertFalse(check_object_value(
            "underlying_index", {"underlying_kind": "FUTURE"}).accepted)
        formula["expression"] = {"op": [], "unit": "unit", "currency": None}
        self.assertFalse(check_object_value("payoff_definition", formula).accepted)

    def test_unknown_exercise_style_and_empty_schedule_rejected(self):
        self.assertFalse(check_object_value(
            "exercise_rule", {"style": "SIMILAR_TO_EUROPEAN"}).accepted)
        self.assertFalse(check_object_value(
            "quantity_schedule", {"schedule_kind": "DATED", "rows": []}).accepted)
        self.assertFalse(check_object_value("quantity_schedule", {
            "schedule_kind": "DATED", "rows": [{
                "period_start": "start", "period_end": "end", "quantity": None,
                "unit": "tonne", "status": "VARIABLE"}]}).accepted)


if __name__ == "__main__":
    unittest.main()
