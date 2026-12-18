"""Freeze test-only enterprise assumptions without changing market observations."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


FIELDS = frozenset({'purchase_tonnes', 'fixed_purchase_tonnes', 'sale_tonnes',
                    'sale_pass_through', 'existing_future_tonnes',
                    'premium_budget_cny', 'liquidity_budget_cny', 'unit', 'objective'})


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def synthetic_future_quote_fields(market: Mapping) -> Mapping:
    return next((quote['fields'] for snapshot in market['input_bundle']['market_snapshots']
                 for quote in snapshot['quotes'] if quote['quote_id'] == 'SYN_FUTURE_PRICE'), {})


@dataclass(frozen=True)
class FrozenSimulationInput:
    assumptions: Mapping
    provenance: Mapping
    market_hash: str
    input_hash: str
    generation_id: str
    classification: str
    prompt_version: str
    response_id: str
    _fixture_json: str

    @property
    def fixture(self) -> Mapping:
        return json.loads(self._fixture_json)


def freeze_assumptions(raw: Mapping, market_bundle: Mapping, *,
                       prompt_version: str, response_id: str) -> FrozenSimulationInput:
    if not isinstance(raw, Mapping) or set(raw) != FIELDS:
        raise ValueError('enterprise assumption fields missing or market/result fields supplied')
    if raw['unit'] != 'tonne' or not isinstance(raw['objective'], str) or not raw['objective']:
        raise ValueError('invalid unit or objective')
    if not prompt_version or not response_id:
        raise ValueError('prompt version and response ID required')
    for key in FIELDS - {'unit', 'objective'}:
        v = raw[key]
        if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
            raise ValueError(f'invalid assumption: {key}')
    if (raw['fixed_purchase_tonnes'] > raw['purchase_tonnes'] or
            raw['sale_pass_through'] > 1 or raw['existing_future_tonnes'] > raw['purchase_tonnes']):
        raise ValueError('inconsistent enterprise assumptions')
    if (market_bundle.get('risk_case_context', {}).get('adverse_price_direction') == 'UP' and
            raw['purchase_tonnes'] - raw['fixed_purchase_tonnes'] -
            raw['sale_tonnes'] * raw['sale_pass_through'] - raw['existing_future_tonnes'] < 1):
        raise ValueError('upward purchase risk needs at least one tonne of residual exposure')
    if market_bundle.get('manifest', {}).get('classification') != 'SYNTHETIC_TEST_ONLY':
        raise ValueError('test-only market bundle required')
    market_hash = _digest(market_bundle)
    assumptions = copy.deepcopy(dict(raw))
    input_hash = _digest({'assumptions': assumptions, 'market_hash': market_hash,
                          'prompt_version': prompt_version, 'response_id': response_id})
    return FrozenSimulationInput(MappingProxyType(assumptions), {k: {'status': 'AI_ASSUMPTION',
            'unit': 'tonne' if k.endswith('tonnes') else 'CNY' if k.endswith('_cny') else None,
            'prompt_version': prompt_version, 'response_id': response_id} for k in FIELDS},
            market_hash, input_hash, f'SIM-{input_hash[:16]}', 'SYNTHETIC_TEST_ONLY',
            prompt_version, response_id, json.dumps(market_bundle, ensure_ascii=False, allow_nan=False))


def build_exposure_input(frozen: FrozenSimulationInput) -> Mapping:
    bundle = copy.deepcopy(frozen.fixture['input_bundle'])
    a = frozen.assumptions
    legs = bundle['exposure_inputs'][0]['business_legs']
    for leg, quantity, fixed in ((legs[0], a['purchase_tonnes'], a['fixed_purchase_tonnes']),
                                 (legs[1], a['sale_tonnes'], 0)):
        leg['fields']['quantity_schedule']['value']['rows'][0]['quantity'] = quantity
        leg['fields']['fixed_price_portion']['value'] = fixed
    sale_expression = legs[1]['fields']['price_formula']['value']['expression']
    sale_expression['args'][1]['args'][0]['value'] = a['sale_pass_through']
    bundle['exposure_inputs'][0]['existing_protections'][0]['remaining_quantity']['value'] = a['existing_future_tonnes']
    bundle['generation_id'] = frozen.generation_id
    bundle['input_hash'] = frozen.input_hash
    return bundle


def assess_simulation_exposure(frozen: FrozenSimulationInput) -> Mapping:
    """Explicit single-period affine identity, separate from production input gates."""
    a = frozen.assumptions
    purchase = a['purchase_tonnes'] - a['fixed_purchase_tonnes']
    sale = a['sale_tonnes'] * a['sale_pass_through']
    hedge = a['existing_future_tonnes']
    return {'status': 'TEST_DETERMINED', 'purchase_tonnes': purchase,
            'sale_tonnes': sale, 'existing_hedge_tonnes': hedge,
            'residual_tonnes': purchase - sale - hedge,
            'input_hash': frozen.input_hash, 'generation_id': frozen.generation_id,
            'classification': 'SYNTHETIC_TEST_ONLY'}
