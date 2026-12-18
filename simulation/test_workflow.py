"""Positive and negative checks for the offline exercise (no network or credentials)."""
from copy import deepcopy
from pathlib import Path
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from simulation.prepare import ROOT, calculate, digest_file, report_inputs
from simulation.report import remap_report

sys.path.insert(0, str(ROOT / "derivreport"))
from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.graph.nodes.n5_verify import n5_verify
from deriv_report.rules.v01_v30 import v06
from deriv_report.store.audit_package import verify_package


class SimulationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case, cls.full, cls.part = calculate()
        cls.a, cls.b = report_inputs(cls.case, cls.part, len(cls.full["proposals"]))

    def test_portfolio_scope(self):
        self.assertEqual(len(self.full["proposals"]),57)
        self.assertEqual(sum(p["branch_status"]=="VALUATION_SUSPENDED" for p in self.full["proposals"]),56)
        self.assertEqual([p["product_type"] for p in self.part["proposals"]],["COMMODITY_LINEAR__FUTURE"])
        self.assertNotEqual(self.part["bundle_id"], self.full["bundle_id"])
        self.assertIn(self.full["bundle_id"], self.part["reference_ids"])
        self.assertNotIn("instrument_fv",self.full["model_runs"][0]["results"])
        self.assertEqual(self.part["model_runs"][0]["results"]["instrument_fv"]["value"],400000)

    def test_history_cutoff(self):
        prices=self.b["market_snapshot"]["price_series"]
        self.assertGreaterEqual(len(prices),21)
        self.assertTrue(all(x["date"]<=self.case["as_of"] for x in prices))
        self.assertEqual(self.b["market_snapshot"]["as_of"],self.case["as_of"])

    def test_scenario_tamper(self):
        b=deepcopy(self.b)
        self.assertTrue(v06({"view":build_logical_view(self.a,b)}).passed)
        b["model_runs"][-1]["numeric_fields"]["hedged_cashflow"]["value"]="1"
        self.assertFalse(v06({"view":build_logical_view(self.a,b)}).passed)

    def test_quantity_mismatch(self):
        part=deepcopy(self.part)
        part["exposures"][0]["open_quantity"]["value"]+=1
        with self.assertRaises(ValueError):
            report_inputs(self.case,part,57)

    def test_link_mismatch(self):
        raw={"task_id":self.case["task_id"],"case_bundle_id":self.a["meta"]["bundle_id"],
             "derivative_bundle_id":self.b["meta"]["bundle_id"],"outcome":"SUCCESS",
             "synthetic_flag":True,"report_bundle_id":"example","chapters":[]}
        sig={"task_id":raw["task_id"],"report_version":"1","pdf_sha256":"sample"}
        for key in ("task_id","case_bundle_id","derivative_bundle_id","outcome","synthetic_flag"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                remap_report(dict(raw,**{key:None}),self.case,self.part,self.a,self.b,sig)
        changed=deepcopy(self.b)
        changed["meta"]["generation_id"]="other"
        with self.assertRaises(ValueError):
            remap_report(raw,self.case,self.part,self.a,changed,sig)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "OPENAI_API_KEY": ""})
    def test_prose_keeps_guard(self):
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.graph.nodes.n2_build_claims import n2_build_claims
        view=build_logical_view(self.a,self.b)
        state={"local_simulation":True,"logical_view":view,"task_id":self.case["task_id"]}
        state.update(n2_build_claims(state))
        state.update(n4_render(state))
        self.assertFalse(n5_verify(state)["blocking"])
        state["claims"][0]["claim_text"] += " instrument_fv"
        state["claims"][1]["claim_text"] += "{{mr:BAD.unknown}}"
        state.update(n4_render(state))
        rules={x["rule_id"] for x in n5_verify(state)["blocking"]}
        self.assertTrue({"N5_EN_FIELD_NAME","N4_PLACEHOLDER"}.issubset(rules))

    def test_end_to_end(self):
        import pypdfium2 as pdfium
        done=subprocess.run([sys.executable,"-B","-X","utf8",str(ROOT/"run_simulation.py")],
                            cwd=ROOT, capture_output=True,encoding="utf-8",timeout=120,
                            env={**os.environ,"PYTHONIOENCODING":"utf-8"})
        self.assertEqual(done.returncode,0,done.stdout+done.stderr)
        out=Path(done.stdout.splitlines()[0].split("  ",1)[1])
        def read(name):
            return json.loads((out/name).read_text(encoding="utf-8"))
        summary=read("summary.json")
        self.assertEqual(summary["chapters"],12)
        self.assertFalse(summary["release_override"])
        self.assertEqual(summary["guard"]["blocking"],0)
        self.assertEqual(summary["anchors"]["rate"],1)
        self.assertTrue(verify_package(read(summary["audit_package"])))
        self.assertEqual(digest_file(out/summary["pdf"]),summary["pdf_sha256"])
        for key in ("pdf","verify_sheet"):
            with pdfium.PdfDocument(out/summary[key]) as doc:
                self.assertGreaterEqual(len(doc),1)
        export=read("accounting.json")
        self.assertEqual(export["report_bundle_id"],summary["report_bundle"])
        self.assertEqual(export["derivatives_bundle_id"],summary["selected_bundle"])
        self.assertFalse(export["data_gaps"])
        relation=export["relations"][0]
        self.assertEqual(relation["measurement"]["reserve"],400000)
        self.assertEqual(relation["journals"][0]["status"],"reviewed")
        self.assertEqual(relation["effectiveness"]["conclusion"],"需再平衡")
        self.assertIn("40 吨",relation["document"]["markdown"])
        self.assertNotIn("40 CNY",relation["document"]["markdown"])


if __name__=="__main__":
    unittest.main()
