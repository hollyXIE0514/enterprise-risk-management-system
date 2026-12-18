"""Evaluate only caller-supplied scenarios, then compare checked P&L.

Scenario vectors, extreme windows and equivalence tolerance must be frozen
upstream before any candidate is evaluated. No paths or shocks are generated.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from .cashflow_ledger import Cashflow
from .enterprise_pnl import EnterprisePnl, calculate_enterprise_pnl
from .pricing_analytic import _number


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    kind: str
    factors: Mapping[str, float]
    as_of: date | None = None
    available_at: date | None = None
    observed_at: date | None = None


@dataclass(frozen=True)
class ScenarioPnl:
    scenario_id: str
    kind: str
    pnl: EnterprisePnl


@dataclass(frozen=True)
class CandidateScenarioResult:
    candidate_id: str
    status: str
    complexity: tuple[int, ...]
    scenarios: tuple[ScenarioPnl, ...]


@dataclass(frozen=True)
class ExtremeMetrics:
    maximum_loss: float
    worst_group_mean_loss: float
    complexity: tuple[int, ...]


@dataclass(frozen=True)
class Ranking:
    selected_id: str | None
    metrics: Mapping[str, ExtremeMetrics]
    excluded_ids: tuple[str, ...]


def _ids(ids: Sequence[str], name: str) -> tuple[str, ...]:
    if (not isinstance(ids, (tuple, list)) or not ids or
            any(not isinstance(x, str) or not x for x in ids) or
            len(set(ids)) != len(ids)):
        raise ValueError(f"{name} must be nonempty unique IDs")
    return tuple(ids)


def evaluate_scenarios(
    scenarios: Sequence[Scenario],
    code_owned_cashflow_evaluator: Callable[[Mapping[str, float]], Sequence[Cashflow]],
) -> tuple[ScenarioPnl, ...]:
    """Apply a code-owned cash-flow rule to each supplied factor vector."""
    if not isinstance(scenarios, (tuple, list)) or not callable(
            code_owned_cashflow_evaluator):
        raise ValueError("supplied scenarios and code-owned evaluator required")
    _ids(tuple(x.scenario_id for x in scenarios if isinstance(x, Scenario)),
         "scenario IDs")
    if any(not isinstance(x, Scenario) for x in scenarios):
        raise ValueError("each scenario must be a Scenario")
    checked = []
    for scenario in scenarios:
        if scenario.kind not in ("BASE", "HISTORICAL_REPLAY", "STRESS"):
            raise ValueError("unknown scenario kind")
        if not isinstance(scenario.factors, Mapping) or not scenario.factors:
            raise ValueError("scenario needs explicit factor values")
        if scenario.kind == "HISTORICAL_REPLAY":
            if (type(scenario.as_of) is not date or
                    type(scenario.available_at) is not date or
                    type(scenario.observed_at) is not date or
                    scenario.observed_at > scenario.available_at or
                    scenario.available_at > scenario.as_of):
                raise ValueError("historical observation/publication must precede as_of")
        elif (scenario.as_of is not None or scenario.available_at is not None or
              scenario.observed_at is not None):
            raise ValueError("historical vintage is only valid for historical replay")
        factors = {}
        for key, value in scenario.factors.items():
            if not isinstance(key, str) or not key:
                raise ValueError("scenario factor name is required")
            factors[key] = _number(key, value)
        checked.append((scenario, MappingProxyType(factors)))
    results = []
    currency = None
    for scenario, factors in checked:
        pnl = calculate_enterprise_pnl(code_owned_cashflow_evaluator(factors))
        if currency is not None and pnl.currency != currency:
            raise ValueError("scenario currencies do not match")
        currency = pnl.currency
        results.append(ScenarioPnl(scenario.scenario_id, scenario.kind, pnl))
    return tuple(results)


def rank_extreme_loss(
    candidates: Sequence[CandidateScenarioResult],
    frozen_scenario_ids: Sequence[str], worst_group_ids: Sequence[str],
    equivalence_tolerance: float,
) -> Ranking:
    """Minimize worst enterprise loss, then tail mean, then complexity.

    Tolerance is applied in two stages against each stage's global minimum,
    avoiding pairwise non-transitive ties. Suspended candidates are excluded.
    """
    frozen = _ids(frozen_scenario_ids, "frozen scenarios")
    worst = _ids(worst_group_ids, "worst group")
    if not set(worst) <= set(frozen):
        raise ValueError("worst group must be in the frozen scenarios")
    tolerance = _number("equivalence tolerance", equivalence_tolerance,
                        nonnegative=True)
    if not isinstance(candidates, (tuple, list)) or not candidates:
        raise ValueError("at least one candidate is required")
    seen: set[str] = set()
    excluded = []
    metrics = {}
    currency = None
    for candidate in candidates:
        if (not isinstance(candidate, CandidateScenarioResult) or
                not isinstance(candidate.candidate_id, str) or
                not candidate.candidate_id or candidate.candidate_id in seen):
            raise ValueError("candidate IDs must be unique and nonempty")
        seen.add(candidate.candidate_id)
        if candidate.status not in ("CHECKED", "SUSPENDED"):
            raise ValueError("candidate status must be CHECKED or SUSPENDED")
        if (not isinstance(candidate.complexity, tuple) or
                not candidate.complexity or
                any(type(x) is not int or x < 0 for x in candidate.complexity)):
            raise ValueError("complexity must be explicit nonnegative integers")
        if candidate.status == "SUSPENDED":
            if candidate.scenarios:
                raise ValueError("suspended candidate cannot carry ranked results")
            excluded.append(candidate.candidate_id)
            continue
        if not isinstance(candidate.scenarios, (tuple, list)):
            raise ValueError("checked candidate requires scenario results")
        results = {}
        for item in candidate.scenarios:
            if (not isinstance(item, ScenarioPnl) or
                    item.scenario_id in results or
                    not isinstance(item.pnl, EnterprisePnl)):
                raise ValueError("invalid or duplicate scenario result")
            if currency is not None and item.pnl.currency != currency:
                raise ValueError("candidate currencies do not match")
            currency = item.pnl.currency
            results[item.scenario_id] = item.pnl
        if set(results) != set(frozen):
            raise ValueError("candidate scenario set differs from frozen set")
        losses = {sid: max(0.0, -_number("enterprise net",
                                             results[sid].adopted_net))
                  for sid in frozen}
        metrics[candidate.candidate_id] = ExtremeMetrics(
            max(losses.values()),
            math.fsum(losses[sid] for sid in worst) / len(worst),
            candidate.complexity,
        )
    if not metrics:
        return Ranking(None, MappingProxyType({}), tuple(excluded))
    best_max = min(x.maximum_loss for x in metrics.values())
    primary = {key: x for key, x in metrics.items()
               if x.maximum_loss <= best_max + tolerance}
    best_tail = min(x.worst_group_mean_loss for x in primary.values())
    finalists = {key: x for key, x in primary.items()
                 if x.worst_group_mean_loss <= best_tail + tolerance}
    winner = min(finalists, key=lambda key: (finalists[key].complexity, key))
    return Ranking(winner, MappingProxyType(metrics), tuple(excluded))
