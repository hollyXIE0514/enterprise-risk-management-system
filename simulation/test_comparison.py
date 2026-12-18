"""Offline comparison integration, including failures before ledger creation."""
from copy import deepcopy
from decimal import Decimal
import json
import os
from unittest.mock import patch
from pathlib import Path
import subprocess
import sys
import unittest

from .prepare import ROOT, CASE_PATH, digest_file, read
from .settlement import package
from orchestrator.backend.app.comparison import assemble, verify
from orchestrator.backend.app.v1_bridge import bridge

sys.path.extend(str(ROOT / folder) for folder in ("derivative", "riskcase/riskcase-app", "derivreport"))
from backend.app.derivative.simulation_settlement import measurements
from frontend.serve import Simulation
from deriv_report.adapters.upstream_v3 import _vm


def load(path):
    return json.loads(read(path))


def run(*args):
    child = subprocess.run([sys.executable, "-B", "-X", "utf8", "run_simulation.py", "--comparison", *args],
                           cwd=ROOT, capture_output=True, encoding="utf-8", timeout=300)
    if child.returncode:
        raise AssertionError(child.stdout[-500:] + child.stderr[-900:])
    return Path(child.stdout.splitlines()[0].split("  ", 1)[1])


class PortfolioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = run("--select", "protection")
        cls.source = load(CASE_PATH)
        cls.result = load(cls.dir/"calculation.json")
        cls.case = load(cls.dir/"case-v1.json")
        cls.bundle = load(cls.dir/"comparison-bundle.json")
        cls.cid = cls.bundle["selected_id"]
        cls.report = load(cls.dir/"comparison-report.json")
        cls.summary = load(cls.dir/"summary.json")
        cls.pdf = cls.dir/cls.summary["pdf"]
        cls.chosen = [p for p in cls.bundle["proposals"] if p["candidate_id"] == cls.cid]

    def test_report(self):
        s = self.summary
        self.assertEqual((s["candidates"], s["eligible"], s["chapters"]), (361, 129, 12))
        self.assertTrue(s["guard"]["ok"])
        self.assertFalse(s["release_override"])
        self.assertEqual(s["anchors"]["valid"], s["anchors"]["total"])
        self.assertGreater(s["anchors"]["total"], 0)
        self.assertEqual(digest_file(self.pdf), s["pdf_sha256"])
        self.assertEqual(s["riskcase"]["source_id"], self.source["bundle_id"])
        v3 = load(self.dir/"derivative-v3.json")
        self.assertEqual(len(v3["model_runs"]), 8)
        self.assertEqual(v3["model_runs"][0]["parameters"]["narrative_version"], "research-v3")
        paragraphs = load(self.dir/"checks.json")["sections"]
        counts = load(self.dir/"verification-final.json")["counts"]
        self.assertEqual((counts["chapters"],counts["figures"],counts["tables"]),(12,10,10))
        self.assertGreaterEqual(counts["paragraphs"],110)
        self.assertEqual(len({p["subsection"] for p in paragraphs if p["subsection"]}),33)
        self.assertEqual(len(v3["instrument"]["legs"]),3)
        self.assertEqual(len(v3["model_runs"][0]["parameters"]["peers"]),5)
        self.assertIn("repeat_tail_shortfall",v3["model_runs"][0]["numeric_fields"])
        self.assertNotIn("无量纲", "".join(p["text"] for p in paragraphs))
        for chapter in range(1, 13):
            self.assertGreaterEqual(sum(p["section_id"]==f"S{chapter:02}" for p in paragraphs), 2)
        self.assertTrue(any("资金峰值出现在" in p["text"] for p in paragraphs))
        self.assertTrue(all(r["date"] <= s["model_as_of"] for r in v3["market_snapshot"]["price_series"]))
        self.assertEqual(_vm(dict(value="0.00")).value.as_tuple().exponent, -2)

    def test_case_reference(self):
        from deriv_report.quality.anchors import anchor_valid_in_catalog
        catalog = {"case":{"CR-603906.SH":["industry"]}}
        self.assertTrue(anchor_valid_in_catalog("case:CR-603906.SH",catalog))
        self.assertFalse(anchor_valid_in_catalog("case:CR-603906.SZ",catalog))

    def test_edit_research_copy(self):
        from deriv_report.adapters.upstream_v3 import build_logical_view
        from deriv_report.graph.nodes.n2_build_claims import n2_build_claims
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.graph.nodes.n7b_apply_edit import n7b_apply_edit
        a, b = load(self.dir/"case-v3.json"),load(self.dir/"derivative-v3.json")
        state = dict(local_simulation=True,workspace_copy=True,report_type="SYNTHETIC_MULTIBATCH",
                     task_id="REVIEW-"+self.dir.name+"-v3", logical_view=build_logical_view(a,b))
        state.update(n2_build_claims(state))
        state.update(n4_render(state))
        blocks = deepcopy(state["doc_model"]["blocks"])
        para = next(b for b in blocks if b.get("section_id")=="S07.2")
        para["segments"][0]["v"] = "复核时请确认具体观察日期。" + para["segments"][0]["v"]
        state.update(edit_payload={"blocks":blocks})
        saved = n7b_apply_edit(state)
        self.assertTrue(saved["edit_ok"],saved.get("edit_report"))
        self.assertIn("复核时请确认具体观察日期",str(saved["doc_model"]))
        self.assertNotIn("复核时请确认具体观察日期",str(state["doc_model"]))
        state["edit_payload"]["base_revision"]="stale"
        self.assertFalse(n7b_apply_edit(state)["edit_ok"])

    def test_research_drafting(self):
        from deriv_report.adapters.upstream_v3 import build_logical_view
        from deriv_report.claims import builder
        from deriv_report.graph.nodes.n1_plan_structure import n1_plan_structure
        from deriv_report.graph.nodes.n2_build_claims import n2_build_claims
        from deriv_report.graph.nodes.n3_debate import n3_debate
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.report_spec import SECTION_TITLE
        a, b = load(self.dir/"case-v3.json"),load(self.dir/"derivative-v3.json")
        state = dict(local_simulation=True,workspace_copy=True,report_type="SYNTHETIC_MULTIBATCH",
                     task_id="REVIEW-"+self.dir.name+"-ai", logical_view=build_logical_view(a,b))
        state.update(n1_plan_structure(state))
        guide = state["writing_guide"]
        self.assertIn("买入看跌",guide["structure_note"])
        self.assertNotIn("149740",str(guide))
        with patch.dict(os.environ,WORKBENCH_RESEARCH_KEY=""):
            self.assertFalse(n2_build_claims(state)["llm_used"])
            state.update(research_ai=True)
            with self.assertRaises(RuntimeError):
                n2_build_claims(state)
        calls = []
        def fake(_client, prompt, retries, **args):
            chapter = args["chapter"]
            calls.append((chapter,prompt))
            return [dict(section_id=chapter,claim_id="CLAIM-0001",role="body",subsection=title,
                         claim_type="MODEL_INTERPRETATION",criticality="BLOCKING",
                         claim_text="销售端存在价格下行风险，定价前应核对数量{{mr:CALC-MULTI.near}}。",
                         anchor_refs=["CALC-MULTI.near"])
                    for sid,title in SECTION_TITLE.items() if sid.startswith(chapter+".")]
        with patch.dict(os.environ,WORKBENCH_RESEARCH_KEY="test-only",REPLAY_MODE=""), \
             patch.object(builder,"ChatDeepSeek"), patch.object(builder,"get_db") as database, \
             patch.object(builder,"_call_llm",side_effect=fake), \
             patch.object(builder.settings,"MAX_TOKENS_PER_TASK",0):
            database.return_value.__getitem__.return_value.find_one.return_value = None
            state.update(n2_build_claims(state))
            self.assertTrue(state["llm_used"])
            self.assertEqual(len(calls),12)
            from deriv_report.claims.research_ai import chapter_complete
            seventh = [c for c in state["claims"] if c.get("research_ai") and c["section_id"]=="S07"]
            self.assertTrue(chapter_complete("S07",seventh))
            self.assertFalse(chapter_complete("S07",seventh[:-1]))
            self.assertEqual(sum(c.get("research_ai",False) for c in state["claims"]),33)
            with patch("deriv_report.graph.nodes.n3_debate.debate_with_llm",return_value=None) as debate, \
                 patch("deriv_report.store.traces.save_node_trace"):
                result = n3_debate(dict(state,debate_enabled=True))
                self.assertEqual(result["debate_summary"]["engine"],"fallback")
                self.assertTrue(all(c["research_ai"] for c in debate.call_args.args[0]))
            state.update(review_targets=["S07"],review_feedback="解释障碍触发，不能写入 123456")
            state.update(n2_build_claims(state))
            self.assertEqual(len(calls),13)
            self.assertEqual(calls[-1][0],"S07")
            self.assertIn("解释障碍触发",calls[-1][1])
            self.assertNotIn("123456",calls[-1][1])
            self.assertEqual(sum(c["claim_type"]=="DISCLAIMER" for c in state["claims"]),1)
            doc = n4_render(state)["doc_model"]
            self.assertEqual(sum(b["origin"]=="ai" and b["type"]=="paragraph" for b in doc["blocks"]),33)
            with patch("deriv_report.graph.nodes.n2_build_claims.build_claims_with_llm",return_value=[]):
                with self.assertRaises(ValueError):
                    n2_build_claims(state)

    def test_designation_and_replay(self):
        payload = load(self.dir/"accounting-input.json")
        d = payload["derivatives"]
        verify(d)
        verify(payload["case"])
        self.assertEqual(d["parent_bundle_id"], self.bundle["bundle_id"])
        self.assertEqual(payload["report"]["source_report"], self.report)
        self.assertNotEqual(d["generation_id"], self.case["generation_id"])
        self.assertEqual({p["candidate_id"] for p in d["proposals"]}, {self.cid})
        rows = self.summary["accounting"]["relations"]
        self.assertEqual([(r["tonnes"],r["legs"]) for r in rows], [(50,1),(22,2)])
        self.assertEqual([r["conclusion"] for r in rows], ["有效","需再平衡"])
        self.assertTrue(all(r["journal"] == "reviewed" and Decimal(r["balanced_cny"]) > 0 for r in rows))
        self.assertNotEqual(rows[0]["measurement"]["hedgedPV"], -rows[0]["measurement"]["instrumentFV"])
        self.assertEqual(len(load(self.dir/"journal.json")["relations"]), 2)

    def test_report_only_and_baseline(self):
        for flags, status in [((), "NOT_SELECTED"), (("--select","BASELINE"), "NO_NEW_HEDGE")]:
            with self.subTest(status=status):
                folder = run("--no-garch", *flags)
                s = load(folder/"summary.json")
                self.assertEqual(s["accounting"]["status"], status)
                self.assertEqual(s["model_status"], "DISABLED")
                self.assertEqual(s["comparison_ids"], self.summary["comparison_ids"])
                self.assertTrue((folder/s["pdf"]).is_file())
                for file in ("simulation.sqlite","journal.json","accounting-input.json","report-for-accounting.json"):
                    self.assertFalse((folder/file).exists())

    def test_single_instrument_and_alternatives(self):
        for choice in ("premium","liquidity", self.summary["comparison_ids"][3]):
            case, b = assemble(self.source,self.result,choice)
            chosen = [p for p in b["proposals"] if p["candidate_id"] == b["selected_id"]]
            self.assertEqual(len(measurements(self.result,b["selected_id"],chosen)),1)

    def test_selection_and_legacy_guard(self):
        with self.assertRaises(ValueError):
            assemble(self.source,self.result,"UNKNOWN")
        with self.assertRaises(ValueError):
            bridge(self.case,self.bundle,None)
        with self.assertRaises(ValueError):
            package(self.case,self.bundle,dict(self.report,selected_id="BASELINE"),self.result,self.pdf)

    def test_budget_direction_and_hash(self):
        for target in ("budget","direction","hash"):
            r = deepcopy(self.result)
            candidate = r["profiles"]["BASE"]["candidates"][self.cid]
            if target == "budget":
                candidate["net_paid_premium_budget_cny"] = r["evaluation_protocol"]["premium_budget_cny"]+1
            elif target == "direction":
                candidate["legs"][0]["direction"] *= -1
            else:
                r["inputs"]["as_of"] = "2026-06-23"
            with self.subTest(target=target), self.assertRaises(ValueError):
                assemble(self.source,r,self.cid)

    def test_reject_altered_replay_and_terms(self):
        for target in ("cash","mark","missing"):
            r, chosen = deepcopy(self.result), deepcopy(self.chosen)
            replay = r["profiles"]["BASE"]["replays"][self.cid]
            if target == "cash":
                replay["settlements"][0]["gross_pnl_cny"] += 1
            elif target == "mark":
                chosen[1]["components"][1]["model_value_per_tonne"] += 1
            else:
                replay["status"] = "MISSING_MARKET_DATES"
            with self.subTest(target=target), self.assertRaises(ValueError):
                measurements(r,self.cid,chosen)

    def test_reject_stale_web_request(self):
        app = Simulation()
        app.latest = dict(id="new", status="complete", result=dict(options=[dict(id=self.cid)]))
        for run_id, choice in [("old",self.cid), ("new","other")]:
            with self.assertRaises(ValueError):
                app.export(dict(id=run_id, selected_id=choice))
        self.assertIsNone(app.artifact({"token":["invalid"],"name":["../case-v1.json"]}))
