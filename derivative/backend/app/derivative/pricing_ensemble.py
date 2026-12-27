"""Flat-volatility stress comparison for the synthetic futures-option book only."""
from datetime import date
from functools import lru_cache
from math import exp, fsum, hypot, isclose, isfinite, log, pi, sqrt
from random import Random
from statistics import median, pstdev, stdev

from .pricing_analytic import price_bachelier, price_black76
from .pricing_finite_difference import price_spot_fd
from .pricing_quadrature import price_lognormal_quadrature, price_normal_quadrature
from .simulation_multibatch_contract import pricing_inputs, vanilla_mark
from .simulation_path_options import path_option_mark, _payoff


VERSION = "SYNTHETIC_MODEL_REVIEW_V2"
BASE = "LOGNORMAL_FUTURES"
NORMAL = "BACHELIER"
# Research tolerances in CNY/t. No market-accuracy or production limit is inferred.
QUADRATURE_LIMIT = 0.20
GRID_LIMIT = 80.0


def normal_scale(f):
    """Match the ATM European call once per maturity, never the target strike smile."""
    forward, t = f['forward'], f['expiry_years']
    df = exp(-f['annual_rate'] * t)
    atm = price_black76(forward, forward, f['volatility'], t, df, 'CALL')
    vol = atm * sqrt(2*pi/t) / df
    if not isclose(price_bachelier(forward, forward, vol, t, df, 'CALL'), atm, abs_tol=1e-8):
        raise ValueError('平值校准未通过')
    return vol, atm


def _normal_american(f, vol, strike, right, steps, trinomial=False):
    """Arithmetic martingale lattice with exercise at every date."""
    dt = f['expiry_years'] / steps
    dx = vol * sqrt(dt * (3 if trinomial else 1))
    discount = exp(-f['annual_rate'] * dt)
    sign = 1 if right == 'CALL' else -1
    spacing = 1 if trinomial else 2
    intrinsic = [max(0., sign*(f['forward'] - strike + j*dx)) for j in range(-steps, steps+1)]
    v = intrinsic[::spacing]
    for n in range(steps-1, -1, -1):
        offset = steps - n
        if trinomial:
            v = [max(intrinsic[offset+i], discount*(v[i]+4*v[i+1]+v[i+2])/6)
                 for i in range(2*n+1)]
        else:
            v = [max(intrinsic[offset+2*i], discount*(v[i]+v[i+1])/2) for i in range(n+1)]
    return v[0]


def _check(price, reference, tolerance, *, coarse=None, se=0., reference_se=0., **details):
    error = abs(price-reference)
    refinement = abs(reference-coarse) if coarse is not None else None
    if (not all(isfinite(v) and v >= 0 for v in (price, reference, se, reference_se, tolerance))
            or (coarse is not None and not isfinite(coarse))
            or max(error, refinement or 0) > tolerance):
        raise ValueError(f'定价复核未通过，价差 {error:.4g}，容差 {tolerance:.4g} 元/吨')
    return dict(price=price, reference=reference, difference=error, tolerance=tolerance,
                refinement=refinement, standard_error=se, reference_standard_error=reference_se, **details)


def _simulation_check(f, value, reference, se, reference_se, **details):
    # Scaled by the underlying to cover near-zero marks; both streams must pass.
    cap = .002*f['forward']
    if max(se, reference_se) > cap:
        raise ValueError('抽样标准误超过标的价格的千分之二')
    return _check(value, reference, max(1., 4*hypot(se, reference_se)), se=se,
                  reference_se=reference_se, se_cap=cap, **details)


