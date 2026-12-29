"""PR #2 四项评审问题回归测试（R-01 ~ R-04）。使用隔离仿真与本地夹具，不调用外部模型。"""
from __future__ import annotations

import copy
import json
import os
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from .prepare import ROOT, read


def load(path):
    return json.loads(read(path))


def run(*args, env=None):
    child = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "run_simulation.py", "--comparison", *args],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=300,
        env={**os.environ, **(env or {})},
    )
    if child.returncode:
        raise AssertionError(child.stdout[-800:] + child.stderr[-1200:])
    return Path(child.stdout.splitlines()[0].split("  ", 1)[1])


class LiteRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = run("--report-edition", "lite", "--select", "protection")
        cls.case_v3 = load(cls.dir / "case-v3.json")
        cls.deriv_v3 = load(cls.dir / "derivative-v3.json")
        sys.path.insert(0, str(ROOT / "derivreport"))
        from deriv_report.adapters.upstream_v3 import build_logical_view

        cls.view = build_logical_view(cls.case_v3, cls.deriv_v3)

    def _variants(self):
        from deriv_report.adapters.upstream_v3 import build_logical_view

        return build_logical_view(self.case_v3, self.deriv_v3)

    # ------------------------------------------------------------------
    # R-01 合约事实与发布前一致性
    # ------------------------------------------------------------------
    def _dual_buy_view(self):
        view = self._variants()
        params = view.pricing_result.parameters
        params["periods"][0]["names"] = ["防跌美式看跌"]
        params["periods"][1]["names"] = ["防涨美式看涨"]
        row = next(r for r in params["rows"] if r["id"] == params["focus"])
        row["parts"] = [
            {"name": "防跌美式看跌", "quantity": "plan0_qty0", "period": "2026-07-10"},
            {"name": "防涨美式看涨", "quantity": "plan0_qty1", "period": "2026-08-12"},
        ]
        row["label"] = "防跌美式看跌与防涨美式看涨"
        params["contracts"] = [
            dict(params["contracts"][0], name="买入看跌", product="防跌美式看跌", barrier=None),
            dict(params["contracts"][1], name="买入看涨", product="防涨美式看涨", barrier=None),
        ]
        view.contract_terms.legs = view.contract_terms.legs[:2]
        view.contract_terms.legs[0].notional = view.contract_terms.legs[0].notional.model_copy(
            update={"value": Decimal("12")})
        view.contract_terms.legs[0].exercise_style = "AMERICAN"
        view.contract_terms.legs[1].notional = view.contract_terms.legs[1].notional.model_copy(
            update={"value": Decimal("11")})
        view.contract_terms.legs[1].exercise_style = "AMERICAN"
        nf = view.pricing_result.numeric_fields
        nf["plan0_qty0"] = nf["plan0_qty0"].model_copy(update={"value": Decimal("12")})
        nf["plan0_qty1"] = nf["plan0_qty1"].model_copy(update={"value": Decimal("11")})
        return view

    def test_r01_dual_buy_no_collar_sell_or_barrier(self):
        from deriv_report.claims import lite
        from deriv_report.lite_facts import build_plan_facts, contract_mismatches_claims, contract_mismatches_doc
        from deriv_report.render.placeholders import PlaceholderResolver

        view = self._dual_buy_view()
        facts = build_plan_facts(view)
        self.assertFalse(facts.has_collar)
        self.assertFalse(facts.has_sell_leg)
        self.assertFalse(facts.has_barrier)
        self.assertEqual(facts.role_keys(), {"BUY_PUT", "BUY_CALL"})
        claims = lite.claims(view)
        main_text = "\n".join(
            c["claim_text"] for c in claims
            if str(c.get("section", ""))[:3] in {"S01", "S05", "S06", "S07"}
        )
        for word in ("领口", "卖出腿", "卖出期权", "卖出收入", "障碍", "敲入"):
            self.assertNotIn(word, main_text)
        self.assertEqual(contract_mismatches_claims(view, claims), [])
        resolver = PlaceholderResolver(view)
        for claim in claims:
            resolver.resolve(claim["claim_text"])
        # 模拟模型补写或人工改写把双买写成远端领口、卖出腿与障碍看跌 -> 发布前阻断
        bad = [{
            "claim_id": "CLAIM-9999", "section": "S05.1",
            "claim_text": "主推方案远端为防涨领口，写入卖出腿收入，并对近端安排障碍看跌。",
        }]
        mismatches = contract_mismatches_claims(view, bad)
        dimensions = {m["dimension"] for m in mismatches}
        self.assertTrue({"结构/期间", "方向/结构", "产品/期间"} <= dimensions, mismatches)
        doc = SimpleNamespace(blocks=[SimpleNamespace(
            type="paragraph", block_id="B9999", section_id="S05.1",
            segments=[SimpleNamespace(v=bad[0]["claim_text"])],
        )])
        self.assertTrue(contract_mismatches_doc(view, doc))

    def test_r01_publish_gate_blocks_wrong_contract_claim(self):
        from deriv_report.claims import lite
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.graph.nodes.n8_publish import n8_publish

        view = self._dual_buy_view()
        claims = lite.claims(view)
        for idx, claim in enumerate(claims, start=1):
            claim["claim_id"] = f"CLAIM-{idx:04d}"
        state = {
            "task_id": "SYN-LITE-MISMATCH", "report_type": "SYNTHETIC_MULTIBATCH",
            "report_edition": "lite", "local_simulation": True, "workspace_copy": True,
            "logical_view": view.model_dump_json(), "claims": claims,
            "sections": [], "input_refs": {}, "run_id": view.pricing_result.run_id,
            "report_date": view.market_snapshot.as_of.isoformat(),
        }
        state.update(n4_render(state))
        blocks = state["doc_model"]["blocks"]
        idx = next(i for i, bl in enumerate(blocks) if bl["type"] == "paragraph")
        seg = dict(blocks[idx]["segments"][0])
        seg["v"] = "主推方案远端为防涨领口，并写入卖出腿收入。"
        blocks[idx]["segments"] = [seg]
        result = n8_publish(state)
        self.assertTrue(result.get("publish_blocked"), result)
        self.assertFalse(result.get("output_paths"))

    # ------------------------------------------------------------------
    # R-02 单期/基准/仅比较与缺失校验
    # ------------------------------------------------------------------
    def _focused_view(self, kind: str):
        view = self._variants()
        params = view.pricing_result.parameters
        rows = params["rows"]
        if kind == "premium":
            row = next(r for r in rows if r["id"].endswith(":FUTURE:1:11"))
            params["focus"] = params["selected"] = row["id"]
            params["periods"][1]["names"] = ["防涨期货"]
            params["contracts"] = [{
                "prefix": "leg0_", "name": "买入期货", "product": "防涨期货",
                "period": "far", "expiry": "2026-08-12", "barrier": None,
            }]
            leg = view.contract_terms.legs[1].model_copy(deep=True)
            leg.side, leg.option_type, leg.exercise_style = "BUY", "FUTURE", None
            leg.notional = leg.notional.model_copy(update={"value": Decimal("11")})
            view.contract_terms.legs = [leg]
        elif kind == "liquidity":
            row = next(r for r in rows if "ASIAN_PUT" in r["id"])
            params["focus"] = params["selected"] = row["id"]
            params["periods"][0]["names"] = ["防跌亚式看跌"]
            params["contracts"] = [{
                "prefix": "leg0_", "name": "买入看跌", "product": "防跌亚式看跌",
                "period": "near", "expiry": "2026-07-10", "barrier": None,
            }]
            leg = view.contract_terms.legs[0].model_copy(deep=True)
            leg.side, leg.option_type = "BUY", "PUT"
            leg.notional = leg.notional.model_copy(update={"value": Decimal("12")})
            view.contract_terms.legs = [leg]
        elif kind == "baseline":
            row = next(r for r in rows if r["id"] == "BASELINE")
            params["focus"] = params["selected"] = row["id"]
            params["contracts"] = []
            view.contract_terms.legs = []
        elif kind == "compare":
            params["selected"] = None
        else:
            raise AssertionError(kind)
        return view

    def test_r02_single_period_baseline_and_compare_only_generate(self):
        from deriv_report.claims import lite
        from deriv_report.lite_facts import build_plan_facts, contract_mismatches_claims
        from deriv_report.lite_metrics import build_lite_numeric
        from deriv_report.render.placeholders import PlaceholderResolver

        expected = {
            "premium": ("far", "11"),
            "liquidity": ("near", "12"),
            "baseline": (None, "0"),
            "compare": ("far", "22"),
        }
        for kind, (period, qty) in expected.items():
            with self.subTest(kind=kind):
                view = self._focused_view(kind)
                facts = build_plan_facts(view)
                lift = build_lite_numeric(view)
                self.assertTrue(lift, kind)
                if kind == "premium":
                    self.assertEqual(lift["far_covered"].value, Decimal("11"))
                    self.assertNotIn("near_covered", lift)
                elif kind == "liquidity":
                    self.assertEqual(lift["near_covered"].value, Decimal("12"))
                    self.assertNotIn("far_covered", lift)
                elif kind == "baseline":
                    self.assertTrue(facts.is_baseline)
                    self.assertNotIn("near_covered", lift)
                    self.assertNotIn("far_covered", lift)
                    self.assertEqual(lift["covered_quantity"].value, Decimal("0"))
                else:
                    self.assertTrue(facts.is_compare_only)
                if period:
                    self.assertEqual(lift[f"{period}_covered"].value, Decimal(qty))
                claims = lite.claims(view)
                if kind == "compare":
                    self.assertIn("尚未指定主推方案", "".join(c["claim_text"] for c in claims))
                resolver = PlaceholderResolver(view)
                for claim in claims:
                    resolver.resolve(claim["claim_text"])
                self.assertEqual(contract_mismatches_claims(view, claims), [], kind)

    def test_r02_missing_part_quantity_still_blocks(self):
        from deriv_report.lite_facts import build_plan_facts

        view = self._variants()
        del view.pricing_result.numeric_fields["plan0_qty1"]
        with self.assertRaisesRegex(ValueError, "缺少数量字段"):
            build_plan_facts(view)

    # ------------------------------------------------------------------
    # R-03 归档版本与复核策略
    # ------------------------------------------------------------------
    def test_r03_archive_edition_resolution_and_review_modes(self):
        from workbench.archive import resolve_archive_edition
        from workbench import reports
        from deriv_report.report_spec import LITE_SPEC, REPORT_SPEC

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "result-v3.json").write_text(json.dumps(
                {"chapters": [{"chapter_id": ch.chapter_id} for ch in LITE_SPEC]},
                ensure_ascii=False), encoding="utf-8")
            self.assertEqual(resolve_archive_edition(folder, {}), "lite")
            self.assertEqual(resolve_archive_edition(folder, {"report_edition": "lite"}), "lite")
            with self.assertRaisesRegex(ValueError, "冲突"):
                resolve_archive_edition(folder, {"report_edition": "detailed"})
            (folder / "result-v3.json").write_text(json.dumps(
                {"chapters": [{"chapter_id": ch.chapter_id} for ch in REPORT_SPEC]},
                ensure_ascii=False), encoding="utf-8")
            self.assertEqual(resolve_archive_edition(folder, {}), "detailed")

        params = self.deriv_v3["model_runs"][0]["parameters"]
        self.assertEqual(reports.review_task_name("20260101-000000-000000", params, "lite", False),
                         "REVIEW-20260101-000000-000000-v3-lite")
        self.assertEqual(reports.review_task_name("20260101-000000-000000", params, "lite", True),
                         "REVIEW-20260101-000000-000000-lite-ai")
        self.assertEqual(reports.review_task_name("20260101-000000-000000", params, "detailed", False),
                         "REVIEW-20260101-000000-000000-v3")
        offline_summary = {"run_mode": "offline"}
        with patch.dict(os.environ, WORKBENCH_MAIN_CHAIN_AI="1", DEEPSEEK_API_KEY="fixture"):
            self.assertEqual(reports.review_policy(offline_summary, False), (False, "offline"))
            self.assertEqual(reports.review_policy(offline_summary, True), (True, "research-ai"))
            self.assertEqual(reports.review_policy({"run_mode": "online"}, False), (True, reports.WRITER))

    # ------------------------------------------------------------------
    # R-04 离线零模型调用
    # ------------------------------------------------------------------
    def test_r04_offline_generation_has_zero_model_calls_with_fake_keys(self):
        import importlib

        from deriv_report.claims import lite_ai, research_ai
        from deriv_report.graph.state import model_calls_allowed
        from worker.main import _as_bool

        self.assertFalse(_as_bool("False"))
        self.assertFalse(_as_bool("0"))
        self.assertTrue(_as_bool("True"))
        self.assertTrue(_as_bool(True))

        n2_module = importlib.import_module("deriv_report.graph.nodes.n2_build_claims")
        n3_module = importlib.import_module("deriv_report.graph.nodes.n3_debate")
        n5_module = importlib.import_module("deriv_report.graph.nodes.n5_verify")

        state = {
            "task_id": "SYN-LITE-OFFLINE", "report_type": "SYNTHETIC_MULTIBATCH",
            "report_edition": "lite", "local_simulation": True, "workspace_copy": True,
            "online_mode": False, "model_writing": True,
            "logical_view": self.view.model_dump_json(),
        }
        with patch.dict(os.environ, DEEPSEEK_API_KEY="fixture-only", WORKBENCH_MODEL_KEY="fixture-only",
                        WORKBENCH_MAIN_CHAIN_AI="1", WORKBENCH_RESEARCH_KEY="fixture-only"):
            self.assertFalse(model_calls_allowed(state))
            self.assertEqual(lite_ai.writing_key(state), "")
            self.assertEqual(research_ai.writing_key(state), "")
            with patch.object(lite_ai, "enhance", side_effect=AssertionError("离线不应调用精炼版写作")), \
                 patch.object(n2_module, "build_claims_with_llm", side_effect=AssertionError("离线不应调用通用写作")):
                patch_out = n2_module.n2_build_claims(state)
                self.assertFalse(patch_out["llm_used"])
            from deriv_report.claims import lite as lite_claims

            claims = lite_claims.claims(self.view)
            for idx, claim in enumerate(claims, start=1):
                claim["claim_id"] = f"CLAIM-{idx:04d}"
            state["claims"] = claims
            state["debate_enabled"] = True
            with patch.object(n3_module, "debate_with_llm", side_effect=AssertionError("离线不应调用模型辩论")):
                debated = n3_module.n3_debate(state)
                self.assertNotIn("llm_calls", debated)
            with patch.object(n5_module, "verify_claims", side_effect=AssertionError("离线不应调用语义核验模型")):
                state.update({"sections": [], "blocking": [], "verification_records": []})
                verified = n5_module.n5_verify(state)
                self.assertEqual(verified["semantic"]["total"], 0)

    def test_r04_offline_cli_ignores_fake_key_defaults(self):
        target = run("--report-edition", "lite", "--select", "protection",
                     env={"DEEPSEEK_API_KEY": "fixture-only", "WORKBENCH_MAIN_CHAIN_AI": "1",
                          "DEEPSEEK_BASE_URL": "http://127.0.0.1:9"})
        summary = load(target / "summary.json")
        self.assertEqual(summary.get("run_mode"), "offline")
        self.assertFalse(summary.get("online"))
        self.assertEqual(summary.get("report_edition"), "lite")

    # ------------------------------------------------------------------
    # 第二轮复审：推荐归属、备选对照、方向区分与披露
    # ------------------------------------------------------------------
    def _assert_claims_ok(self, view):
        from deriv_report.claims import lite
        from deriv_report.lite_facts import contract_mismatches_claims
        from deriv_report.render.placeholders import PlaceholderResolver

        claims = lite.claims(view)
        resolver = PlaceholderResolver(view)
        for claim in claims:
            resolver.resolve(claim["claim_text"])
        self.assertEqual(contract_mismatches_claims(view, claims), [])
        return claims

    def test_r05_recommendation_selection_and_dominated_review(self):
        view = self._variants()
        params = view.pricing_result.parameters
        nf = view.pricing_result.numeric_fields
        focus_id = params["focus"]
        alt_id = next(r["id"] for r in params["rows"] if r["id"].endswith(":FUTURE:1:11"))
        params["recommendation"] = {
            "primary_id": focus_id, "alternative_id": alt_id,
            "dominated": True, "ai_stronger": 5,
        }
        alt_row = next(r for r in params["rows"] if r["id"] == alt_id)
        nf[alt_row["prefix"] + "worst"] = nf[alt_row["prefix"] + "worst"].model_copy(
            update={"value": Decimal("300000")})
        claims = self._assert_claims_ok(view)
        text = "\n".join(c["claim_text"] for c in claims)
        self.assertIn("另有{{mr:LITE-001.stronger_candidates}}可行方案", text)
        from deriv_report.render.placeholders import PlaceholderResolver
        resolver = PlaceholderResolver(view)
        resolved = "\n".join(resolver.resolve(c["claim_text"]) for c in claims)
        self.assertIn("另有5 个可行方案", resolved)
        self.assertNotIn("个个", resolved)
        self.assertIn("来源：模型指定备选", text)
        self.assertNotIn("更为均衡", text)

        manual = self._focused_view("liquidity")
        mp = manual.pricing_result.parameters
        primary_id = next(r["id"] for r in mp["rows"] if "BARRIER_PUT" in r["id"])
        alternative_id = next(r["id"] for r in mp["rows"] if "AMERICAN_CALL" in r["id"])
        mp["recommendation"] = {
            "primary": primary_id, "alternative": alternative_id,
            "dominated": True, "ai_stronger": 5,
        }
        manual_claims = self._assert_claims_ok(manual)
        manual_text = "\n".join(c["claim_text"] for c in manual_claims)
        self.assertIn("当前展示为人工指定方案", manual_text)
        self.assertIn("模型风险提示归属模型首选", manual_text)
        self.assertIn("来源：模型指定备选", manual_text)

    # ------------------------------------------------------------------
    # 第四轮复审：基准不套模型首选结论、复合句期货方向、重复单位
    # ------------------------------------------------------------------
    def test_r10_baseline_not_model_primary(self):
        from decimal import Decimal
        view = self._focused_view("baseline")
        p = view.pricing_result.parameters
        fields = view.pricing_result.numeric_fields
        primary = next(r["id"] for r in p["rows"] if "BARRIER_PUT" in r["id"])
        p["recommendation"] = {"primary": primary, "dominated": True}
        fields["ai_stronger"] = fields["pricing_groups"].model_copy(
            update={"value": Decimal("5")})
        for claim in self._assert_claims_ok(view):
            text = claim["claim_text"]
            if "stronger_candidates" in text:
                self.assertIn("模型首选", text)
                self.assertNotIn("均不劣于当前方案", text)

    def test_r10_nested_futures_direction(self):
        from deriv_report.lite_facts import contract_mismatches_claims
        view = self._focused_view("premium")
        for phrase, reject in [
            ("主推方案远端为卖出期货。", True),
            ("主推方案远端持有卖出期货头寸。", True),
            ("主推方案远端持有买入期货头寸。", False),
            ("主推方案远端为防涨期货。", False),
        ]:
            with self.subTest(phrase=phrase):
                rows = [{"claim_id": "CLAIM-9010", "section": "S05.1",
                         "claim_text": phrase}]
                self.assertEqual(bool(contract_mismatches_claims(view, rows)), reject)

    def test_r06_alternative_comparison_reversal_and_baseline_only(self):
        view = self._focused_view("liquidity")
        params = view.pricing_result.parameters
        nf = view.pricing_result.numeric_fields
        protection_id = next(r["id"] for r in params["rows"] if "BARRIER_PUT" in r["id"])
        call_id = next(r["id"] for r in params["rows"] if "AMERICAN_CALL" in r["id"])
        params["recommendation"] = {
            "primary": protection_id, "alternative": protection_id,
            "dominated": False, "ai_stronger": 0,
        }
        # 对照方案覆盖两期且最差经营贡献更好；当前展示方案仅覆盖近端
        params["recommendation"]["alternative"] = protection_id
        params["recommendation"]["primary"] = call_id
        protection = next(r for r in params["rows"] if r["id"] == protection_id)
        nf[protection["prefix"] + "worst"] = nf[protection["prefix"] + "worst"].model_copy(
            update={"value": Decimal("500000")})
        claims = self._assert_claims_ok(view)
        text = "\n".join(c["claim_text"] for c in claims if c["section"].startswith("S08"))
        self.assertIn("覆盖近端、远端，多于", text)
        self.assertIn("最差经营贡献以对照方案占优", text)
        self.assertNotIn("两期敞口未同时纳入管理", text)
        self.assertNotIn("弱于主推", text)

        base_view = self._variants()
        bp = base_view.pricing_result.parameters
        base_row = next(r for r in bp["rows"] if r["id"] == "BASELINE")
        bp["rows"] = [base_row]
        bp["focus"] = bp["selected"] = "BASELINE"
        bp["contracts"] = []
        base_view.contract_terms.legs = []
        base_claims = self._assert_claims_ok(base_view)
        base_text = "\n".join(c["claim_text"] for c in base_claims)
        self.assertIn("没有其他可行备选", base_text)
        self.assertIn("不列示相对基准、期货或备选的节省额比较", base_text)
        from deriv_report.claims.lite import _info
        from deriv_report.render.lite import _alt_table, _savings_table
        info = _info(base_view)
        saving = _savings_table(base_view, "B-SAVE", "CLAIM-1", info)
        self.assertIn("本轮仅基准可行", saving.rows[0].cells["base"][0].v)
        alt_tbl = _alt_table(base_view, "B-ALT", "CLAIM-2", info)
        self.assertIn("无其他可行备选", alt_tbl.rows[0].cells["alt"][0].v)

    def test_r07_direction_specific_protection_and_disclosures(self):
        view = self._focused_view("liquidity")
        claims = self._assert_claims_ok(view)
        s07 = "\n".join(c["claim_text"] for c in claims if c["section"].startswith("S07"))
        self.assertNotIn("封顶", s07)
        self.assertIn("不提供采购成本上限", s07)
        self.assertIn("销售回款下行保护", s07)

        disclosed = self._variants()
        params = disclosed.pricing_result.parameters
        nf = disclosed.pricing_result.numeric_fields
        params["pricing_disclosure"] = {"groups": [{"id": "g1", "switched": True}], "market_status": "OK"}
        params["pricing_check"] = {
            "switched": True, "affected": True, "feasible": False,
            "barrier_integral": True, "grid_precision": "INSUFFICIENT",
            "direction_reversal": True,
        }
        nf["pricing_delta"] = nf["plan0_premium"].model_copy(update={"value": Decimal("1234")})
        params["dynamic_windows"] = {
            "near": {"current": -10, "future": -12, "grid_precision": "LOW", "direction_reversal": True},
            "far": {"current": -26.42, "future": -32.08, "priority": True, "independent_quote": True},
        }
        dclaims = self._assert_claims_ok(disclosed)
        text = "\n".join(c["claim_text"] for c in dclaims)
        for expected in ("定价复核提示", "部分情景格点精度不足", "存在方向反转风险",
                         "独立询价", "按合约条款和订单数量核对近端风险", "按定价进度复核远端保护",
                         "名义覆盖量为{{mr:LITE-001.covered_quantity}}"):
            self.assertIn(expected, text)
        self.assertIn("{{mr:LITE-001.far_future_exposure}}", text)

    def test_r08_direction_modifier_blocks_wrong_claim(self):
        from deriv_report.lite_facts import contract_mismatches_claims, contract_mismatches_doc

        view = self._dual_buy_view()
        bad_text = "主推方案远端卖出美式看涨期权。"
        bad = [{"claim_id": "CLAIM-X", "section": "S05.1", "claim_text": bad_text}]
        mismatches = contract_mismatches_claims(view, bad)
        self.assertTrue(any(m["dimension"] == "方向/产品" and "卖出看涨" in m["reason"]
                            for m in mismatches), mismatches)
        doc = SimpleNamespace(blocks=[SimpleNamespace(
            type="paragraph", block_id="B-X", section_id="S05.1",
            segments=[SimpleNamespace(v=bad_text)],
        )])
        self.assertTrue(contract_mismatches_doc(view, doc))

    # ------------------------------------------------------------------
    # 第四轮复审：期货品种/期间/方向持仓校验（合并前最小修改意见一）
    # ------------------------------------------------------------------
    def test_r09_futures_position_acceptance_table(self):
        from deriv_report.lite_facts import contract_mismatches_claims

        dual = self._dual_buy_view()               # 样本A：近端买入看跌12/远端买入看涨11，无期货腿
        premium = self._focused_view("premium")    # 样本B：仅远端买入期货11
        cases = [
            ("A", dual, "主推方案远端为防涨期货。", True),
            ("A", dual, "主推方案远端买入期货。", True),
            ("B", premium, "主推方案近端为防涨期货。", True),
            ("B", premium, "主推方案远端卖出期货。", True),
            ("A", dual, "主推方案远端买入美式看涨期权。", False),
            ("A", dual, "行权后所得期货即刻平仓。", False),
            ("A", dual, "主推方案不含期货腿。", False),
            ("B", premium, "主推方案远端为防涨期货。", False),
            ("A", dual, "主推方案远端卖出美式看涨期权。", True),
        ]
        for sample, view, text, should_block in cases:
            with self.subTest(sample=sample, text=text):
                mismatches = contract_mismatches_claims(view, [
                    {"claim_id": "CLAIM-9001", "section": "S05.1", "claim_text": text}])
                self.assertEqual(bool(mismatches), should_block, mismatches)

    def test_r09_futures_edit_and_publish_gate(self):
        # 验收表第一行分别经过 N7b 与 N8；纠正后再次发布应成功
        from deriv_report.claims import lite
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.graph.nodes.n7b_apply_edit import n7b_apply_edit
        from deriv_report.graph.nodes.n8_publish import n8_publish

        view = self._dual_buy_view()
        claims = lite.claims(view)
        for idx, claim in enumerate(claims, start=1):
            claim["claim_id"] = f"CLAIM-{idx:04d}"
        from deriv_report.config import settings as dr_settings
        if not (Path(dr_settings.TYPST_TEMPLATE_DIR) / "template.typ").exists():
            dr_settings.TYPST_TEMPLATE_DIR = str(ROOT / "derivreport" / "typst")
        state = {
            "task_id": "SYN-LITE-FUTURE-GATE", "report_type": "SYNTHETIC_MULTIBATCH",
            "report_edition": "lite", "local_simulation": True, "workspace_copy": False,
            "logical_view": view.model_dump_json(), "claims": claims,
            "sections": [], "input_refs": {}, "run_id": view.pricing_result.run_id,
            "report_date": view.market_snapshot.as_of.isoformat(),
        }
        state.update(n4_render(state))
        blocks = state["doc_model"]["blocks"]
        idx = next(i for i, bl in enumerate(blocks) if bl["type"] == "paragraph")
        bad = "主推方案远端为防涨期货。"
        edited = [dict(b) for b in blocks]
        seg = dict(edited[idx]["segments"][0])
        seg["v"] = bad
        edited[idx] = dict(edited[idx], segments=[seg])

        result = n7b_apply_edit(dict(state, edit_payload={"blocks": edited}))
        self.assertFalse(result.get("edit_ok"), result.get("edit_report"))
        rules = {f.get("rule") for f in (result.get("edit_report") or {}).get("findings", [])}
        self.assertIn("E15", rules)

        blocked = n8_publish(dict(state, doc_model=dict(state["doc_model"], blocks=edited)))
        self.assertTrue(blocked.get("publish_blocked"), blocked)
        self.assertFalse(blocked.get("output_paths"))

        # 纠正回与实际合约一致的表述后重新发布
        published = n8_publish(state)
        self.assertFalse(published.get("publish_blocked"), published.get("compile_log"))
        self.assertTrue(published.get("output_paths"), published.get("compile_log"))


if __name__ == "__main__":
    unittest.main()
