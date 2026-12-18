"""Independent numerical and accounting failure modes."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.calculation_checks import (
    check_finite_values,
    check_independent_value,
    check_ledger_reconciliation,
    check_sensitivity_convergence,
)
from app.derivative.cashflow_ledger import Cashflow
from app.derivative.sensitivities import finite_difference


DAY = date(2030, 1, 2)


class CalculationCheckTests(unittest.TestCase):
    def test_reported_ledger_mismatch_fails(self):
        flows = (Cashflow("a", "identity", DAY, "UNIT", "BUSINESS", 2),)
        result = check_ledger_reconciliation(flows, {DAY: 0.5},
                                             reported_nominal=3,
                                             reported_pv=1, tolerance=0)
        self.assertFalse(result.passed)

    def test_nonfinite_result_fails(self):
        result = check_finite_values({"price": 1, "delta": float("nan")})
        self.assertFalse(result.passed)

    def test_independent_method_disagreement_fails(self):
        result = check_independent_value(1, 1.1,
                                         absolute_tolerance=0.01,
                                         relative_tolerance=0)
        self.assertFalse(result.passed)
        self.assertTrue(check_independent_value(1, 1.001,
                                                absolute_tolerance=0.01,
                                                relative_tolerance=0).passed)

    def test_kink_gamma_fails_bump_convergence(self):
        greek = finite_difference(lambda x: abs(x["x"]),
                                  {"x": 0}, "x", 0.1)
        result = check_sensitivity_convergence(greek,
                                               absolute_tolerance=0.001,
                                               relative_tolerance=0.001)
        self.assertFalse(result.passed)

    def test_smooth_quadratic_passes_bump_convergence(self):
        greek = finite_difference(lambda x: x["x"] ** 2,
                                  {"x": 2}, "x", 0.01)
        self.assertTrue(check_sensitivity_convergence(
            greek, absolute_tolerance=1e-8, relative_tolerance=1e-8).passed)


if __name__ == "__main__":
    unittest.main()
