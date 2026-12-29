"""Fixed-contract sensitivity experiments for the two-window synthetic book."""
from math import fsum, isfinite, isclose

from .sensitivities import finite_difference
from .simulation_multibatch_contract import pricing_inputs, vanilla_mark, _option_valuation
from .simulation_path_options import path_option_mark, path_option_state

VERSION = "WINDOW_SENSITIVITY_V1"
COARSE = (-10, 0, 10)
FINE = (-20, -10, 0, 10, 20)
KEYS = ("delta", "gamma", "vega")


def _leg_risk(offer, terms, factors, known):
    """Per tonne, before signs. Match existing bump sizes and half-step checks."""
    if "observation_dates" in offer:
        def price(p):
            return path_option_mark(offer, **p, known=known).value
    elif offer["exercise_style"] == "AMERICAN":
        def price(p):
            return vanilla_mark(p, terms["right"], terms["strike_cny_per_tonne"], True)
    else:
        _, _, metrics = _option_valuation(offer, terms, factors, 1)
        return {k: metrics[k]["position"] for k in KEYS}

    def estimate(value, error, floor):
        return value if isfinite(value) and error <= max(floor, .20 * abs(value)) else None

    # The two central differences share a base valuation (same path and terms).
    prices = {}
    def cached(p):
        key = p["forward"], p["volatility"]
        if key not in prices:
            prices[key] = price(p)
        return prices[key]

    result = dict.fromkeys(KEYS)
    try:
        price_diff = finite_difference(cached, factors, "forward", factors["forward"] * .03)
        result["delta"] = estimate(price_diff.first, price_diff.refinement_error, .005)
        result["gamma"] = estimate(price_diff.second*1000, price_diff.second_refinement_error*1000, .005)
        vol_diff = finite_difference(cached, factors, "volatility", min(.005, factors["volatility"]/2))
        result["vega"] = estimate(vol_diff.first*.01, vol_diff.refinement_error*.01, 2.)
    except (ValueError, ArithmeticError):
        # Never turn an out-of-domain shock into a zero sensitivity.
        pass
    return result


def _unit(offer, factors, known):
    if offer["product"] == "FUTURE":
        return dict(delta=offer["direction"], gamma=0., vega=0.)
    if factors["volatility"] <= 0:
        return dict.fromkeys(KEYS)
    try:
        buy = _leg_risk(offer, offer, factors, known)
        if "sold_right" not in offer:
            return buy
        sold = dict(right=offer["sold_right"], strike_cny_per_tonne=offer["sold_strike"])
        sell = _leg_risk(offer, sold, factors, known)
        return {k: buy[k]-sell[k] if None not in (buy[k], sell[k]) else None for k in KEYS}
    except (ValueError, ArithmeticError):
        return dict.fromkeys(KEYS)


def _parallel_remaining(legs, previous, end, as_of):
    # Each fixing keeps its ORIGINAL weight. Past fixings are not redistributed.
    return fsum(leg["sensitivity_tonnes"] * sum(max(previous,as_of) < d <= end for d in leg["dates"])
                / len(leg["dates"]) for leg in legs if leg["price_basis"] != "FIXED")


def _scale(unit, quantity, before):
    values = {k: None if unit[k] is None else round(unit[k]*quantity, 8) for k in KEYS}
    values["net"] = None if values["delta"] is None else round(before+values["delta"], 8)
    return values


def _summary(points, before):
    current = next(p for p in points if p["move"] == p["vol_pp"] == 0)
    valid = [p for p in points if p["net"] is not None]
    adverse = [p for p in valid if before*p["move"] < 0]
    def peak(rows):
        if not rows:
            return None
        return max(rows, key=lambda p:(abs(p["net"]), -abs(p["move"]), -abs(p["vol_pp"])))
    def magnitude(key):
        return max((abs(p[key]) for p in points if p[key] is not None), default=None)
    return dict(before=before, current=current, worst=peak(valid), adverse=peak(adverse),
                min_net=min((p["net"] for p in valid), default=None),
                max_net=max((p["net"] for p in valid), default=None),
                max_gamma=magnitude("gamma"), max_vega=magnitude("vega"),
                missing={k:sum(p[k] is None for p in points) for k in KEYS},
                reversals=sum(before*p["net"] < 0 for p in valid),
                amplified=sum(abs(p["net"]) > abs(before)+1e-7 for p in valid))