def _normal_path(q, f, vol):
    expiry = date.fromisoformat(q['expiry'])
    times = [f['expiry_years']-(expiry-date.fromisoformat(d)).days/365 for d in q['observation_dates']]
    intervals = [b-a for a,b in zip([0.]+times, times)]
    if min(intervals) <= 0:
        raise ValueError('观察期不匹配')
    scales = [vol*sqrt(dt) for dt in intervals]
    payoff, df = _payoff(q), exp(-f['annual_rate']*f['expiry_years'])
    def simulate(seed, paths):
        rng = Random(seed)
        samples = []
        for _ in range(paths):
            level, series = f['forward'], []
            for scale in scales:
                level += rng.gauss(0., scale)
                series.append(level)
            samples.append(df*payoff(series))
        return fsum(samples)/paths, stdev(samples)/sqrt(paths)

    ref, err = simulate(7703, 16384)
    if 'barrier_type' in q:
        # Independent normal increments at the exact discrete observation dates.
        value, se = simulate(4417, 32768)
        method, paths, seed = 'NORMAL_DISCRETE_MC', 32768, 4417
    else:
        # The arithmetic average of a Gaussian martingale is Gaussian.
        n = len(times)
        variance_time = fsum(dt*((n-i)/n)**2 for i,dt in enumerate(intervals))
        value = price_bachelier(f['forward'], q['strike_cny_per_tonne'], vol*sqrt(variance_time),
                                1., df, q['right'])
        method, paths, seed, se = 'NORMAL_AVERAGE_ANALYTIC', 0, None, 0.
    return _simulation_check(f, value, ref, se, err, method=method, reference_method='NORMAL_FULL_PATH_MC',
                             paths=paths, seed=seed, reference_seed=7703, reference_paths=16384)


def _path(q, f):
    a = path_option_mark(q, **f)
    b = path_option_mark(q, **f, reference=True)
    return _simulation_check(f, a.value, b.value, a.standard_error, b.standard_error,
                             method='CONDITIONAL_PATH_MONTE_CARLO', reference_method='FULL_PATH_MONTE_CARLO',
                             paths=a.paths, seed=a.seed, reference_paths=b.paths, reference_seed=b.seed)


def barrier_integral(q, f, normal_vol=None):
    """Independent discrete knock-in via vanilla minus surviving knock-out.

    Propagate the surviving density in Brownian coordinates. Simpson grids
    split at the barrier and final strike; no interpolation between observations.
    Only for the simulator's ATM, zero-rebate up-call/down-put contracts.
    """
    F, t = f['forward'], f['expiry_years']
    up = q['right'] == 'CALL'
    if (q['strike_cny_per_tonne'] != F or q['barrier_type'] != ('UP_IN' if up else 'DOWN_IN')
            or q['touch_rule'] != 'AT_OR_BEYOND' or q['observation_dates'][-1] != q['expiry']):
        raise ValueError('积分复核仅覆盖离散平值敲入结构')
    normal = normal_vol is not None
    vol = normal_vol if normal else f['volatility']
    if vol == 0:
        return dict(price=0., refinement=0., intervals=0)
    barrier = q['barrier_cny_per_tonne']
    drift = 0. if normal else -.5*vol
    h = (barrier-F)/vol if normal else log(barrier/F)/vol
    if (up and h < 0) or (not up and h > 0):
        raise ValueError('积分复核的障碍方向不符')
    df = exp(-f['annual_rate']*t)
    vanilla = (price_bachelier if normal else price_black76)(F,F,vol,t,df,q['right'])
    expiry = date.fromisoformat(q['expiry'])
    times = [t-(expiry-date.fromisoformat(day)).days/365 for day in q['observation_dates']]

    def integrate(n):
        nodes = [(0.,1.)]
        previous = 0.
        for time in times:
            dt = time-previous
            if dt <= 0:
                raise ValueError('观察间隔异常')
            previous = time
            bound = 10*sqrt(time)+abs(time*drift)
            low, high = ((0. if time==t else -bound, min(h,bound)) if up else
                         (max(h,-bound), 0. if time==t else bound))
            step = (high-low)/n
            factor = step/(3*sqrt(2*pi*dt))
            updated = []
            for i in range(n+1):
                y = low+i*step
                weight = 1 if i in (0,n) else 4 if i%2 else 2
                density = fsum(p*exp(-.5*(y-x-drift*dt)**2/dt) for x,p in nodes)
                updated.append((y,weight*factor*density))
            nodes = updated
        out = fsum(p*abs(vol*x if normal else F*(exp(vol*x)-1)) for x,p in nodes)
        return vanilla-df*out

    coarse, fine = integrate(128), integrate(256)
    error = abs(fine-coarse)
    if not isfinite(fine) or not isfinite(error) or error > .05 or not -.05 <= fine <= vanilla+.05:
        raise ValueError('障碍积分未收敛')
    return dict(price=max(0.,fine),refinement=error,intervals=256)


