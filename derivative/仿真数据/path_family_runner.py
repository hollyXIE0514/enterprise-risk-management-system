"""Isolated, deterministic scenario cashflows for batch-five test terms.

The path is a supplied zero-volatility synthetic forward scenario. Its
discounted cashflow is a scenario value, not a calibrated option quote,
production valuation, ModelRun, or enterprise result.
"""

from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.derivative.pricing_path import (BarrierPayoff, DigitalPayoff,
                                         ForwardStartPayoff)
from app.derivative.pricing_priority_path import (DoubleBarrierPayoff,
                                                  FixedAfterStartPayoff,
                                                  SeasonedLookbackPayoff,
                                                  WeightedAsianPayoff)

from path_family_fixture import TERMS


def _finite(value: object, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{name} must be numeric")
    number = float(value)
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError(f"{name} is outside finite domain")
    return number


def _hit(value: float, barrier: float, direction: str, inclusive: bool) -> bool:
    if direction == "UP":
        return value >= barrier if inclusive else value > barrier
    return value <= barrier if inclusive else value < barrier


def _payoff(structure: str, d: dict, path: tuple[float, ...],
            after: bool, forward_at_event: float) -> tuple[float, float, str]:
    event_price, terminal = path[1:]
    event_cash = 0.0
    outcome = "OBSERVED"
    if structure in ("FIXED_STRIKE_AVERAGE", "FLOATING_STRIKE_AVERAGE"):
        prior_weight = 1 if after else 0
        rule = WeightedAsianPayoff(
            "CALL", "FIXED" if structure.startswith("FIXED") else "FLOATING",
            d.get("strike"), (2,) if after else (1, 2),
            (1,) if after else (1, 1),
            event_price if after else 0, prior_weight)
        terminal_cash = rule(path)
    elif structure in ("SINGLE_BARRIER", "KNOCK_IN", "KNOCK_OUT"):
        direction, knock = d["barrier_kind"].split("_")
        hit_at_event = _hit(event_price, d["barrier"], direction, d["inclusive"])
        outcome = "TRIGGERED" if hit_at_event else "NOT_TRIGGERED"
        if after:
            hit_later = _hit(terminal, d["barrier"], direction, d["inclusive"])
            active = (hit_at_event or hit_later) if knock == "IN" else not (hit_at_event or hit_later)
            intrinsic = max((terminal - d["strike"]) * (1 if d["right"] == "CALL" else -1), 0)
            terminal_cash = intrinsic if active else d["rebate_at_expiry"]
        else:
            terminal_cash = BarrierPayoff(d["right"], d["strike"],
                d["barrier_kind"], d["barrier"], d["monitoring_indices"],
                d["inclusive"], d["rebate_at_expiry"])(path)
    elif structure == "DOUBLE_BARRIER":
        hit_at_event = event_price <= d["lower_barrier"] or event_price >= d["upper_barrier"]
        outcome = "TRIGGERED" if hit_at_event else "NOT_TRIGGERED"
        terminal_cash = DoubleBarrierPayoff(
            d["right"], d["strike"], "OUT", d["lower_barrier"],
            d["upper_barrier"], (2,) if after else (1, 2),
            d["inclusive"], d["inclusive"], d["rebate_at_expiry"],
            hit_at_event if after else False)(path)
    elif structure in ("FIXED_STRIKE_LOOKBACK", "FLOATING_STRIKE_LOOKBACK"):
        terminal_cash = SeasonedLookbackPayoff(
            "CALL", "FIXED" if structure.startswith("FIXED") else "FLOATING",
            d.get("strike"), (2,) if after else (1, 2),
            event_price if after else None)(path)
    elif structure == "FUTURE_STRIKE_FIXING":
        outcome = "FIXED"
        terminal_cash = (FixedAfterStartPayoff("CALL", event_price)(path)
                         if after else ForwardStartPayoff("CALL", d["strike_ratio"],
                                                          d["strike_fixing_index"])(path))
    elif structure == "TERM_DEFINED_LADDER":
        locked = _hit(event_price, d["ladder_level"], "UP", d["inclusive"])
        outcome = "LOCKED" if locked else "UNLOCKED"
        terminal_cash = d["locked_payoff"] if locked else max(terminal - d["base_strike"], 0)
    elif structure == "TERM_DEFINED_COMMODITY_SHARK_FIN":
        triggered = _hit(event_price, d["barrier"], "UP", d["inclusive"])
        outcome = "TRIGGERED" if triggered else "NOT_TRIGGERED"
        terminal_cash = (d["triggered_payment"] if triggered else
                         d["participation_rate"] * max(terminal - d["base_strike"], 0))
    elif structure == "DIGITAL":
        terminal_cash = DigitalPayoff("CALL", d["strike"], d["cash_payout"],
                                      d["inclusive"])(path)
    elif structure == "RANGE":
        in_range = d["lower"] <= terminal <= d["upper"]
        outcome = "IN_RANGE" if d["lower"] <= event_price <= d["upper"] else "OUT_OF_RANGE"
        terminal_cash = d["cash_payout"] if in_range else 0
    elif structure == "CORRIDOR":
        observed_count = sum(d["lower"] <= value <= d["upper"]
                             for value in (event_price, terminal))
        outcome = "IN_RANGE" if d["lower"] <= event_price <= d["upper"] else "OUT_OF_RANGE"
        terminal_cash = observed_count * d["coupon_per_observation"]
    elif structure == "RESET":
        strike = min(d["original_strike"], event_price)
        outcome = "RESET" if strike < d["original_strike"] else "UNCHANGED"
        terminal_cash = max(terminal - strike, 0)
    elif structure == "CHOOSER":
        if forward_at_event >= d["strike"]:
            outcome = "CALL_CHOSEN"
            terminal_cash = max(terminal - d["strike"], 0)
        else:
            outcome = "PUT_CHOSEN"
            terminal_cash = max(d["strike"] - terminal, 0)
    elif structure == "COMPOUND":
        inner_mark = max(forward_at_event - d["inner_strike"], 0)
        exercised = inner_mark > d["outer_strike"]
        outcome = "EXERCISED" if exercised else "LAPSED"
        event_cash = -d["outer_strike"] if exercised else 0
        terminal_cash = max(terminal - d["inner_strike"], 0) if exercised else 0
    else:
        raise ValueError("structure has no test calculation")
    return event_cash, terminal_cash, outcome


def run_case(case: dict, scenario: dict) -> dict:
    try:
        manifest, terms, market = case["manifest"], case["terms"], case["market"]
        if (manifest["classification"] != "SYNTHETIC_TEST_ONLY" or
            manifest["real_company_or_market_data_used"] is not False or
            manifest["route_status"] != "PLANNED" or
            manifest["generation"] != "SYN_COMPLETE_GENERATION_001" or
            manifest["company_id"] != "HUNAN_YUNENG_SYNTHETIC_TEST_CASE" or
            manifest["base_fixture_ref"] != "单企业业务基线.json"):
            raise ValueError("synthetic provenance, generation or route mismatch")
        structure = terms["structure"]
        if (manifest["case_id"] != terms["product_code"] + "__" + structure or
            structure not in TERMS or terms["definition"] != TERMS[structure]):
            raise ValueError("structure definition is absent or mismatched")
        if (terms["underlying_ref"] != "SYN_LITHIUM_FUTURE_JUL2030" or
            terms["currency"] != "CNY" or terms["unit"] != "CNY_PER_SYN_UNIT" or
            terms["event_index"] != 1 or terms["quantity"] != 10):
            raise ValueError("synthetic term context mismatch")
        event_at = datetime.fromisoformat(terms["event_at"])
        expiry_at = datetime.fromisoformat(terms["expiry_at"])
        if event_at.tzinfo is None or expiry_at.tzinfo is None or event_at >= expiry_at:
            raise ValueError("event and expiry order invalid")
        if (market["source_class"] != "SYNTHETIC_MARKET" or
            market["model"] != "DETERMINISTIC_SCENARIO_ZERO_VOL" or
            not market["snapshot_id"]):
            raise ValueError("synthetic market input mismatch")
        discounts = tuple(_finite(x, "discount factor", positive=True)
                          for x in market["discount_factors"])
        if len(discounts) != 2 or discounts[0] < discounts[1] or discounts[0] > 1:
            raise ValueError("discount factors invalid")
        stage = scenario["stage"]
        if stage not in ("before", "after"):
            raise ValueError("event stage invalid")
        observed, projected = scenario["observed"], scenario["projected"]
        if (not isinstance(observed, (tuple, list)) or
            not isinstance(projected, (tuple, list)) or
            len(observed) != (1 if stage == "before" else 2) or
            len(projected) != (2 if stage == "before" else 1)):
            raise ValueError("observed and projected path lengths invalid")
        if stage == "before":
            if scenario["event_observed_at"] is not None:
                raise ValueError("future event cannot have an observed timestamp")
        else:
            stamp = datetime.fromisoformat(scenario["event_observed_at"])
            if stamp != event_at:
                raise ValueError("observed event timestamp mismatch")
        path = tuple(_finite(x, "path level", positive=True)
                     for x in (*observed, *projected))
        forward = _finite(scenario["conditional_forward_at_event"],
                          "conditional forward", positive=True)
        if structure in ("CHOOSER", "COMPOUND") and forward != path[-1]:
            raise ValueError("zero-vol conditional forward and terminal path mismatch")
        event, expiry, outcome = _payoff(structure, terms["definition"],
                                          path, stage == "after", forward)
        amount = terms["quantity"]
        event_cash = amount * event
        expiry_cash = amount * expiry
        present_value = event_cash * discounts[0] + expiry_cash * discounts[1]
        return {"status": "TEST_ONLY_CALCULATED",
                "classification": "SYNTHETIC_TEST_ONLY",
                "case_id": manifest["case_id"],
                "generation": manifest["generation"],
                "event_state": "PENDING" if stage == "before" else outcome,
                "event_outcome": outcome if stage == "after" else None,
                "cashflows_cny": (event_cash, expiry_cash),
                "scenario_present_value_cny": present_value,
                "realized_event_cashflow_cny": event_cash if stage == "after" else 0,
                "remaining_present_value_at_base_cny": (
                    expiry_cash * discounts[1] if stage == "after" else present_value),
                "limit": "deterministic synthetic scenario only; no production valuation or enterprise effect"}
    except (KeyError, TypeError, ValueError, OverflowError, IndexError) as exc:
        return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
                "issues": [str(exc)]}