class WindowRisk:
    """Per-run cache. Prices, dates and quantities never leak across tasks."""
    def __init__(self, case, series, residual, legs):
        self.as_of = case["as_of"]
        self.params = case["quotes"]
        self.series = series
        self.residual = residual
        self.business = legs
        self.cache = {}
        self.windows = {item["hedge_end"]:item for item in series.values()}

    def _point(self, leg, market, before, move, vol_pp, day, anchored=None):
        forward = market["forward"] * (1+move/100)
        vol = self.params["implied_volatility"] + vol_pp/100
        known = ()
        if leg is None:
            values = dict(delta=0., gamma=0., vega=0., net=before)
        else:
            # The checkpoint assumes an immediate shock then a flat path through
            # the fixing date. Freeze observed levels when differentiating.
            known = tuple(forward for d in leg.get("observation_dates",[]) if d <= day)
            key = (leg["quote_id"], move, vol_pp, day)
            if key not in self.cache:
                factors = pricing_inputs(self.params, forward, day, leg["expiry"])
                factors["volatility"] = vol
                self.cache[key] = _unit(leg, factors, known)
            values = _scale(self.cache[key], leg["quantity_tonnes"], before)
            if anchored is not None and day == self.as_of and move == vol_pp == 0:
                # Prefer the independently checked contract result; a failed
                # independent check must not be filled from the scenario grid.
                for k in KEYS:
                    parts = [x["greeks"][k]["position"] for x in anchored]
                    value = fsum(parts) if None not in parts else None
                    if value is not None and values[k] is not None and not isclose(
                            value, values[k], rel_tol=1e-7, abs_tol=1e-6):
                        raise ValueError("敏感性网格与合约中心值不一致")
                    values[k] = value
                values["net"] = before+values["delta"] if values["delta"] is not None else None
        point = dict(move=move, vol_pp=vol_pp, forward=round(forward,6),
                     volatility=round(vol,8), **values)
        if known:
            point["fixings"] = list(known)
            point["observation"] = path_option_state(leg,dict(zip(leg["observation_dates"],known)))
        return point

    def evaluate(self, row, contract=None):
        detailed = contract is not None
        grid = FINE if detailed else COARSE
        vols = (-10,-5,0,5,10) if detailed else (-5,0,5)
        by_end = {leg["expiry"]:leg for leg in row["legs"]}
        if len(by_end)!=len(row["legs"]) or not by_end.keys() <= self.windows.keys():
            raise ValueError("动态敞口仅支持每期一个结构")
        periods = {}
        previous = self.as_of
        for end, market in sorted(self.windows.items()):
            before = self.residual[end]
            leg = by_end.get(end)
            anchor = None
            if detailed and leg:
                anchor = [x for x in contract["legs"] if x["offer_id"]==leg["quote_id"]]
                if len(anchor)!=1+int("sold_right" in leg):
                    raise ValueError("动态敞口与指定合约腿数不符")
            points = [self._point(leg, market, before, move, vol, self.as_of, anchor)
                      for vol in vols for move in grid]
            item = _summary(points,before)
            item["quote_id"] = leg["quote_id"] if leg else None
            if detailed:
                item.update(points=points, checkpoint=None)
                day = market["observations"][0]
                if self.as_of < day < end:
                    remaining = _parallel_remaining(self.business,previous,end,day)
                    later = [self._point(leg,market,remaining,move,0,day) for move in COARSE]
                    start, finish = item["current"]["net"], later[1]["net"]
                    drift = None if None in (start,finish) else round(abs(finish)-abs(start),8)
                    item["checkpoint"] = dict(date=day, before=remaining, points=later,
                                              absolute_change=drift)
            periods[end] = item
            previous = end
        return periods

    def screen(self, book):
        return {key:self.evaluate(book["candidates"][key]) for key in book["ranking"]}

    def details(self, book, screen, input_hash, protocol_hash):
        details = {key:self.evaluate(book["candidates"][key],book["comparison_contracts"][key])
                   for key in book["comparison_ids"]}
        return dict(version=VERSION, input_hash=input_hash, protocol_hash=protocol_hash,
                    as_of=self.as_of, screen=screen, plans=details,
                    basis="PARALLEL_SPOT_FUTURE_PER_WINDOW", checkpoint_path="SHOCK_THEN_FLAT",
                    price_moves=list(FINE), volatility_pp=[-10,-5,0,5,10])
