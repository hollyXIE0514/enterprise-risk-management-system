"""Read-only projections. No new advice, designations or changes to saved results."""
from collections import Counter
from math import fsum, isclose

from .exposure_windows import allocations
from .stress_comparison import VERSION, compare, constraint_issues


def positions(row):
    return [{key: leg[key] for key in ("contract_month", "product", "direction", "quantity_tonnes")}
            for leg in row["legs"]]


def _previews(profile, rules):
    # These presets can only tighten an existing rule. Do not reinstate excluded rows.
    limits = (("short_options", "allow_short_options", False),
              ("liquidity", "incremental_liquidity_budget_cny", 600000),
              ("premium", "premium_budget_cny", 200000))
    candidates = profile["candidates"]
    original = profile["reference_id"]
    for key, field, value in limits:
        if rules[field] <= value:
            continue
        trial = dict(rules, **{field: value})
        eligible = {}
        removed = []
        for cid in profile["ranking"]:
            row = candidates[cid]
            if row["issues"]:
                raise ValueError("原可行集合包含已剔除方案")
            issues = constraint_issues(row["net_paid_premium_budget_cny"], row["peak_cny"],
                                       any("sold_right" in leg for leg in row["legs"]),
                                       any("observation_dates" in leg for leg in row["legs"]), trial)
            if cid == original:
                removed = issues
            if not issues:
                eligible[cid] = row
        choice = compare(eligible, trial)["reference_id"]
        row = eligible[choice]
        yield dict(key=key, value=value, eligible=len(eligible), reasons=removed,
                   same=original == choice, positions=positions(row),
                   worst=row["worst_contribution_cny"], peak=row["peak_cny"],
                   premium=row["net_paid_premium_budget_cny"])


def decision_view(profile, rules):
    if rules.get("version") != VERSION or "business_legs" not in profile:
        return None
    ends = sorted(profile["residual_tonnes"])
    entries = {end: [] for end in ends}
    for end, leg, amount in allocations(profile["business_legs"], ends):
        entries[end].append(dict(kind=leg["kind"], batch=leg.get("batch"), tonnes=amount))
    for end, rows in entries.items():
        if not isclose(fsum(x["tonnes"] for x in rows), profile["residual_tonnes"][end], abs_tol=1e-7):
            raise ValueError("分期业务构成与净敞口不符")
    failures = Counter(reason for row in profile["candidates"].values() for reason in row["issues"])
    return dict(windows=entries, failures=dict(failures), previews=list(_previews(profile, rules)))
