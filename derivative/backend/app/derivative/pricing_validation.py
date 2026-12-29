"""Paired out-of-sample errors for independently verified, matched option marks.

Callers must already have resolved contract identity, quote rights and market
timestamps upstream. Never treat model-derived premiums as observed quotes.
"""
from math import fsum, isfinite, sqrt


def market_errors(samples, model_ids, *, calibration_ids, minimum_count):
    """Evaluate a common CNY/t holdout with no per-model deletion of hard cases."""
    names = tuple(model_ids)
    if (not names or len(set(names)) != len(names) or type(minimum_count) is not int
            or minimum_count < 1):
        raise ValueError('模型名单或最小样本量无效')
    seen = set(calibration_ids)
    totals = {name: [] for name in names}
    hits = dict.fromkeys(names, 0)
    count = 0
    for row in samples:
        uid = row['quote_id']
        if (not uid or uid in seen or row.get('source_type') != 'INDEPENDENT_MARKET'
                or row.get('verified_match') is not True or row.get('allowed_for_validation') is not True
                or row.get('unit') != 'CNY/tonne' or row.get('split') != 'HOLDOUT'):
            raise ValueError('样本重复、与校准集重叠或未通过独立报价核验')
        seen.add(uid)
        bid, ask, estimates = row['bid'], row['ask'], row['estimates']
        if (set(estimates) != set(names) or not all(type(x) in (int,float) and isfinite(x) and x >= 0
                for x in (bid,ask,*estimates.values())) or ask < bid or ask == 0):
            raise ValueError('报价无效或模型样本不一致')
        mid = (ask+bid)/2
        count += 1
        for name in names:
            totals[name].append(estimates[name]-mid)
            hits[name] += int(bid <= estimates[name] <= ask)
    if count < minimum_count:
        return dict(status='INSUFFICIENT_SAMPLE' if count else 'NO_INDEPENDENT_QUOTES',
                    sample_count=count, metrics=None)
    return dict(status='EVALUATED', sample_count=count, metrics={
        name: dict(rmse=sqrt(fsum(x*x for x in values)/count),
                   mae=fsum(map(abs, values))/count, bias=fsum(values)/count,
                   coverage=hits[name]/count)
        for name, values in totals.items()})
