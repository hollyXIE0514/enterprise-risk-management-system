"""Frozen identity and complexity checks; no RiskCase or market input."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.enterprise_pnl import EnterprisePnl
from app.derivative.scenario_analysis import CandidateScenarioResult, ScenarioPnl
from app.derivative.selection import (
    ComplexityComponents,
    EvaluationProtocol,
    StrategyEvaluation,
    select_checked_strategies,
)


H = "a" * 64


class SelectionGateTests(unittest.TestCase):
    def protocol(self):
        return EvaluationProtocol("v1", H, "suite", ("severe",),
                                  ("severe",), 0)

    def test_no_checked_candidate_cannot_force_a_winner(self):
        complexity = ComplexityComponents(1, 0, 0, 0, 0)
        result = select_checked_strategies(self.protocol(), (
            StrategyEvaluation(CandidateScenarioResult(
                "p", "SUSPENDED", complexity.as_tuple(), ()), H, "suite",
                complexity, (), (), ()),
        ))
        self.assertIsNone(result.selected_id)
        self.assertIn("p", result.excluded_ids)

    def test_stale_hash_and_hidden_complexity_rejected(self):
        complexity = ComplexityComponents(1, 0, 0, 0, 0)
        suspended = CandidateScenarioResult("p", "SUSPENDED", (2, 0, 0, 0, 0), ())
        with self.assertRaises(ValueError):
            select_checked_strategies(self.protocol(), (
                StrategyEvaluation(suspended, H, "suite", complexity, (), (), ()),))
        with self.assertRaises(ValueError):
            select_checked_strategies(self.protocol(), (
                StrategyEvaluation(CandidateScenarioResult(
                    "p", "SUSPENDED", complexity.as_tuple(), ()),
                    "b" * 64, "suite", complexity, (), (), ()),))

    def test_invalid_protocol_group_rejected(self):
        invalid = EvaluationProtocol("v1", H, "suite", ("a",), ("missing",), 0)
        with self.assertRaises(ValueError):
            select_checked_strategies(invalid, ())

    def test_equal_checked_loss_chooses_lower_complexity(self):
        simple = ComplexityComponents(1, 0, 0, 0, 0)
        complex_ = ComplexityComponents(2, 1, 0, 0, 0)
        pnl = EnterprisePnl("UNIT", {}, -1, -1, 0)
        evaluations = tuple(StrategyEvaluation(
            CandidateScenarioResult(name, "CHECKED", complexity.as_tuple(),
                                    (ScenarioPnl("severe", "STRESS", pnl),)),
            H, "suite", complexity, (), (name + "-run",),
            (name + "-check",))
            for name, complexity in (("complex", complex_), ("simple", simple)))
        result = select_checked_strategies(self.protocol(), evaluations)
        self.assertEqual(result.selected_id, "simple")
        self.assertEqual(result.metrics["simple"].maximum_loss, 1)


if __name__ == "__main__":
    unittest.main()
