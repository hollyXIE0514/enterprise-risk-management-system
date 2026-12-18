"""Synthetic expiry checks and undiscounted changes, isolated from selection."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from math import fsum, isclose

from .simulation_multibatch import _keyed, _margin, _observed_path, _replay_candidate, _unit_cash, selected_contract


def _amount(value):
    return dict(value=str(Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)), unit="CNY")


def measurements(result, cid, proposals):
    profile = result["profiles"]["BASE"]
    replay = profile.get("replays", {}).get(cid, {})
    if not proposals or replay.get("status") != "COMPLETE" or replay.get("decision_candidate") != cid:
        raise ValueError("指定方案没有完整回放")
    dates, inputs = result["dates"], result["inputs"]
    params = inputs["quotes"]
    series = _keyed(params["series"])
    anchor, relative, path = _observed_path(inputs["observed_market"], series, dates)
    indices = {day:i for i,day in enumerate(dates)}
    fractions = [(date.fromisoformat(b) - date.fromisoformat(a)).days / 365 for a,b in zip(dates, dates[1:])]
    offers = profile["candidates"][cid]["legs"]
    if [p["structure"] for p in proposals] != offers:
        raise ValueError("指定方案条款错配")
    contract = selected_contract(cid, profile["candidates"][cid], series, inputs)
    if contract["legs"] != [leg for proposal in proposals for leg in proposal["components"]]:
        raise ValueError("指定合约腿与初始估值不一致")
    cash = {o["quote_id"]: _unit_cash(o, path, indices, fractions, params) for o in offers}
    scratch = dict(profile, replays={})
    _replay_candidate(scratch, cid, cash, path, indices, dates, anchor, relative)
    if scratch["replays"][cid] != replay:
        raise ValueError("回放与行情、结算条款不一致")

    windows = sorted(profile["residual_tonnes"])
    periods = dict(zip(windows, [inputs["as_of"]] + windows[:-1]))
    values = {}
    for proposal, settlement in zip(proposals, replay["settlements"], strict=True):
        offer = proposal["structure"]
        qty, end = offer["quantity_tonnes"], offer["expiry"]
        legs = [leg for leg in profile["business_legs"] if leg["price_basis"] != "FIXED"
                and leg["kind"] != "已有期货" and periods[end] < leg["dates"][-1] <= end]
        exposure = fsum(leg["sensitivity_tonnes"] for leg in legs)
        if (not exposure or not isclose(exposure + profile["existing_sensitivity_tonnes"][end],
                                        profile["residual_tonnes"][end])
                or any(min(leg["dates"]) <= periods[end] for leg in legs)):
            raise ValueError("经营敞口跨期或与台账不一致")
        movement = _margin(legs, path, indices) - fsum(leg["fixed_cny"] for leg in legs)
        # A collar is one structure. Net signed inception marks of both legs once.
        inception = fsum(c["model_value_per_tonne"] * c["quantity_tonnes"] for c in proposal["components"])
        values[proposal["proposal_id"]] = dict(
            instrument_fv=_amount(settlement["gross_pnl_cny"] - inception),
            hedged_pv=_amount(movement * qty / abs(exposure)),
            inception_mark=_amount(inception), gross_settlement=_amount(settlement["gross_pnl_cny"]),
            business_change=_amount(movement), business_tonnes=abs(exposure), quantity_tonnes=qty,
            window_start_exclusive=periods[end], window_end=end)
    return values
