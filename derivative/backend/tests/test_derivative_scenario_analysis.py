"""Algebraic scenario identities only; no market path or enterprise case."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.cashflow_ledger import Cashflow
from app.derivative.scenario_analysis import (
    CandidateScenarioResult,
    Scenario,
    evaluate_scenarios,
    rank_extreme_loss,
)


DAY = date(2030, 1, 2)


def evaluate_algebra(factors):
    return (Cashflow("b", "identity", DAY, "UNIT", "BUSINESS", -2),
            Cashflow("h", "identity", DAY, "UNIT", "NEW_STRATEGY", factors["x"]))


def checked(candidate_id, values, complexity=(1, 0, 0)):
    scenarios = tuple(Scenario(name, "STRESS", {"x": x}) for name, x in values)
    return CandidateScenarioResult(candidate_id, "CHECKED", complexity,
                                   evaluate_scenarios(scenarios, evaluate_algebra))


class ScenarioAnalysisTests(unittest.TestCase):
    def test_only_supplied_factor_vectors_are_evaluated(self):
        scenarios = (Scenario("s1", "STRESS", {"x": 1}),
                     Scenario("s2", "STRESS", {"x": 3}))
        results = evaluate_scenarios(scenarios, evaluate_algebra)
        self.assertEqual(tuple(x.scenario_id for x in results), ("s1", "s2"))
        self.assertEqual(tuple(x.pnl.adopted_net for x in results), (-1, 1))

    def test_historical_vintage_after_decision_date_rejected(self):
        scenario = Scenario("old", "HISTORICAL_REPLAY", {"x": 1},
                            as_of=DAY, available_at=date(2030, 1, 3),
                            observed_at=DAY)
        with self.assertRaises(ValueError):
            evaluate_scenarios((scenario,), evaluate_algebra)

    def test_historical_observation_cannot_postdate_publication(self):
        scenario = Scenario("old", "HISTORICAL_REPLAY", {"x": 1},
                            as_of=date(2030, 1, 4),
                            available_at=date(2030, 1, 3),
                            observed_at=date(2030, 1, 4))
        with self.assertRaises(ValueError):
            evaluate_scenarios((scenario,), evaluate_algebra)

    def test_maximum_loss_precedes_better_mean_or_simplicity(self):
        a = checked("a", (("s1", 0), ("s2", 2)), (3, 1, 1))
        b = checked("b", (("s1", -1), ("s2", 3)), (1, 0, 0))
        result = rank_extreme_loss((a, b), ("s1", "s2"), ("s1", "s2"), 0)
        self.assertEqual(result.selected_id, "a")
        self.assertEqual(result.metrics["a"].maximum_loss, 2)
        self.assertEqual(result.metrics["b"].maximum_loss, 3)

    def test_tail_mean_then_complexity_break_ties(self):
        a = checked("a", (("s1", 0), ("s2", 2)), (3, 1, 0))
        b = checked("b", (("s1", 0), ("s2", 3)), (1, 0, 0))
        ranked = rank_extreme_loss((a, b), ("s1", "s2"),
                                   ("s1", "s2"), 0)
        self.assertEqual(ranked.selected_id, "b")
        c = checked("c", (("s1", 0), ("s2", 3)), (0, 0, 0))
        ranked = rank_extreme_loss((b, c), ("s1", "s2"),
                                   ("s1", "s2"), 0)
        self.assertEqual(ranked.selected_id, "c")

    def test_mismatched_scenario_set_rejected_and_suspended_not_ranked(self):
        a = checked("a", (("s1", 0), ("s2", 2)))
        with self.assertRaises(ValueError):
            rank_extreme_loss((a,), ("s1",), ("s1",), 0)
        suspended = CandidateScenarioResult("x", "SUSPENDED", (1,), ())
        result = rank_extreme_loss((suspended,), ("s1",), ("s1",), 0)
        self.assertIsNone(result.selected_id)
        self.assertEqual(result.excluded_ids, ("x",))


if __name__ == "__main__":
    unittest.main()
