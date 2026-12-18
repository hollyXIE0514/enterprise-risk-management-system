"""Narrow, injectable JSON interface for the simulation LLM stages."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Protocol
from urllib.parse import urlsplit


STAGES = frozenset({'ASSUMPTIONS', 'CANDIDATES', 'SELECTION', 'BATCH_PROPOSALS', 'BATCH_SELECTION'})
FORBIDDEN = frozenset({'price', 'option_price', 'fair_value', 'pnl', 'profit', 'loss',
                       'greeks', 'cash_flow', 'cashflows', 'tail_loss', 'validation_status'})
RESPONSE_KEYS = {
    'ASSUMPTIONS': frozenset({'assumptions'}),
    'CANDIDATES': frozenset({'candidates'}),
    'BATCH_PROPOSALS': frozenset({'candidates'}),
    'BATCH_SELECTION': frozenset({'candidate_id', 'comparison_id', 'verdict', 'reason',
                                 'remaining_risk', 'quote_tradeoff', 'reviewed_terms', 'evidence'}),
    'SELECTION': frozenset({'candidate_id', 'input_hash', 'scenario_set_hash',
                            'cited_metrics', 'tradeoff'}),
}


class SimulationLlmPort(Protocol):
    def complete_json(self, stage: str, payload: Mapping) -> Mapping: ...


def _has_result_field(node: object) -> bool:
    if isinstance(node, Mapping):
        return any(str(k).lower() in FORBIDDEN or _has_result_field(v) for k, v in node.items())
    if isinstance(node, list):
        return any(_has_result_field(v) for v in node)
    return False


def _valid_shape(stage: str, response: Mapping) -> bool:
    if set(response) != RESPONSE_KEYS[stage]:
        return False
    if stage == 'ASSUMPTIONS':
        return isinstance(response['assumptions'], Mapping)
    if stage in ('CANDIDATES', 'BATCH_PROPOSALS'):
        return isinstance(response['candidates'], list)
    if stage == 'BATCH_SELECTION':
        return (all(isinstance(response[key], str) for key in
                    ('candidate_id', 'comparison_id', 'verdict', 'reason', 'remaining_risk', 'quote_tradeoff'))
                and isinstance(response['reviewed_terms'], dict) and isinstance(response['evidence'], dict))
    return (isinstance(response['candidate_id'], str) and
            isinstance(response['input_hash'], str) and
            isinstance(response['scenario_set_hash'], str) and
            isinstance(response['cited_metrics'], Mapping) and
            isinstance(response['tradeoff'], str))


def request_stage(port: SimulationLlmPort, stage: str, payload: Mapping, *,
                  max_revisions: int = 1) -> Mapping:
    if stage not in STAGES or type(max_revisions) is not int or not 0 <= max_revisions <= 1:
        raise ValueError('invalid simulation stage or retry count')
    if not isinstance(payload, Mapping):
        raise ValueError('stage payload must be a mapping')
    for attempt in range(max_revisions + 1):
        try:
            response = port.complete_json(stage, payload if attempt == 0 else
                                          {**payload, 'revision_reason': 'invalid JSON shape or computed result field'})
        except ValueError:
            continue
        if isinstance(response, Mapping) and _valid_shape(stage, response) and not _has_result_field(response):
            return response
    raise ValueError(f'{stage} response failed validation after bounded revision')


def _temperature_rejected(error: Exception) -> bool:
    if getattr(error, 'status_code', None) not in (400, 422):
        return False
    message = str(error).lower()
    return 'temperature' in message and any(word in message for word in
                                            ('unsupported', 'not supported', 'only the default', 'unknown parameter'))


class OpenAiSimulationPort:
    def __init__(self, client: object, model: str, *, temperature: float | None = None):
        if client is None or not isinstance(model, str) or not model:
            raise ValueError('explicit client and model required')
        self.client = client
        self.model = model
        self.last_response_id = None
        self.temperature = temperature
        self.temperature_supported = temperature is not None
        self.thinking_mode = None
        if model == 'deepseek-flash' and temperature == 0:
            endpoint = urlsplit(str(getattr(client, 'base_url', '')))
            if endpoint.scheme == 'https' and endpoint.hostname == 'api.deepseek.com':
                self.thinking_mode = 'disabled'
        self.last_response_model = None
        self.last_system_fingerprint = None

    def complete_json(self, stage: str, payload: Mapping) -> Mapping:
        if stage not in STAGES:
            raise ValueError('invalid stage')
        instructions = ('Return one JSON object only. Propose assumptions, contract terms or a '
                        'selection as requested. Never calculate or supply price, P&L, risk '
                        'metrics or verification status. All enterprise values are AI assumptions '
                        'for a synthetic test; never present them as facts. '
                        f'This stage must have exactly these top-level keys: {sorted(RESPONSE_KEYS[stage])}. '
                        'SELECTION cited_metrics is a map from candidate ID to a map of exact metric ID and value. '
                        'When only one derivative is eligible, cite BASELINE as the comparison peer '
                        'using exact baseline_metrics. When two or more derivatives are eligible, '
                        'cited_metrics must include the chosen ID and at least one other eligible derivative '
                        'ID with an exact metric from each. If choosing BASELINE, cite BASELINE and at least '
                        'one eligible derivative. Do not select or cite an excluded derivative.')
        if stage == 'ASSUMPTIONS':
            instructions += (
                ' The assumptions object must be flat and have no extra keys. Its exact keys are '
                'purchase_tonnes, fixed_purchase_tonnes, sale_tonnes, sale_pass_through, '
                'existing_future_tonnes, premium_budget_cny, liquidity_budget_cny, unit, objective. '
                'All quantity and budget values are nonnegative JSON numbers, not strings or objects. '
                'fixed_purchase_tonnes must not exceed purchase_tonnes; sale_pass_through is from 0 to 1; '
                'existing_future_tonnes must not exceed purchase_tonnes. unit must be exactly "tonne"; '
                'objective is a nonempty string. Choose the numbers as explicit hypotheses; do not copy '
                'market quotes into enterprise assumptions. For this upward purchase-cost case, '
                'purchase_tonnes minus fixed_purchase_tonnes minus sale_tonnes times '
                'sale_pass_through minus existing_future_tonnes must be at least one tonne.'
            )
        elif stage == 'CANDIDATES':
            instructions += (
                ' The candidates array must contain at least two economically distinct flat objects '
                'with no extra keys. For FUTURE use exactly candidate_id, product, contract_month, '
                'direction, quantity_tonnes, quote_id. For AMERICAN_CALL add premium_quote_id, '
                'strike_cny_per_tonne, exercise_style. direction must be "LONG", never "BUY". '
                'quantity_tonnes must be a positive integer no greater than residual_tonnes. '
                'For both products quote_id must be "SYN_FUTURE_PRICE". For the call, '
                'premium_quote_id must be the matching synthetic option ask quote ID provided '
                'in the input, strike must match that quote, and exercise_style must be "AMERICAN". '
                'For the call, quantity_tonnes must not exceed the quote\'s quoted_quantity_tonnes. '
                'Use the exact contract month and quote IDs given; do not add tranche, price, '
                'P&L, or other fields. Keep premium within premium_budget_cny. '
                'If OTC_COLLAR is allowed, propose one using exactly candidate_id, product, '
                'contract_month, direction, quantity_tonnes, quote_id, call_quote_id, '
                'put_quote_id, call_strike_cny_per_tonne, put_strike_cny_per_tonne, '
                'exercise_style. Set product to OTC_COLLAR, direction LONG and exercise_style '
                'EUROPEAN; use the matching call ASK and put BID IDs and strikes in '
                'synthetic_collar_quotes. Its positive integer quantity must not exceed '
                'collar_max_quantity_tonnes, the code-calculated cap for both budgets and '
                'frozen collateral stress. Do not invent a quote, collateral rule or result.'
            )
        if stage == 'BATCH_PROPOSALS':
            instructions = (
                'Return only JSON with one key candidates. Each candidate has exactly product, offer_id, '
                'terms, protection_end_date, quantity_tonnes, pricing_model_id, design_reason. '
                'Inputs are frozen synthetic assumptions. Design one candidate per listed available product code, '
                'including distinct call and put variants if both are listed. Return an empty list only if none '
                'are available. Choose ONE matching offer from that product\'s '
                'offers. Copy its offer_id, terms object and protection_end_date unchanged. A candidate may '
                'choose its own positive integer quantity up to that offer\'s max_quantity_tonnes. '
                'Use that maximum if you see no reason in the given objective to use a smaller size. '
                'Select a compatible pricing route for each product from its list. If methods are equally '
                'suitable, prefer the first listed method for reproducibility. In design_reason write one short '
                'Chinese sentence describing the variant\'s use or limitations relative to this batch\'s risk. '
                'Keep this sentence qualitative, with no digits or restated dates, strikes or quantities. '
                'The application presents the verified terms separately. Do not generate quotes or metrics.'
            )
        elif stage == 'BATCH_SELECTION':
            instructions = (
                'Review the contract designs against the procurement batch and code-computed metrics. '
                'Return JSON with exactly candidate_id, comparison_id, verdict, reviewed_terms, evidence, '
                'reason, remaining_risk, quote_tradeoff. Choose two distinct IDs from eligible. The evidence object must have '
                'exactly those two candidate IDs as keys, with the respective complete metrics objects copied '
                'verbatim as values. Copy the selected candidate\'s review_terms object verbatim into reviewed_terms. '
                'Use APPROVE for a suitable derivative, REVISE if the selected derivative needs changes before '
                'issue, or NO_TRADE with candidate_id BASELINE. Judge the supplied business objective, '
                'comparing protection in every adverse scenario against downside cost and funding. '
                'In reason summarize the business decision in Chinese, considering term alignment, coverage, '
                'upside protection and downside cost. If REVISE, say what to change. cost_basis includes '
                'premium, fees, financing and the total cost before payoff. If the chosen option has a positive '
                'quote_minus_model_total_cny, quote_tradeoff must explain in Chinese why the additional '
                'cost is justified by the protection (or why a better quote is needed for REVISE). '
                'Explain willingness to pay relative to the comparison, without speculating about why the quote '
                'differs from the model or claiming the full procurement batch has a price cap. '
                'Leave all statements about what makes up the cost to the application; discuss only the '
                'business tradeoff in quote_tradeoff. '
                'The valuation already uses this contract\'s expiry and exercise terms. '
                'All eligible product codes may be selected. For path options, scenario_path_outcomes records '
                'whether a barrier activates and the average-price mismatch to the single procurement fixing. '
                'Nominal quantity alone does not imply protection. Compare scenario_cashflow_improvement_cny, '
                'including paired moderate-up paths where supplied. Pay particular attention to a rise that never '
                'reaches the barrier, and distinguish a put\'s falling-price protection from protection on purchases. '
                'Otherwise quote_tradeoff may be an empty string. In remaining_risk describe residual exposures '
                'or conditions for review. Keep all notes qualitative, under 300 characters and without digits. '
                'The application displays the verified prices, fees and amounts separately. Use supplied facts.'
            )
        request = dict(
            model=self.model, response_format={'type': 'json_object'}, timeout=60,
            messages=[{'role': 'system', 'content': instructions},
                      {'role': 'user', 'content': json.dumps({'stage': stage, 'input': payload},
                                                            ensure_ascii=False, allow_nan=False)}])
        create = self.client.chat.completions.create
        if self.temperature_supported:
            request['temperature'] = self.temperature
        if self.thinking_mode is not None:
            request['extra_body'] = {'thinking': {'type': self.thinking_mode}}
        try:
            response = create(**request)
        except Exception as error:
            if self.thinking_mode is not None or 'temperature' not in request or not _temperature_rejected(error):
                raise
            self.temperature_supported = False
            request.pop('temperature')
            response = create(**request)
        self.last_response_id = getattr(response, 'id', None)
        self.last_response_model = getattr(response, 'model', None)
        self.last_system_fingerprint = getattr(response, 'system_fingerprint', None)
        try:
            result = json.loads(response.choices[0].message.content)
        except (AttributeError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise ValueError('provider returned malformed JSON') from error
        if not isinstance(result, dict):
            raise ValueError('provider returned non-object JSON')
        return result
