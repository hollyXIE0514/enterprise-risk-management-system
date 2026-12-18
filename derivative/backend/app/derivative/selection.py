"""Frozen evaluation protocol and deterministic candidate eligibility gate.

Only an integration layer that has independently verified model runs and
validation records may supply CHECKED results. LLM explanations never choose
or alter the numeric winner here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number
from .scenario_analysis import (
    CandidateScenarioResult, ExtremeMetrics, rank_extreme_loss,
)


@dataclass(frozen=True)
class ComplexityComponents:
    legs: int
    path_features: int
    monitoring_events: int
    model_limitations: int
    operational_obligations: int

    def as_tuple(self) -> tuple[int, ...]:
        values = (self.legs, self.path_features, self.monitoring_events,
                  self.model_limitations, self.operational_obligations)
        if any(type(value) is not int or value < 0 for value in values) or self.legs < 1:
            raise ValueError("complexity components must be explicit counts")
        return values


@dataclass(frozen=True)
class EvaluationProtocol:
    version: str
    input_hash: str
    scenario_set_id: str
    scenario_ids: tuple[str, ...]
    worst_group_ids: tuple[str, ...]
    equivalence_tolerance: float


@dataclass(frozen=True)
class StrategyEvaluation:
    candidate: CandidateScenarioResult
    input_hash: str
    scenario_set_id: str
    complexity: ComplexityComponents
    constraint_issues: tuple[str, ...]
    model_run_ids: tuple[str, ...]
    validation_record_ids: tuple[str, ...]


@dataclass(frozen=True)
class SelectionResult:
    selected_id: str | None
    metrics: dict[str, ExtremeMetrics]
    excluded_ids: tuple[str, ...]
    protocol_version: str
    scenario_set_id: str
    input_hash: str


def _unique_ids(values: object, *, empty_ok: bool = False) -> bool:
    return (isinstance(values, tuple) and (empty_ok or bool(values)) and
            all(isinstance(item, str) and bool(item) for item in values) and
            len(set(values)) == len(values))


def select_checked_strategies(
    protocol: EvaluationProtocol,
    evaluations: Sequence[StrategyEvaluation],
) -> SelectionResult:
    """Compare only same-generation, constraint-clear, checked candidates."""
    if not isinstance(protocol, EvaluationProtocol):
        raise ValueError("frozen evaluation protocol required")
    if (not isinstance(protocol.version, str) or not protocol.version or
            not isinstance(protocol.scenario_set_id, str) or
            not protocol.scenario_set_id or
            not isinstance(protocol.input_hash, str) or
            re.fullmatch(r"[0-9a-f]{64}", protocol.input_hash) is None or
            not _unique_ids(protocol.scenario_ids) or
            not _unique_ids(protocol.worst_group_ids) or
            not set(protocol.worst_group_ids) <= set(protocol.scenario_ids)):
        raise ValueError("invalid frozen protocol identity or scenario group")
    _number("equivalence tolerance", protocol.equivalence_tolerance,
            nonnegative=True)
    if not isinstance(evaluations, (tuple, list)):
        raise ValueError("evaluations must be a sequence")
    seen = set()
    excluded = []
    eligible = []
    for evaluation in evaluations:
        if (not isinstance(evaluation, StrategyEvaluation) or
                not isinstance(evaluation.candidate, CandidateScenarioResult)):
            raise ValueError("strategy evaluation record required")
        candidate = evaluation.candidate
        if candidate.candidate_id in seen:
            raise ValueError("duplicate candidate ID")
        seen.add(candidate.candidate_id)
        if (evaluation.input_hash != protocol.input_hash or
                evaluation.scenario_set_id != protocol.scenario_set_id):
            raise ValueError("candidate uses a stale or different input suite")
        complexity = evaluation.complexity.as_tuple()
        if candidate.complexity != complexity:
            raise ValueError("candidate complexity differs from checked components")
        if (not isinstance(evaluation.constraint_issues, tuple) or
                any(not isinstance(issue, str) or not issue
                    for issue in evaluation.constraint_issues)):
            raise ValueError("constraint issue list is invalid")
        if candidate.status == "SUSPENDED" or evaluation.constraint_issues:
            excluded.append(candidate.candidate_id)
            continue
        if (candidate.status != "CHECKED" or
                not _unique_ids(evaluation.model_run_ids) or
                not _unique_ids(evaluation.validation_record_ids)):
            excluded.append(candidate.candidate_id)
            continue
        eligible.append(candidate)
    if not eligible:
        return SelectionResult(None, {}, tuple(excluded), protocol.version,
                               protocol.scenario_set_id, protocol.input_hash)
    ranked = rank_extreme_loss(eligible, protocol.scenario_ids,
                               protocol.worst_group_ids,
                               protocol.equivalence_tolerance)
    return SelectionResult(ranked.selected_id, dict(ranked.metrics),
                           tuple(excluded), protocol.version,
                           protocol.scenario_set_id, protocol.input_hash)