def _plain(f, right, strike, american, normal_vol=None):
    forward, t, rate = f['forward'], f['expiry_years'], f['annual_rate']
    df = exp(-rate*t)
    normal = normal_vol is not None
    vol = normal_vol if normal else f['volatility']
    if not american:
        price, integrate = ((price_bachelier, price_normal_quadrature) if normal
                            else (price_black76, price_lognormal_quadrature))
        value = price(forward, strike, vol, t, df, right)
        def integral(n):
            sign = 1 if right == 'CALL' else -1
            return integrate(forward, vol, t, df, lambda x: max(0., sign*(x-strike)),
                             grid_intervals=n, z_limit=9)
        return _check(value, integral(8192), QUADRATURE_LIMIT, coarse=integral(4096),
                      method='BACHELIER_ANALYTIC' if normal else 'BLACK76',
                      reference_method='NORMAL_QUADRATURE' if normal else 'LOGNORMAL_QUADRATURE')
    if normal:
        value = _normal_american(f, vol, strike, right, 600)
        fine = _normal_american(f, vol, strike, right, 400, True)
        coarse = _normal_american(f, vol, strike, right, 200, True)
        method, ref = 'NORMAL_BINOMIAL_600', 'NORMAL_TRINOMIAL_400'
    else:
        value = vanilla_mark(f, right, strike, True)
        def fd(n, steps):
            return price_spot_fd(forward, strike, rate, rate, vol, t, right, 'AMERICAN',
                                 price_steps=n, time_steps=steps, log_width=1)
        coarse, fine = fd(200, 1200), fd(300, 2400)
        method, ref = 'AMERICAN_FUTURES_TREE_300_STEPS', 'FUTURES_FINITE_DIFFERENCE'
    european = (price_bachelier if normal else price_black76)(forward, strike, vol, t, df, right)
    intrinsic = max(0., (forward-strike)*(1 if right == 'CALL' else -1))
    if value+1e-7 < intrinsic or value+GRID_LIMIT < european:
        raise ValueError('美式期权价值低于行权或欧式下界')
    return _check(value, fine, GRID_LIMIT, coarse=coarse, method=method, reference_method=ref)


def legs(q):
    yield q['right'], q['strike_cny_per_tonne'], 1
    if 'sold_right' in q:
        yield q['sold_right'], q['sold_strike'], -1


def priced_offer(q, prices, spread):
    if len(prices) == 1:
        return {**q, 'theoretical': prices[0], 'premium': prices[0]+spread}
    ask, bid = prices[0]+spread, max(0., prices[1]-spread)
    return {**q, 'bought_ask': ask, 'sold_bid': bid, 'premium': ask-bid}


def _mark(q, f, spread, cached, vol=None):
    checks = []
    for right, strike, sign in legs(q):
        if 'observation_dates' in q:
            item = _path(q, f) if vol is None else _normal_path(q, f, vol)
        else:
            item = cached(tuple(sorted(f.items())), right, strike, q['exercise_style']=='AMERICAN', vol)
        checks.append(dict(item, right=right, strike=strike, sign=sign))
    offer = priced_offer(q, [x['price'] for x in checks], spread)
    return offer, dict(legs=checks, net=fsum(x['sign']*x['price'] for x in checks),
                       premium=offer['premium'], standard_error=hypot(*(x['standard_error'] for x in checks)))


