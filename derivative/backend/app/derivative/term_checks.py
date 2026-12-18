"""Deterministic structural checks for RiskCase terms and Derivative leg bindings.

These checks do not execute a payoff or prove that a parsed rule matches source text.
"""

from __future__ import annotations

from collections.abc import Mapping

from .gates import GateDecision, GateIssue


EVENT_TYPES = frozenset({
    "FIXING", "STRIKE_FIXING", "BARRIER_CHECK", "LADDER_STEP", "EXERCISE",
    "PAYOFF", "SETTLEMENT", "DELIVERY", "TERMINATION",
})


def _record(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _gap(path: str) -> GateIssue:
    return GateIssue("CONTRACT_INCOMPLETE", path)


def check_event_structure(term: Mapping) -> GateDecision:
    """Check unique ordered events and resolvable, earlier dependencies."""
    term = _record(term)
    events = term.get("events")
    fields = _record(term.get("fields"))
    if not isinstance(events, list) or not events:
        return GateDecision((_gap("events"),))
    issues: list[GateIssue] = []
    ids: dict[str, int] = {}
    sequences: set[int] = set()
    previous_sequence = 0
    for index, raw_event in enumerate(events):
        event = _record(raw_event)
        path = f"events.{index}"
        event_id = event.get("event_id")
        if not _id(event_id) or event_id in ids:
            issues.append(_gap(path + ".event_id"))
        sequence = event.get("sequence")
        if (type(sequence) is not int or sequence != index + 1 or
                sequence in sequences or sequence <= previous_sequence):
            issues.append(_gap(path + ".sequence"))
        else:
            sequences.add(sequence)
            previous_sequence = sequence
        if _id(event_id) and type(sequence) is int and sequence > 0:
            ids[event_id] = sequence
        event_type = event.get("event_type")
        if not _id(event_type) or event_type not in EVENT_TYPES:
            issues.append(_gap(path + ".event_type"))
        for ref_name in ("schedule_ref", "rule_ref"):
            ref = event.get(ref_name)
            field = _record(fields.get(ref)) if _id(ref) else {}
            if (not field or field.get("field_status") not in
                    ("PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED") or
                    field.get("verification_status") != "CHECKED" or
                    not _id(field.get("source_ref")) or not _id(field.get("permission_ref"))):
                issues.append(_gap(path + "." + ref_name))
        dependencies = event.get("depends_on_event_ids")
        if (not isinstance(dependencies, list) or
                any(not _id(ref) for ref in dependencies) or
                len(dependencies) != len(set(ref for ref in dependencies if _id(ref)))):
            issues.append(_gap(path + ".depends_on_event_ids"))
    for index, raw_event in enumerate(events):
        event = _record(raw_event)
        sequence = event.get("sequence")
        dependencies = event.get("depends_on_event_ids")
        for ref in dependencies if isinstance(dependencies, list) else []:
            if not _id(ref) or ref not in ids or type(sequence) is not int or ids[ref] >= sequence:
                issues.append(_gap(f"events.{index}.depends_on_event_ids"))
                break
    return GateDecision(tuple(issues))


def check_leg_bindings(term: Mapping, leg: Mapping) -> GateDecision:
    """Require every draft leg field to be an exact copy of a named RiskCase term field."""
    term, leg = _record(term), _record(leg)
    term_fields, leg_fields = _record(term.get("fields")), _record(leg.get("fields"))
    bindings = leg.get("field_bindings")
    if not isinstance(bindings, Mapping) or not bindings:
        return GateDecision((_gap("field_bindings"),))
    issues: list[GateIssue] = []
    if set(bindings) != set(leg_fields):
        issues.append(_gap("field_bindings"))
    for target, source in bindings.items():
        if (not _id(target) or not _id(source) or source not in term_fields or
                target not in leg_fields or leg_fields[target] != term_fields[source]):
            issues.append(_gap("field_bindings." + str(target)))
    return GateDecision(tuple(issues))


def check_venue_structure(term: Mapping, context: Mapping) -> GateDecision:
    """Check the venue and counterparty identifiers before legal semantic review."""
    term, context = _record(term), _record(context)
    issues: list[GateIssue] = []
    venue = term.get("venue_type")
    if venue not in ("EXCHANGE", "OTC"):
        issues.append(_gap("venue_type"))
    if context.get("venue_type") != venue:
        issues.append(_gap("contracting_context_ref"))
    counterparty_id = context.get("counterparty_id")
    if venue == "OTC" and not _id(counterparty_id):
        issues.append(_gap("counterparty_id"))
    if venue == "EXCHANGE" and counterparty_id is not None and not _id(counterparty_id):
        issues.append(_gap("counterparty_id"))
    return GateDecision(tuple(issues))
