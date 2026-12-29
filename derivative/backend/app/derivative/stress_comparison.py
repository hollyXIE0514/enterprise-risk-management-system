"""Versioned comparison for synthetic multi-batch examples. No path-model inputs."""
from decimal import Decimal
from statistics import fmean

VERSION = 'STRESS_COMPARISON_V1'
BASELINE = 'BASELINE'
OBJECTIVES = {'compare': '并列比较', 'protection': '控制极端亏损',
              'liquidity': '降低资金峰值', 'premium': '降低权利金'}
EXTREME = ('UP', 'DOWN', 'UP_THEN_DOWN', 'DOWN_THEN_UP', 'SPOT_BASIS_UP', 'SPOT_BASIS_DOWN')


def protocol(policy, scenarios):
    objective = policy.get('objective', 'compare')
    if objective not in OBJECTIVES:
        raise ValueError('未知的仿真目标')
    settings = dict(version=VERSION, objective=objective, objective_label=OBJECTIVES[objective],
                    scenarios=sorted(scenarios), extreme_group=[s for s in EXTREME if s in scenarios],
                    premium_budget_cny=policy['premium_budget_cny'],
                    incremental_liquidity_budget_cny=policy['incremental_liquidity_budget_cny'],
                    minimum_contribution_cny=policy['minimum_contribution_cny'],
                    quantity_fractions=sorted(set(policy['quantity_fractions'])))
    if 'FLAT' not in scenarios or not settings['extreme_group']:
        raise ValueError('缺少平价或极端压力情景')
    for key in ('allow_short_options', 'allow_path_options'):
        settings[key] = policy.get(key, True)
        if type(settings[key]) is not bool:
            raise ValueError('产品权限须为布尔值')
    limit = policy.get('max_coverage', 1)
    if type(limit) not in (float, int) or not 0 <= limit <= 1:
        raise ValueError('分期套保比例上限无效')
    settings['max_coverage'] = limit
    return settings


def quantity_limit(net, capacity, ratio):
    # Decimal conversion prevents 50 * 0.58 becoming 28.999... before flooring.
    return min(int(Decimal(str(abs(net))) * Decimal(str(ratio))), capacity)


def quantities(net, capacity, rules):
    # Ratios are fractions of net tonnage, never fractions of quote capacity.
    cap = quantity_limit(net, capacity, rules['max_coverage'])
    return sorted({quantity_limit(net, cap, x) for x in rules['quantity_fractions']} - {0})


def loss_metrics(contributions, group, omitted=None):
    remaining = [v for k, v in contributions.items() if k != omitted]
    losses = [max(0, -contributions[s]) for s in group if s != omitted]
    return min(remaining), fmean(losses) if losses else 0


def constraint_issues(premium, peak, shorts, path_legs, rules):
    """Same fixed-stress checks for pricing runs and tighter-policy previews."""
    issues = []
    if premium > rules['premium_budget_cny']:
        issues.append('premium_budget_exceeded')
    if peak > rules['incremental_liquidity_budget_cny']:
        issues.append('stress_liquidity_budget_exceeded')
    if shorts and not rules['allow_short_options']:
        issues.append('short_options_not_permitted')
    if path_legs and not rules['allow_path_options']:
        issues.append('path_options_not_permitted')
    return issues


def assess(terms, metrics, baseline, rules):
    contributions = {s: baseline[s] + values[0] for s, values in metrics.items()}
    peaks = {s: values[2] for s, values in metrics.items()}
    premium = sum(max(0, leg['premium']) * leg['quantity_tonnes'] for leg in terms)
    shorts = sum('sold_right' in leg for leg in terms)
    path_legs = sum('observation_dates' in leg for leg in terms)
    issues = constraint_issues(premium, max(peaks.values()), shorts, path_legs, rules)
    worst, average = loss_metrics(contributions, rules['extreme_group'])
    return dict(legs=terms, issues=issues, net_paid_premium_budget_cny=premium,
                stress_contributions_cny=contributions, stress_peak_liquidity_cny=peaks,
                peak_cny=max(peaks.values()), worst_contribution_cny=worst,
                worst_scenario=min(sorted(contributions), key=contributions.get),
                max_loss_cny=max(0, -worst), extreme_mean_loss_cny=average,
                worst_target_gap_cny=max(0, rules['minimum_contribution_cny'] - worst),
                flat_cost_cny=metrics['FLAT'][1], complexity=[len(terms) + shorts, path_legs, shorts])


def compare(candidates, rules):
    eligible = [k for k, v in candidates.items() if not v['issues']]

    def perspectives(omitted=None):
        values = {k: loss_metrics(candidates[k]['stress_contributions_cny'], rules['extreme_group'], omitted)
                  for k in eligible}
        def order(key):
            row = candidates[key]
            worst, group_mean = values[key]
            return (round(max(0, -worst), 2), round(group_mean, 2), row['complexity'],
                    round(row['flat_cost_cny'], 2), round(row['peak_cny'], 2), key)

        ranked = sorted(eligible, key=order)
        improving = [k for k in ranked if round(values[k][0] - values[BASELINE][0], 2) > 0]
        def low(field):
            return min(improving, key=lambda k: round(candidates[k][field], 2), default=BASELINE)
        views = {'protection': ranked[0], 'liquidity': low('peak_cny'), 'premium': low('net_paid_premium_budget_cny')}
        reference = views.get(rules['objective'], ranked[0])
        return views, reference, ranked

    views, reference, ranking = perspectives()
    sensitivity = {s: perspectives(s)[1] for s in rules['scenarios']}
    ids = list(dict.fromkeys([reference, *views.values(), *sensitivity.values(), BASELINE]))
    return dict(ranking=ranking, perspectives=views, comparison_ids=ids, reference_id=reference,
                conditional_id=reference if rules['objective'] != 'compare' else None,
                adopted_id=None, leave_one_out=sensitivity,
                sensitive_scenarios=[k for k, v in sensitivity.items() if v != reference])
