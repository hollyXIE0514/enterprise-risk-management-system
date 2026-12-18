"""Dimensionless state and date identities; no historical market series."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.cashflow_ledger import Cashflow
from app.derivative.historical_replay import (
    HistoricalObservation,
    ReplayTransition,
    replay_history,
)


A, B, C = date(2030, 1, 1), date(2030, 1, 2), date(2030, 1, 3)


def algebraic_step(state, factors, as_of):
    x = factors["x"]
    p = state["p"]
    return ReplayTransition({"p": p + 1}, (
        Cashflow(f"business-{as_of}", "identity", as_of, "UNIT", "BUSINESS", -x),
        Cashflow(f"hedge-{as_of}", "identity", as_of, "UNIT", "NEW_STRATEGY", p * x),
    ))


class HistoricalReplayTests(unittest.TestCase):
    def test_two_step_state_transition_and_cumulative_cash(self):
        points = (HistoricalObservation(A, A, A, {"x": 1}),
                  HistoricalObservation(B, B, B, {"x": 2}))
        result = replay_history(points, {"p": 1}, algebraic_step)
        self.assertEqual(tuple(day.net_cashflow for day in result.days), (0, 2))
        self.assertEqual(tuple(day.cumulative_cashflow for day in result.days),
                         (0, 2))
        self.assertEqual(result.final_state["p"], 3)
        self.assertEqual(result.enterprise_pnl.adopted_net, 2)

    def test_publication_after_decision_and_reversed_dates_rejected(self):
        late = HistoricalObservation(B, A, C, {"x": 1})
        with self.assertRaises(ValueError):
            replay_history((late,), {"p": 1}, algebraic_step)
        points = (HistoricalObservation(B, B, B, {"x": 1}),
                  HistoricalObservation(A, A, A, {"x": 2}))
        with self.assertRaises(ValueError):
            replay_history(points, {"p": 1}, algebraic_step)

    def test_future_dated_cashflow_and_duplicate_ids_rejected(self):
        point = HistoricalObservation(A, A, A, {"x": 1})

        def future_step(state, factors, as_of):
            return ReplayTransition(state, (
                Cashflow("future", "identity", B, "UNIT", "BUSINESS", 1),))

        with self.assertRaises(ValueError):
            replay_history((point,), {"p": 1}, future_step)

        def duplicate_step(state, factors, as_of):
            return ReplayTransition(state, (
                Cashflow("same", "identity", as_of, "UNIT", "BUSINESS", 1),))

        with self.assertRaises(ValueError):
            replay_history((point, HistoricalObservation(B, B, B, {"x": 1})),
                           {"p": 1}, duplicate_step)


if __name__ == "__main__":
    unittest.main()
