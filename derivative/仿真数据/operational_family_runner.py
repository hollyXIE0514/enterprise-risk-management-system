"""Isolated test-only frozen-path ledger for quantity and operational terms.

This is a path cash-flow replay of explicit invented terms, not a model
valuation, an optimal nomination policy, or a production term adapter.
"""

from __future__ import annotations

import math


def _number(value, name, *, nonnegative=False, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    value = float(value)
    if not math.isfinite(value) or (nonnegative and value < 0) or (positive and value <= 0):
        raise ValueError(f"{name} is outside its allowed domain")
    return value


def _series(values, length, name, *, nonnegative=False):
    if not isinstance(values, (list, tuple)) or len(values) != length:
        raise ValueError(f"{name} needs one entry per period")
    return [_number(v, name, nonnegative=nonnegative) for v in values]


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _quantity_terms(t):
    strike = _number(t["strike"], "strike")
    base = _number(t["base_quantity"], "base quantity", positive=True)
    multiple = _number(t["adverse_multiplier"], "adverse multiplier", positive=True)
    prior = _number(t["prior_quantity"], "prior quantity", nonnegative=True)
    gain = _number(t["prior_gain"], "prior gain", nonnegative=True)
    barrier = (None if t["knockout_level"] is None else
               _number(t["knockout_level"], "knockout level"))
    target = (None if t["target_gain"] is None else
              _number(t["target_gain"], "target gain", positive=True))
    _require(type(t["prior_terminated"]) is bool and
             t["event_order"] == "KNOCKOUT_QUANTITY_TARGET",
             "quantity event order or seasoned state missing")
    _require(target is None or gain <= target, "prior target progress exceeds target")
    return strike, base, multiple, prior, gain, barrier, target


def _quantity_path(structure, t, spot):
    strike, base, multiple, prior, gain, barrier, target = _quantity_terms(t)
    buyer = structure != "DEACCUMULATOR"
    ended = t["prior_terminated"] or (target is not None and gain == target)
    terminal = "PRIOR_TERMINATED" if ended else "SETTLED"
    ledger = []
    for level in spot:
        quantity = cash = 0.0
        if not ended:
            knocked = barrier is not None and (
                level >= barrier if buyer else level <= barrier)
            if knocked:
                ended, terminal = True, "KNOCKED_OUT"
            else:
                unit_gain = (level - strike) if buyer else (strike - level)
                quantity = base * (multiple if unit_gain < 0 else 1)
                cash = quantity * unit_gain
                if target is not None and cash > target - gain:
                    cash = target - gain
                    quantity = cash / unit_gain
                prior += quantity
                gain += max(cash, 0)
                if target is not None and gain >= target:
                    ended, terminal = True, "TARGET_REACHED"
        ledger.append((quantity, cash, {"cumulative_quantity": prior,
                                         "target_progress": gain}))
    return ledger, terminal


def _nominations(t, n):
    _require(t["nomination_locked"] is True, "nominations must be locked")
    return _series(t["nomination"], n, "nomination")


def _operational_path(structure, t, spot):
    n = len(spot)
    nomination = _nominations(t, n)
    ledger = []
    if structure in ("SWING", "FLEXIBLE_DELIVERY"):
        strike = _number(t["strike"], "strike")
        lows = _series(t["period_min"], n, "period minimum", nonnegative=True)
        highs = _series(t["period_max"], n, "period maximum", nonnegative=True)
        for q, low, high in zip(nomination, lows, highs):
            _require(low <= q <= high, "nomination violates period bounds")
        if structure == "SWING":
            used = _number(t["prior_used"], "prior used", nonnegative=True)
            total_min = _number(t["total_min"], "total minimum", nonnegative=True)
            total_max = _number(t["total_max"], "total maximum", nonnegative=True)
            _require(total_min <= used + sum(nomination) <= total_max,
                     "swing total rights violated")
            for q, price in zip(nomination, spot):
                used += q
                ledger.append((q, q * (price - strike), {"used_rights": used}))
        else:
            inventory = _number(t["initial_inventory"], "initial inventory", nonnegative=True)
            terminal = _number(t["terminal_quantity"], "terminal quantity", nonnegative=True)
            _require(sum(nomination) == terminal, "delivery terminal quantity violated")
            for q, price in zip(nomination, spot):
                inventory -= q
                _require(inventory >= 0, "delivery exceeds inventory")
                ledger.append((q, q * (price - strike), {"inventory": inventory}))
    elif structure == "STORAGE":
        inventory = _number(t["initial_inventory"], "initial inventory", nonnegative=True)
        terminal = _number(t["terminal_inventory"], "terminal inventory", nonnegative=True)
        capacity = _number(t["capacity"], "capacity", nonnegative=True)
        inject = _number(t["injection_limit"], "injection limit", nonnegative=True)
        withdraw = _number(t["withdrawal_limit"], "withdrawal limit", nonnegative=True)
        fee = _number(t["fee_per_unit"], "fee", nonnegative=True)
        loss = _number(t["loss_per_period"], "period loss", nonnegative=True)
        _require(loss < 1 and inventory <= capacity and terminal <= capacity,
                 "storage loss or capacity invalid")
        for q, price in zip(nomination, spot):
            _require(-withdraw <= q <= inject, "storage rate exceeded")
            inventory = (inventory + q) * (1 - loss)
            _require(0 <= inventory <= capacity, "storage inventory outside capacity")
            ledger.append((q, -q * price - abs(q) * fee,
                           {"inventory": inventory}))
        _require(abs(inventory - terminal) < 1e-10, "terminal inventory violated")
    elif structure == "TOLLING":
        output = _series(t["output_price"], n, "output price")
        capacity = _series(t["capacity"], n, "capacity", nonnegative=True)
        yield_rate = _number(t["output_yield"], "output yield", positive=True)
        input_rate = _number(t["input_per_unit"], "input rate", positive=True)
        cost = _number(t["variable_cost"], "variable cost", nonnegative=True)
        inventory = _number(t["initial_input_inventory"], "input inventory", nonnegative=True)
        terminal = _number(t["terminal_input_inventory"], "terminal input inventory", nonnegative=True)
        for q, cap, input_price, output_price in zip(nomination, capacity, spot, output):
            _require(0 <= q <= cap, "tolling nomination exceeds capacity")
            inventory -= q * input_rate
            _require(inventory >= 0, "tolling input inventory exhausted")
            cash = q * (yield_rate * output_price - input_rate * input_price - cost)
            ledger.append((q, cash, {"input_inventory": inventory,
                                     "output_quantity": q * yield_rate}))
        _require(abs(inventory - terminal) < 1e-10, "tolling terminal inventory violated")
    else:
        raise ValueError("unsupported operational structure")
    return ledger, "SETTLED"


def run_case(case: dict) -> dict:
    """Replay one locked synthetic scenario and fail closed on incomplete terms."""
    try:
        m, market, t = case["manifest"], case["market"], case["terms"]
        structure = m["structure"]
        quantity = structure in {"ACCUMULATOR", "DEACCUMULATOR", "TARGET_REDEMPTION"}
        _require(m["classification"] == "SYNTHETIC_TEST_ONLY" and
                 m["permission"] == "TEST_ONLY_NO_ENTERPRISE_INFERENCE" and
                 m["model_catalog_status"] == "PLANNED" and
                 m["company_id"] == "HUNAN_YUNENG_SYNTHETIC_TEST_CASE" and
                 m["base_fixture_ref"] == "单企业业务基线.json" and
                 m["generation_id"] == "SYN_COMPLETE_GENERATION_001" and
                 m["product_code"] == ("QUANTITY_OR_TERMINATION_OPTION" if quantity
                                       else "OPERATIONAL_OPTIONALITY"),
                 "synthetic provenance or product identity invalid")
        _require(market["source_classification"] == "SYNTHETIC_MARKET" and
                 t["source_classification"] == "SYNTHETIC_CONTRACT" and
                 t["required_marker"] == "EXPLICIT_TERMS_V1" and
                 market["currency"] == "CNY" and
                 market["price_unit"] == "CNY/tonne" and
                 t["quantity_unit"] == "tonne", "source or unit mismatch")
        periods = t["periods"]
        _require(isinstance(periods, (list, tuple)) and len(periods) > 1 and
                 len(set(periods)) == len(periods), "period schedule invalid")
        spot = _series(market["spot"], len(periods), "spot")
        discounts = _series(market["discount_factors"], len(periods),
                            "discount factor", nonnegative=True)
        _require(all(x > 0 for x in discounts), "discount factors must be positive")
        raw, state = (_quantity_path(structure, t, spot) if quantity else
                      _operational_path(structure, t, spot))
        ledger = [{"period": period, "quantity": q, "cashflow": cash,
                   "discount_factor": discount, **extra}
                  for period, discount, (q, cash, extra) in zip(periods, discounts, raw)]
        npv = math.fsum(x["cashflow"] * x["discount_factor"] for x in ledger)
        _require(math.isfinite(npv), "discounted cash flow overflow")
        return {"status": "TEST_ONLY_PATH_CASHFLOW",
                "classification": "SYNTHETIC_TEST_ONLY", "structure": structure,
                "company_id": m["company_id"], "periods": ledger,
                "terminal_state": state, "discounted_cashflow": npv,
                "model_catalog_status": "PLANNED",
                "limit": "locked synthetic path cash flow; no fair-value model, optimal policy, enterprise PnL or DerivativesBundle"}
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
                "issues": [str(exc)]}
