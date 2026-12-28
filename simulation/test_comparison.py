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
from orchestrator.backend.app.comparison import assemble, verify, report_view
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
        self.assertEqual((counts["chapters"],counts["figures"],counts["tables"]),(12,10,12))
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

    def test_model_prices_and_budget_ranges_reach_report(self):
        run = load(self.dir/"derivative-v3.json")["model_runs"][0]
        params, numbers = run["parameters"], run["numeric_fields"]
        review = self.result["pricing_assessment"]
        info = params["pricing_disclosure"]
        self.assertEqual(params["pricing_hash"],self.bundle["pricing_hash"])
        self.assertEqual(len(info["contracts"]),2)
        for q in info["contracts"]:
            mark = review["by_quote"][q["quote_id"]]
            self.assertEqual(q["selected"],mark["selected"])
            self.assertEqual(set(q["methods"]),set(mark["models"]))
            for model,m in mark["models"].items():
                item = numbers[q["prefix"]+model]
                self.assertEqual(float(item["value"]), m["net"])
                self.assertIn(q["quote_id"],item["source_ref"])
            self.assertEqual(float(numbers[q["prefix"]+"spread"]["value"]),mark["dispersion"]["spread"])
        self.assertNotIn("mark1_relative",numbers)
        self.assertEqual(len(info["groups"]),8)
        for t in info["groups"]:
            ref = review["comparisons"]["BASE"][t["name"]]
            self.assertEqual(float(numbers[t["prefix"]+"premium"]["value"]),ref["options"][self.cid]["premium"])
            self.assertEqual(t["switched"],ref["switched"])
        sections = load(self.dir/"checks.json")["sections"]
        for ch, label in (("S01","模型风险复核"),("S08","最终采用"),("S08","RMSE"),("S08","净价区间包含零")):
            self.assertTrue(any(p["section_id"]==ch and label in p["text"] for p in sections))
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(self.pdf) as pdf:
            text = "".join(page.get_textpage().get_text_bounded() for page in pdf)
        for name in ("Black","Bachelier","Heston","Merton","Bates","Schwartz","Dupire","4,622.78","306.37"):
            self.assertIn(name,text)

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
                if status=="NO_NEW_HEDGE":
                    calc = load(folder/"derivative-v3.json")["model_runs"][0]
                    self.assertEqual(calc["parameters"]["pricing_disclosure"]["contracts"],[])
                    self.assertNotIn("focus_premium_min",calc["numeric_fields"])
                    self.assertIn("没有新增衍生品合约",read(folder/"checks.json"))
                for file in ("simulation.sqlite","journal.json","accounting-input.json","report-for-accounting.json"):
                    self.assertFalse((folder/file).exists())

    def test_single_instrument_and_alternatives(self):
        for choice in ("premium","liquidity", self.summary["comparison_ids"][3]):
            case, b = assemble(self.source,self.result,choice)
            chosen = [p for p in b["proposals"] if p["candidate_id"] == b["selected_id"]]
            self.assertEqual(len(measurements(self.result,b["selected_id"],chosen)),1)

    def test_model_review_and_repricing_boundaries(self):
        result = self.result
        review = result["pricing_assessment"]
        self.assertEqual(review["market_validation"]["status"], "NO_INDEPENDENT_QUOTES")
        self.assertIsNone(review["market_validation"]["metrics"])
        self.assertEqual(sum(r["status"] == "COMPARED" for r in review["by_quote"].values()),20)
        t = review["comparisons"]["BASE"]
        for name, count in (("BLACK_SMILE",2),("HESTON",6),("MERTON",6),("BATES",6),
                            ("SCHWARTZ_SMITH",8),("DUPIRE",8)):
            self.assertEqual(len(t[name]["replaced"]),count)
            self.assertFalse(t[name]["unavailable"])
            self.assertFalse(t[name]["switched"])
            self.assertEqual(len(t[name]["out_of_scope"]),10-count)
            self.assertEqual(t[name]["eligible"],129-len(t[name]["removed"])+len(t[name]["added"]))
            self.assertIn(self.cid,t[name]["options"])
        self.assertEqual((t["OTC_COLLAR"]["changed"], t["OTC_COLLAR"]["eligible"]), (18,129))
        self.assertAlmostEqual(t["OTC_COLLAR"]["options"][self.cid]["premium"],242419.19,places=2)
        all_options = t["ALL_OPTIONS"]
        self.assertFalse(all_options["switched"])
        self.assertEqual((all_options["eligible"],len(all_options["removed"])),(127,2))
        self.assertEqual(all_options["status"],"REVIEW_REQUIRED")
        self.assertEqual(all_options["relative_changed"],40)
        self.assertEqual(all_options["barrier_check"]["eligible"],128)
        self.assertEqual(len(all_options["barrier_check"]["removed"]),1)
        for row in all_options["eligibility_changes"].values():
            self.assertEqual(row["alternative"]["issues"],["premium_budget_exceeded"])
            self.assertGreater(row["alternative"]["premium_se_bound_cny"],0)
        self.assertIn("共同可行",read(self.dir/"checks.json"))
        self.assertEqual(self.bundle["pricing_hash"], result["pricing_hash"])
        broken = deepcopy(result)
        broken["pricing_assessment"]["comparisons"]["BASE"]["ALL_OPTIONS"]["changed"] = 0
        with self.assertRaisesRegex(ValueError,"定价复核"):
            assemble(self.source,broken,self.cid)
        with self.assertRaisesRegex(ValueError,"定价复核"):
            report_view(self.case,self.bundle,broken,[(self.case["as_of"],0)],{})

    def test_dynamic_protection(self):
        evidence = self.result["dynamic_assessment"]
        profile = self.result["profiles"]["BASE"]
        self.assertEqual(set(evidence["screen"]),set(profile["ranking"]))
        self.assertEqual(set(evidence["plans"]),set(profile["comparison_ids"]))
        self.assertEqual(self.bundle["dynamic_hash"],self.result["dynamic_hash"])
        for key,windows in evidence["plans"].items():
            self.assertEqual(set(windows),set(profile["residual_tonnes"]))
            for end,w in windows.items():
                self.assertEqual(len(w["points"]),25)
                self.assertEqual(w["before"],profile["residual_tonnes"][end])
                self.assertEqual(w["points"][12],w["current"])
                self.assertEqual(w["checkpoint"]["date"],evidence["plans"]["BASELINE"][end]["checkpoint"]["date"])
                self.assertEqual(w["checkpoint"]["before"],evidence["plans"]["BASELINE"][end]["checkpoint"]["before"])
                legs = [l for l in profile["comparison_contracts"][key]["legs"] if l["expiry"]==end]
                for g in ("delta","gamma","vega"):
                    values = [l["greeks"][g]["position"] for l in legs]
                    if None not in values:
                        self.assertAlmostEqual(w["current"][g],sum(values))
                for point in w["points"]:
                    if point["delta"] is not None:
                        self.assertAlmostEqual(point["net"],w["before"]+point["delta"])
        near,far = sorted(evidence["plans"][self.cid].values(),key=lambda w:w["checkpoint"]["date"])
        self.assertAlmostEqual(near["checkpoint"]["before"],50*10/14)
        self.assertAlmostEqual(far["checkpoint"]["before"],-70+5+20*18/23)
        self.assertIn("barrier_hit",near["checkpoint"]["points"][0]["observation"])
        self.assertTrue(near["reversals"])
        self.assertIn("分期保护复核",read(self.dir/"checks.json"))
        broken = deepcopy(self.result)
        broken["dynamic_assessment"]["plans"].pop(self.cid)
        with self.assertRaisesRegex(ValueError,"分期敏感性"):
            assemble(self.source,broken,self.cid)
        with self.assertRaisesRegex(ValueError,"分期敏感性"):
            report_view(self.case,self.bundle,broken,[(self.case["as_of"],0)],{})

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
