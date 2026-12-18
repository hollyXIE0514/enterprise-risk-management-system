"""Check LLM economic terms against frozen synthetic quote IDs and limits."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .simulation_assumptions import FrozenSimulationInput, assess_simulation_exposure, synthetic_future_quote_fields, _digest
from .simulation_path_options import PATH_OPTION_PRODUCTS, path_quote_issue, path_quote_terms


@dataclass(frozen=True)
class CandidateDecision:
    accepted: bool
    candidate_id: str
    product: str | None
    terms: Mapping
    issues: tuple[str, ...]
    input_hash: str
    generation_id: str
    market_hash: str


def _value(quotes: Mapping, quote_id: str, month: str, unit: str) -> float:
    q = quotes.get(quote_id)
    if q is None or q['fields']['delivery_period']['value'] != month or q['fields']['quote_unit']['value'] != unit:
        raise ValueError(f'quote unavailable or mismatched: {quote_id}')
    value = q['fields']['price_or_volatility']['value']
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'nonfinite quote: {quote_id}')
    return float(value)


def collar_addendum_issue(market: Mapping) -> str | None:
    """Gate synthetic collar provenance before any quote enters an LLM payload."""
    addendum = market.get('simulation_collar_quotes')
    if not isinstance(addendum, Mapping):
        return 'collar_quote_source_or_permission_invalid'
    permission = addendum.get('source_and_permission')
    future = synthetic_future_quote_fields(market)
    convention = future.get('quote_convention', {}).get('value') or {}
    expiry = market.get('batch_example', {}).get('batch', {}).get('pricing_date', convention.get('tenor_or_expiry'))
    if (not expiry or not future or not isinstance(permission, Mapping) or
            permission.get('source_class') != 'SELF_GENERATED_TEST' or
            not isinstance(permission.get('source_id'), str) or not permission['source_id'] or
            any(permission.get(use) is not True for use in
                ('internal_calculation', 'external_model_transfer', 'display')) or
            addendum.get('classification') != 'SYNTHETIC_TEST_ONLY' or
            addendum.get('source_status') != 'SYNTHETIC_TEST_ONLY' or
            addendum.get('version') != '1' or
            addendum.get('as_of') != market.get('manifest', {}).get('as_of') or
            addendum.get('venue_type') != 'OTC' or
            addendum.get('currency') != 'CNY' or
            addendum.get('price_unit') != 'CNY/tonne' or
            addendum.get('contract_month') != future.get('delivery_period', {}).get('value') or
            addendum.get('expiry') != expiry or
            addendum.get('exercise_style') != 'EUROPEAN' or
            addendum.get('underlying_quote_id') != 'SYN_FUTURE_PRICE' or
            addendum.get('settlement_rule') != 'CASH_AT_EXPIRY_ON_SYN_FUTURE_PRICE' or
            not isinstance(addendum.get('quote_pair_id'), str) or
            not addendum['quote_pair_id']):
        return 'collar_quote_source_or_permission_invalid'
    return None


def collar_max_quantity(frozen: FrozenSimulationInput, market: Mapping) -> int:
    """Code-owned conservative quantity cap for the fixed synthetic quote pair."""
    addendum = market.get('simulation_collar_quotes')
    if not addendum:
        return 0
    quotes = addendum['quotes']
    call = next(q for q in quotes if q['right'] == 'CALL' and q['side'] == 'ASK')
    put = next(q for q in quotes if q['right'] == 'PUT' and q['side'] == 'BID')
    premium = call['premium_cny_per_tonne'] - put['premium_cny_per_tonne']
    fee = call['fee_cny_per_tonne'] + put['fee_cny_per_tonne']
    initial = addendum['collateral_rule']['initial_cny_per_tonne']
    market_quotes = {q['quote_id']: q['fields']['price_or_volatility']['value']
                     for snapshot in market['input_bundle']['market_snapshots'] for q in snapshot['quotes']}
    funding_rate = -math.log(market_quotes['SYN_DISCOUNT_FACTOR'])
    paths = [s['future_path_cny_per_tonne'] for s in market['scenario_set']['scenarios']]
    worst = min(min(path) for path in paths)
    collateral = max(initial, max(put['strike_cny_per_tonne'] - worst, 0))
    per_tonne_peak = premium + fee + (premium + initial) * funding_rate + collateral
    cap = min(assess_simulation_exposure(frozen)['residual_tonnes'],
              call['quoted_quantity_tonnes'], put['quoted_quantity_tonnes'])
    if premium > 0:
        cap = min(cap, frozen.assumptions['premium_budget_cny'] / premium)
    if per_tonne_peak > 0:
        cap = min(cap, frozen.assumptions['liquidity_budget_cny'] / per_tonne_peak)
    return max(0, math.floor(cap))


def check_candidate_terms(raw: Mapping, frozen: FrozenSimulationInput, market: Mapping) -> CandidateDecision:
    cid = raw.get('candidate_id', '') if isinstance(raw, Mapping) else ''
    errors = []
    product = raw.get('product') if isinstance(raw, Mapping) else None
    allowed = {'candidate_id', 'product', 'contract_month', 'direction', 'quantity_tonnes',
               'quote_id', 'premium_quote_id', 'strike_cny_per_tonne', 'exercise_style',
               'call_quote_id', 'put_quote_id', 'call_strike_cny_per_tonne',
               'put_strike_cny_per_tonne'}
    if isinstance(product, str) and product in PATH_OPTION_PRODUCTS:
        allowed |= {'right', 'expiry', 'observation_dates', 'average_type',
                    'barrier_type', 'barrier_cny_per_tonne', 'touch_rule'}
    if not isinstance(raw, Mapping) or not isinstance(cid, str) or not cid:
        errors.append('candidate_id')
    if isinstance(raw, Mapping) and set(raw) - allowed:
        errors.append('unexpected_or_computed_field')
    if product == 'FUTURE' and isinstance(raw, Mapping) and set(raw) & {
            'premium_quote_id', 'strike_cny_per_tonne', 'exercise_style'}:
        errors.append('option_terms_on_future')
    if not isinstance(product, str) or product not in PATH_OPTION_PRODUCTS | {'FUTURE', 'AMERICAN_CALL', 'OTC_COLLAR'}:
        errors.append('unsupported_structure')
    collar_fields = {'call_quote_id', 'put_quote_id', 'call_strike_cny_per_tonne',
                     'put_strike_cny_per_tonne'}
    if product != 'OTC_COLLAR' and isinstance(raw, Mapping) and set(raw) & collar_fields:
        errors.append('collar_terms_on_other_product')
    if isinstance(raw, Mapping) and raw.get('direction') != 'LONG':
        errors.append('unsupported_direction')
    qty = raw.get('quantity_tonnes') if isinstance(raw, Mapping) else None
    residual = assess_simulation_exposure(frozen)['residual_tonnes']
    if type(qty) not in (int, float) or not math.isfinite(qty) or qty <= 0 or qty > residual or qty != int(qty):
        errors.append('quantity_exceeds_exposure_or_invalid')
    month = raw.get('contract_month') if isinstance(raw, Mapping) else None
    listed_month = synthetic_future_quote_fields(market).get('delivery_period', {}).get('value')
    if not listed_month or month != listed_month:
        errors.append('unsupported_month')
    if market.get('manifest', {}).get('classification') != 'SYNTHETIC_TEST_ONLY' or _digest(market) != frozen.market_hash:
        errors.append('market_generation_mismatch')
    quotes = {q['quote_id']: q for s in market['input_bundle']['market_snapshots'] for q in s['quotes']}
    try:
        forward = _value(quotes, raw.get('quote_id'), month, 'CNY/tonne')
        if raw.get('quote_id') != 'SYN_FUTURE_PRICE':
            errors.append('wrong_underlying_quote')
    except (ValueError, KeyError, TypeError) as error:
        errors.append(str(error))
        forward = None
    if isinstance(product, str) and product in PATH_OPTION_PRODUCTS:
        path_quotes = market.get('simulation_path_option_quotes', {}).get('quotes', [])
        matched = [q for q in path_quotes if isinstance(q, Mapping) and q.get('quote_id') == raw.get('premium_quote_id')]
        if len(matched) != 1 or matched[0].get('product') != product:
            errors.append('场外报价编号或结构不匹配')
        else:
            quote = matched[0]
            issue = path_quote_issue(market, quote)
            if issue:
                errors.append(issue)
            elif {k: v for k, v in raw.items() if k not in ('quantity_tonnes', 'candidate_id', 'product')} != path_quote_terms(quote):
                errors.append('场外合约条款与报价不匹配')
            elif type(qty) in (int, float) and (qty > quote['quoted_quantity_tonnes']
                    or qty * quote['premium_cny_per_tonne'] > frozen.assumptions['premium_budget_cny']):
                errors.append('场外报价数量或权利金预算超限')
    elif product == 'AMERICAN_CALL':
        if raw.get('exercise_style') != 'AMERICAN':
            errors.append('exchange_style_mismatch')
        strike = raw.get('strike_cny_per_tonne')
        if type(strike) not in (int, float) or not math.isfinite(strike) or strike <= 0:
            errors.append('invalid_strike_unit_or_value')
        addendum = market.get('simulation_option_quotes', {})
        option_quotes = {q['quote_id']: q for q in addendum.get('quotes', [])}
        oq = option_quotes.get(raw.get('premium_quote_id'))
        if (addendum.get('classification') != 'SYNTHETIC_TEST_ONLY' or
                addendum.get('as_of') != market['manifest']['as_of'] or oq is None or
                oq.get('product') != 'AMERICAN_CALL' or oq.get('exercise_style') != 'AMERICAN' or
                oq.get('contract_month') != month or oq.get('strike_cny_per_tonne') != strike or
                oq.get('underlying_quote_id') != raw.get('quote_id') or oq.get('side') != 'ASK' or
                oq.get('source_status') != 'SYNTHETIC_TEST_ONLY'):
            errors.append('option_quote_terms_mismatch')
        else:
            ask = oq.get('premium_cny_per_tonne')
            option_fee = oq.get('option_fee_cny_per_lot')
            if (type(ask) not in (int, float) or not math.isfinite(ask) or ask < 0 or
                    type(option_fee) not in (int, float) or not math.isfinite(option_fee) or option_fee < 0 or
                    type(qty) in (int, float) and qty > oq.get('quoted_quantity_tonnes', 0)):
                errors.append('invalid_or_insufficient_option_quote')
            elif type(qty) in (int, float) and ask * qty > frozen.assumptions['premium_budget_cny']:
                errors.append('premium_budget_exceeded')
    elif product == 'OTC_COLLAR':
        if (set(raw) != {'candidate_id', 'product', 'contract_month', 'direction',
                         'quantity_tonnes', 'quote_id', 'exercise_style'} | collar_fields or
                raw.get('exercise_style') != 'EUROPEAN'):
            errors.append('collar_terms_incomplete_or_wrong_style')
        addendum = market.get('simulation_collar_quotes', {})
        if (collar_addendum_issue(market) or
                addendum.get('underlying_quote_id') != raw.get('quote_id') or
                addendum.get('contract_month') != month or
                addendum.get('exercise_style') != raw.get('exercise_style')):
            errors.append('collar_quote_context_mismatch')
        else:
            listed = addendum.get('quotes', [])
            by_id = {q.get('quote_id'): q for q in listed if isinstance(q, Mapping)}
            call = by_id.get(raw.get('call_quote_id'))
            put = by_id.get(raw.get('put_quote_id'))
            call_strike = raw.get('call_strike_cny_per_tonne')
            put_strike = raw.get('put_strike_cny_per_tonne')
            if (len(by_id) != 2 or call is None or put is None or
                    call.get('right') != 'CALL' or call.get('side') != 'ASK' or
                    put.get('right') != 'PUT' or put.get('side') != 'BID' or
                    type(call_strike) not in (int, float) or
                    type(put_strike) not in (int, float) or
                    not all(math.isfinite(x) for x in (call_strike, put_strike)) or
                    not 0 < put_strike < call_strike or
                    call.get('strike_cny_per_tonne') != call_strike or
                    put.get('strike_cny_per_tonne') != put_strike or
                    any(type(q.get(k)) not in (int, float) or not math.isfinite(q[k]) or q[k] < 0
                        for q in (call, put) for k in ('premium_cny_per_tonne', 'fee_cny_per_tonne')) or
                    any(type(q.get('quoted_quantity_tonnes')) not in (int, float) or
                        type(qty) not in (int, float) or q['quoted_quantity_tonnes'] < qty
                        for q in (call, put)) or
                    not isinstance(addendum.get('collateral_rule'), Mapping) or
                    type(addendum['collateral_rule'].get('initial_cny_per_tonne')) not in (int, float) or
                    not math.isfinite(addendum['collateral_rule']['initial_cny_per_tonne']) or
                    addendum['collateral_rule']['initial_cny_per_tonne'] < 0 or
                    addendum['collateral_rule'].get('stress_rule') !=
                    'MAX_INITIAL_OR_SHORT_PUT_INTRINSIC_ON_FROZEN_PATH'):
                errors.append('collar_leg_quote_or_collateral_mismatch')
            elif call['premium_cny_per_tonne'] < put['premium_cny_per_tonne']:
                errors.append('unsupported_net_credit_collar')
            elif (call['premium_cny_per_tonne'] - put['premium_cny_per_tonne']) * qty > \
                    frozen.assumptions['premium_budget_cny']:
                errors.append('premium_budget_exceeded')
            elif qty > collar_max_quantity(frozen, market):
                errors.append('liquidity_budget_exceeded')
    elif product == 'FUTURE' and forward is not None and type(qty) in (int, float):
        margin = forward * qty * _value(quotes, 'SYN_MARGIN_RATE', month, 'fraction')
        if margin > frozen.assumptions['liquidity_budget_cny']:
            errors.append('margin_budget_exceeded')
    return CandidateDecision(not errors, cid, product, MappingProxyType(dict(raw) if isinstance(raw, Mapping) else {}),
                             tuple(errors), frozen.input_hash, frozen.generation_id, frozen.market_hash)
