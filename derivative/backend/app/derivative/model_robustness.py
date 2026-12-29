"""Diagnostics on fixed stresses, separate from the primary decision and ledger."""
from math import fsum
from .pricing_ensemble import BASE, NORMAL, priced_offer
from .pricing_scenarios import MODELS


def compare_rankings(primary, alternative):
    a, b = primary['ranking'], alternative['ranking']
    left, right = set(a), set(b)
    common = left & right
    if set(primary['candidates']) != set(alternative['candidates']):
        raise ValueError('对照组必须复用候选全集')
    def ranks(order):
        return {k: i for i, k in enumerate(order, 1)}
    ar, br = ranks(a), ranks(b)
    ax = ranks(k for k in a if k in common)
    bx = ranks(k for k in b if k in common)
    n = len(common)
    rho = 1 - 6*sum((ax[k]-bx[k])**2 for k in common)/(n*(n*n-1)) if n>1 else None
    k = min(3,len(a),len(b))
    changes = {key: [ar[key],br[key]] for key in sorted(common) if ar[key] != br[key]}
    switched = [v for v, key in primary['perspectives'].items() if alternative['perspectives'][v] != key]
    return dict(eligible=len(b), common=n, relative_changed=sum(ax[key]!=bx[key] for key in common),
                added=sorted(right-left), removed=sorted(left-right),
                changed=len(changes), rank_changes=changes, spearman=rho,
                top_overlap=len(set(a[:k]) & set(b[:k]))/k if k else None, top_k=k,
                switched=switched, perspectives=alternative['perspectives'])


def _trial(offers, primary, simulate, records, model=NORMAL):
    new = simulate(offers)
    summary = compare_rankings(primary, new)
    def budget_info(row, changed):
        # MC streams can be shared across expiries. Sum standard errors as a
        # conservative bound rather than assuming independent sampling by leg.
        noise = fsum(leg['quantity_tonnes'] * records[leg['quote_id']]['models'][
            model if changed and leg['quote_id'] in offers else BASE]['standard_error']
            for leg in row['legs'] if leg['product'] != 'FUTURE')
        return dict(issues=row['issues'], peak_cny=row['peak_cny'], premium_se_bound_cny=noise,
                    net_paid_premium_budget_cny=row['net_paid_premium_budget_cny'])
    summary['eligibility_changes'] = {key: dict(primary=budget_info(primary['candidates'][key], False),
        alternative=budget_info(new['candidates'][key], True)) for key in summary['removed'] + summary['added']}
    summary['replaced'] = sorted(offers)
    summary['options'] = {}
    ranks = {key:i for i,key in enumerate(new['ranking'],1)}
    original = {key:i for i,key in enumerate(primary['ranking'],1)}
    for key in primary['comparison_ids']:
        row = new['candidates'][key]
        impact = []
        for leg in row['legs']:
            qid = leg['quote_id']
            if qid in offers:
                models = records[qid]['models']
                impact.append(leg['quantity_tonnes']*(models[model]['net']-models[BASE]['net']))
        summary['options'][key] = dict(original_rank=original[key], rank=ranks.get(key),
            issues=row['issues'], premium=row['net_paid_premium_budget_cny'], peak=row['peak_cny'],
            worst=row['worst_contribution_cny'], replaced_positions=len(impact),
            theory_change=fsum(impact))
    # Max regret is evaluated only where the same position is feasible in both runs.
    minima = [p['candidates'][p['ranking'][0]]['max_loss_cny'] for p in (primary,new)]
    def regret(key):
        return max(p['candidates'][key]['max_loss_cny']-minimum for p,minimum in zip((primary,new), minima))
    shared = [key for key in primary['ranking'] if key in ranks]
    if shared:
        winner = min(shared, key=lambda key: round(regret(key),2))
        summary['minimax'] = dict(id=winner, max_regret_cny=max(0.,regret(winner)))
    return summary


def assess(primary, alternatives, records, simulate):
    """A partial replacement is labelled explicitly. Never change original eligibility."""
    applicable = {q['quote_id'] for row in primary['candidates'].values() for q in row['legs']
                  if q['product'] != 'FUTURE'}
    result = {}
    for name in ('OTC_COLLAR', 'ALL_OPTIONS'):
        requested = {key for key in applicable if name=='ALL_OPTIONS' or records[key]['product']==name}
        offers = {key:v for key,v in alternatives.items() if key in requested}
        if not offers:
            continue
        trial = _trial(offers,primary,simulate,records)
        if name == 'ALL_OPTIONS':
            barriers = {key:records[key] for key in requested if 'barrier_type' in records[key]['terms']}
            if barriers and all('barrier_check' in r for r in barriers.values()):
                # Keep the main book intact. Reassess both sides of the budget
                # boundary on identical fixing grids without barrier MC noise.
                def refined(model):
                    replacements = dict(offers) if model == NORMAL else {}
                    for key, r in barriers.items():
                        replacements[key] = priced_offer(r['terms'], [r['barrier_check'][model]['price']],
                                                         r['half_spread'])
                    return simulate(replacements)
                first, second = refined(BASE), refined(NORMAL)
                audit = compare_rankings(first,second)
                audit['primary_eligible'] = len(first['ranking'])
                trial['barrier_check'] = audit
                for key, info in trial['eligibility_changes'].items():
                    for label, book in (('primary',first),('alternative',second)):
                        row = book['candidates'][key]
                        info[label]['integral_premium_cny'] = row['net_paid_premium_budget_cny']
                        info[label]['integral_issues'] = row['issues']
            elif barriers:
                trial['barrier_issue'] = '部分障碍积分复核不可用'
        trial['unavailable'] = sorted(requested-set(offers))
        trial['status'] = ('REVIEW_REQUIRED' if trial['unavailable'] or trial['switched'] or trial.get('barrier_issue')
                           or any(trial.get('barrier_check',{}).get(x) for x in ('added','removed','switched'))
                           or trial['removed'] or trial['added'] else 'UNCHANGED_SELECTION')
        result[name] = trial
    for model in MODELS:
        requested = {k for k in applicable if model in records[k]['models'] or model in records[k]['excluded']}
        offers = {}
        for key in sorted(requested):
            r = records[key]
            if model in r['models']:
                offers[key] = priced_offer(r['terms'],[x['price'] for x in r['models'][model]['legs']],r['half_spread'])
        if not offers:
            continue
        trial = _trial(offers,primary,simulate,records,model)
        trial['unavailable'] = sorted(requested-set(offers))
        trial['out_of_scope'] = sorted(applicable-requested)
        trial['status'] = ('REVIEW_REQUIRED' if any(trial[k] for k in ('unavailable','switched','removed','added'))
                           else 'UNCHANGED_SELECTION')
        result[model] = trial
    return result
