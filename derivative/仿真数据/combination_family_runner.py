"""Isolated deterministic calculation of synthetic named option combinations.

This does not wire a production term adapter, ModelRun or DerivativesBundle.
"""

from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.derivative.pricing_analytic import price_black76
from app.derivative.pricing_strategies import (
    StrategyLeg, price_named_strategy, strategy_payoff_at_expiry,
)


def _number(value: object, *, minimum: float = 0, strict: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("market number is missing or invalid")
    value = float(value)
    if not math.isfinite(value) or value < minimum or (strict and value == minimum):
        raise ValueError("market number is outside its allowed domain")
    return value


def run_case(case: dict) -> dict:
    try:
        manifest = case["manifest"]
        if (manifest["classification"] != "SYNTHETIC_TEST_ONLY" or
                manifest["company_id"] != "HUNAN_YUNENG_SYNTHETIC_TEST_CASE" or
                manifest["base_fixture_ref"] != "单企业业务基线.json" or
                manifest["generation_id"] != "SYN_COMPLETE_GENERATION_001" or
                manifest["real_company_or_market_data_used"] is not False):
            raise ValueError("synthetic-only provenance required")
        terms, market = case["terms"], case["market"]
        if manifest["case_id"] != terms["product_code"] + "__" + terms["structure"]:
            raise ValueError("case and structure identity mismatch")
        as_of = datetime.fromisoformat(market["as_of"])
        if as_of.tzinfo is None:
            raise ValueError("market as-of needs timezone")
        quotes = {q["quote_id"]: q for q in market["option_quotes"]}
        vols = {v["quote_id"]: v for v in market["vol_surface_nodes"]}
        if (len(quotes) != len(market["option_quotes"]) or
                len(vols) != len(market["vol_surface_nodes"])):
            raise ValueError("duplicate quote or volatility node")
        forward_node, discount_node = market["forward_curve"], market["discount_curve"]
        forward = _number(forward_node["forward"], strict=True)
        discount = _number(discount_node["discount_factor"], strict=True)
        maturity = _number(market["time_to_expiry_years"], strict=True)
        priced_legs = []
        leg_prices = []
        for raw in terms["legs"]:
            quote = quotes[raw["quote_id"]]
            vol_node = vols[raw["quote_id"]]
            for name in ("right", "strike"):
                if quote[name] != raw[name] or vol_node[name] != raw[name]:
                    raise ValueError("quote or vol node does not match leg terms")
            for name in ("underlying_ref", "expiry_ref", "currency", "unit"):
                if quote[name] != raw[name]:
                    raise ValueError("quote context does not match leg terms")
            if (quote["snapshot_id"] != market["snapshot_id"] or
                    forward_node["underlying_ref"] != raw["underlying_ref"] or
                    forward_node["expiry_ref"] != raw["expiry_ref"] or
                    discount_node["settlement_ref"] != raw["settlement_ref"]):
                raise ValueError("market snapshot or curve context mismatch")
            observed = datetime.fromisoformat(quote["observed_at"])
            until = datetime.fromisoformat(quote["executable_until"])
            if observed.tzinfo is None or until.tzinfo is None or not observed <= as_of <= until:
                raise ValueError("leg quotes are not simultaneously executable")
            bid = _number(quote["bid"])
            ask = _number(quote["ask"])
            if bid > ask:
                raise ValueError("crossed executable quote")
            amount = _number(raw["quantity"], strict=True) * _number(
                raw["contract_multiplier"], strict=True)
            if _number(quote["depth_units"]) < amount:
                raise ValueError("insufficient executable depth")
            unit_price = ask if raw["position_side"] == "LONG" else bid
            model_price = price_black76(forward, raw["strike"],
                                        _number(vol_node["volatility"]),
                                        maturity, discount, raw["right"])
            priced_legs.append(StrategyLeg(raw["leg_id"], raw["right"],
                                            raw["strike"], raw["position_side"],
                                            raw["quantity"], raw["contract_multiplier"],
                                            unit_price, raw["underlying_ref"],
                                            raw["expiry_ref"], raw["settlement_ref"],
                                            raw["currency"]))
            leg_prices.append({"leg_id": raw["leg_id"], "quote_id": raw["quote_id"],
                               "side": raw["position_side"], "executable_unit_price": unit_price,
                               "model_unit_price": model_price})
        priced = price_named_strategy(terms["product_code"], tuple(priced_legs))
        payoff = {str(s): strategy_payoff_at_expiry(
            terms["product_code"], tuple(priced_legs), s)
                  for s in case["expiry_scenarios"]}
        return {"status": "TEST_ONLY_CALCULATED",
                "classification": "SYNTHETIC_TEST_ONLY",
                "case_id": manifest["case_id"], "snapshot_id": market["snapshot_id"],
                "net_premium": priced.present_value,
                "leg_present_values": list(priced.leg_present_values),
                "leg_prices": leg_prices, "gross_payoff": payoff,
                "net_cashflow": {s: p - priced.present_value for s, p in payoff.items()},
                "limit": "isolated synthetic pricing; no production route or enterprise effect"}
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
                "issues": [str(exc)]}