def dispersion(values):
    if len(values) < 2:
        return None
    low, high = min(values), max(values)
    centre = abs(median(values))
    return dict(min=low, max=high, spread=high-low, std=pstdev(values), median=median(values),
                relative=(high-low)/centre if low*high > 0 and centre >= .01 else None)


def _parameter_checks(q, f, net):
    """Local research shocks only. Same MC streams for each repricing."""
    changes = {}
    for key, delta in (('volatility', .01), ('annual_rate', .001)):
        for direction in (-1,1):
            adjusted = {**f, key: f[key]+direction*delta}
            name = key + ('_up' if direction==1 else '_down')
            if adjusted[key] < 0:
                changes[name] = None
                continue
            if 'observation_dates' in q:
                value = path_option_mark(q, **adjusted).value
            else:
                value = fsum(sign*vanilla_mark(adjusted, right, strike, q['exercise_style']=='AMERICAN')
                             for right,strike,sign in legs(q))
            changes[name] = value-net
    return changes


def evaluate_book(case, series, terms, registry):
    """Price each offer before ranking. Keep failures visible, never invent a fallback price."""
    @lru_cache(maxsize=None)
    def cached(factors, *args):
        return _plain(dict(factors), *args)
    quotes, alternate, records = {}, {}, {}
    params = case['quotes']
    spread = params['option_half_spread_cny_per_tonne']
    for key, q in terms.items():
        route = registry['by_quote'][key]
        rec = records[key] = dict(product=q['product'], month=q['contract_month'], direction=q['direction'], terms=q,
                                  selected=None, models={}, excluded=dict(route['excluded_models']))
        if q['product']=='FUTURE':
            quotes[key] = q
            rec.update(selected='LINEAR_FUTURE', status='NOT_APPLICABLE', reason='按建仓价与逐日盯市现金流核对')
            continue
        f = pricing_inputs(params, series[q['series']]['forward'], case['as_of'], q['expiry'])
        rec.update(inputs=f, half_spread=spread, dispersion=None)
        try:
            quotes[key], rec['models'][BASE] = _mark(q, f, spread, cached)
        except (ValueError, ArithmeticError) as exc:
            rec.update(status='VALUATION_SUSPENDED', reason=str(exc))
            rec['excluded'][NORMAL] = '主模型复核失败，未执行替代定价'
            continue
        rec.update(selected=BASE, status='SINGLE_MODEL_ONLY', reason='沿用仿真对数正态隐波口径，主估值已通过数值复核')
        try:
            rec['parameter_changes'] = _parameter_checks(q, f, rec['models'][BASE]['net'])
        except (ValueError, ArithmeticError) as exc:
            rec['parameter_issue'] = str(exc)
        try:
            vol, atm = normal_scale(f)
            rec['calibration'] = dict(normal_volatility=vol, atm_price=atm, source='SYNTHETIC_ATM_MATCH')
            alternate[key], rec['models'][NORMAL] = _mark(q, f, spread, cached, vol)
        except (ValueError, ArithmeticError) as exc:
            rec['excluded'][NORMAL] = str(exc)
            continue
        rec['excluded'].pop(NORMAL, None)
        stats = dispersion([m['net'] for m in rec['models'].values()])
        noise = hypot(*(m['standard_error'] for m in rec['models'].values()))
        rec.update(dispersion=stats, status='COMPARED', combined_standard_error=noise,
                   within_sampling_noise=bool(noise and stats['spread'] <= 2*noise))
        if 'barrier_type' in q:
            try:
                rec['barrier_check'] = {BASE:barrier_integral(q,f), NORMAL:barrier_integral(q,f,vol)}
            except (ValueError, ArithmeticError) as exc:
                rec['barrier_issue'] = str(exc)
    return quotes, alternate, records
