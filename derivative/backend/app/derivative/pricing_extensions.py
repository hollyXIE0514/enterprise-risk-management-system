"""Attach stress marks to validated synthetic terms without altering primary offers."""
from datetime import date
from functools import lru_cache
from math import fsum, sqrt
import numpy as np

from .pricing_ensemble import BASE, dispersion, legs, priced_offer
from .pricing_scenarios import MODELS, exclusion, fit, paths, vanilla, path_check


@lru_cache(maxsize=24)
def _samples(model, params, t, times):
    if not times or min(b-a for a,b in zip((0.,)+times,times)) <= 0 or times[-1] != t:
        raise ValueError('离散观察时间不匹配')
    streams = []
    for n, steps, seed in ((24576,48,7919), (12288,24,104729)):
        levels = paths(model,dict(params),t,times,n,steps,seed)
        final = levels[-1]
        if not np.isfinite(levels).all() or abs(final.mean()-1) > 5*final.std()/sqrt(n):
            raise ValueError('路径均值偏离期货初始价格')
        levels.setflags(write=False)
        streams.append(levels)
    return streams


def _mark(model, r, as_of):
    f, q = r['inputs'], r['terms']
    factors = tuple(sorted(dict(f, as_of=as_of).items()))
    p, target = fit(model, factors, r['month'])
    params = tuple(sorted(p.items()))
    checks = []
    for right, strike, sign in legs(q):
        if 'observation_dates' in q:
            times = tuple((date.fromisoformat(d)-date.fromisoformat(as_of)).days/365
                          for d in q['observation_dates'])
            data = _samples(model,params,f['expiry_years'],times)
            check = path_check(q,f,data,target)
        else:
            check = vanilla(model,factors,params,right,strike,q['exercise_style']=='AMERICAN')
        checks.append({**{k:round(v,8) if type(v) is float else v for k,v in check.items()},
                       'right':right, 'strike':strike, 'sign':sign})
    offer = priced_offer(q,[c['price'] for c in checks],r['half_spread'])
    return dict(legs=checks, net=fsum(c['price']*c['sign'] for c in checks), premium=offer['premium'],
                standard_error=fsum(c['standard_error'] for c in checks), parameters=dict(p),
                atm_target=target, source='SYNTHETIC_SHAPE_ATM_V1')


def extend(case, records):
    if case.get('classification')!='SYNTHETIC_TEST_ONLY' or case.get('currency')!='CNY':
        raise ValueError('仅限人民币合成仿真')
    for r in records.values():
        if r['selected'] != BASE:
            continue
        models = r['models']
        r['out_of_scope'] = {}
        for model in MODELS:
            reason = exclusion(r['terms'], model)
            if reason:
                r['out_of_scope'][model] = reason
                continue
            try:
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    models[model] = _mark(model,r,case['as_of'])
            except (ValueError, ArithmeticError) as e:
                r['excluded'][model] = str(e)
        if len(models) < 2:
            continue
        ordered = sorted(models,key=lambda k:models[k]['net'])
        lo, hi = ordered[0], ordered[-1]
        stats = dispersion([m['net'] for m in models.values()])
        stats.update(min_model=lo,max_model=hi)
        bound = models[lo]['standard_error'] + models[hi]['standard_error']
        r.update(status='COMPARED', dispersion=stats, combined_standard_error=bound,
                 within_sampling_noise=bool(bound and stats['spread']<=2*bound))
