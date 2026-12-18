"""Fail-closed draft assembly; no fabricated enterprise contract terms."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.contract_preparation import prepare_contract_draft
from app.derivative.gates import load_gate_catalogs


class ContractPreparationTests(unittest.TestCase):
    def test_missing_input_never_becomes_complete_contract(self):
        draft, decision = prepare_contract_draft(
            {}, "exposure", "proposal", (), load_gate_catalogs(),
            draft_id="draft", draft_version="1",
        )
        self.assertEqual(draft["status"], "CONTRACT_INCOMPLETE")
        self.assertFalse(decision.accepted)
        self.assertEqual(draft["fields"], {})
        self.assertEqual(draft["legs"], [])
        self.assertTrue(draft["missing_term_paths"])
        self.assertRegex(draft["contract_hash"], r"^[0-9a-f]{64}$")

    def test_no_term_or_context_is_invented_for_unknown_leg(self):
        spec = {"leg_id": "leg", "term_id": "unknown", "term_version": "v1",
                "position_side": "LONG", "field_bindings": {"underlying": "underlying_index"}}
        draft, decision = prepare_contract_draft(
            {}, "exposure", "proposal", (spec,), load_gate_catalogs(),
            draft_id="draft", draft_version="1",
        )
        self.assertFalse(decision.accepted)
        self.assertEqual(draft["legs"][0]["fields"], {})
        self.assertNotIn("unknown", draft["source_refs"])

    def test_strategy_term_requires_explicit_version(self):
        bundle = {"terms_catalog": [
            {"term_id": "strategy", "term_version": "v1", "source_ref": "s1"},
            {"term_id": "strategy", "term_version": "v2", "source_ref": "s2"},
        ]}
        with self.assertRaises(ValueError):
            prepare_contract_draft(bundle, "exposure", "proposal", (),
                                   load_gate_catalogs(), draft_id="draft",
                                   draft_version="v1", strategy_term_id="strategy")
        draft, _ = prepare_contract_draft(
            bundle, "exposure", "proposal", (), load_gate_catalogs(),
            draft_id="draft", draft_version="v1",
            strategy_term_id="strategy", strategy_term_version="v2")
        self.assertEqual(draft["strategy_term_version"], "v2")
        self.assertIn("s2", draft["source_refs"])
        self.assertNotIn("s1", draft["source_refs"])

    def test_duplicate_source_term_version_is_rejected(self):
        bundle = {"terms_catalog": [
            {"term_id": "term", "term_version": "v1", "source_ref": "s1"},
            {"term_id": "term", "term_version": "v1", "source_ref": "s2"},
        ]}
        with self.assertRaises(ValueError):
            prepare_contract_draft(bundle, "exposure", "proposal", (),
                                   load_gate_catalogs(), draft_id="draft",
                                   draft_version="v1")


if __name__ == "__main__":
    unittest.main()
