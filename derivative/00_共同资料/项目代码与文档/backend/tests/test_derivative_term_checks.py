"""Structural rejection checks; no fabricated RiskCase case or market values."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.term_checks import (
    check_event_structure,
    check_leg_bindings,
    check_venue_structure,
)


SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs/d0/agent-bundles.v2.schema.json"


class DerivativeTermChecksTests(unittest.TestCase):
    def test_event_contract_requires_order_and_dependencies(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        required = set(schema["$defs"]["TermEvent"]["required"])
        self.assertTrue({"sequence", "depends_on_event_ids"} <= required)

    def test_leg_contract_requires_field_bindings(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertIn("field_bindings", schema["$defs"]["ContractLeg"]["required"])

    def test_combo_proposal_and_draft_have_parent_term_reference(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertIn("strategy_term_id", schema["$defs"]["InstrumentProposal"]["required"])
        draft_required = set(schema["$defs"]["DerivativeContractDraft"]["required"])
        self.assertTrue({"strategy_term_id", "strategy_term_version"} <= draft_required)

    def test_missing_event_sequence_is_rejected(self):
        result = check_event_structure({"events": [{"event_type": "PAYOFF"}]})
        self.assertFalse(result.accepted)
        self.assertIn("events.0.sequence", result.missing_paths)

    def test_ordered_event_structure_can_pass_without_business_values(self):
        result = check_event_structure({
            "fields": {"PAYOFF": {"field_status": "PUBLIC_CORROBORATED",
                                  "verification_status": "CHECKED",
                                  "source_ref": "PAYOFF", "permission_ref": "PAYOFF"}},
            "events": [{"event_id": "PAYOFF", "event_type": "PAYOFF", "sequence": 1,
                        "depends_on_event_ids": [], "schedule_ref": "PAYOFF", "rule_ref": "PAYOFF"}],
        })
        self.assertTrue(result.accepted)

    def test_sequence_must_start_at_one(self):
        result = check_event_structure({
            "fields": {"PAYOFF": {"field_status": "PUBLIC_CORROBORATED",
                                  "verification_status": "CHECKED",
                                  "source_ref": "PAYOFF", "permission_ref": "PAYOFF"}},
            "events": [{"event_id": "PAYOFF", "event_type": "PAYOFF", "sequence": 2,
                        "depends_on_event_ids": [], "schedule_ref": "PAYOFF", "rule_ref": "PAYOFF"}],
        })
        self.assertIn("events.0.sequence", result.missing_paths)

    def test_event_cannot_depend_on_a_later_event(self):
        fields = {name: {"field_status": "PUBLIC_CORROBORATED"}
                  for name in ("FIXING", "PAYOFF")}
        events = [
            {"event_id": "FIXING", "event_type": "FIXING", "sequence": 1,
             "depends_on_event_ids": ["PAYOFF"], "schedule_ref": "FIXING", "rule_ref": "PAYOFF"},
            {"event_id": "PAYOFF", "event_type": "PAYOFF", "sequence": 2,
             "depends_on_event_ids": [], "schedule_ref": "FIXING", "rule_ref": "PAYOFF"},
        ]
        result = check_event_structure({"fields": fields, "events": events})
        self.assertIn("events.0.depends_on_event_ids", result.missing_paths)

    def test_missing_leg_bindings_are_rejected(self):
        result = check_leg_bindings({"fields": {}}, {"fields": {}})
        self.assertFalse(result.accepted)
        self.assertIn("field_bindings", result.missing_paths)

    def test_leg_cannot_add_an_unbound_field(self):
        term = {"fields": {"underlying": {"value": None}}}
        leg = {"fields": {"underlying": {"value": None}, "extra": {"value": None}},
               "field_bindings": {"underlying": "underlying"}}
        result = check_leg_bindings(term, leg)
        self.assertIn("field_bindings", result.missing_paths)

    def test_exact_field_binding_can_pass_without_business_values(self):
        field = {"field_status": "UNKNOWN", "value": None}
        result = check_leg_bindings(
            {"fields": {"payoff_definition": field}},
            {"fields": {"payoff_definition": field},
             "field_bindings": {"payoff_definition": "payoff_definition"}},
        )
        self.assertTrue(result.accepted)

    def test_missing_venue_context_is_rejected(self):
        result = check_venue_structure({}, {})
        self.assertFalse(result.accepted)
        self.assertIn("venue_type", result.missing_paths)

    def test_otc_venue_identifiers_can_pass_without_contract_values(self):
        result = check_venue_structure(
            {"venue_type": "OTC"},
            {"venue_type": "OTC", "counterparty_id": "OTC"},
        )
        self.assertTrue(result.accepted)


if __name__ == "__main__":
    unittest.main()
