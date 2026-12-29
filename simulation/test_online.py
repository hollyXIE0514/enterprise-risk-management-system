"""Local API contract and full online route test. No external inference or real key."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
from pathlib import Path
from time import monotonic,sleep
import unittest
from unittest.mock import patch

from derivative.frontend.serve import Simulation
from .online import Session, Config, OnlineError, configuration


def fixture(payload):
    if "分期敞口" in payload:
        return dict(transmission="近端销售遇跌收入收缩，远端采购遇涨支出增加，两期价差承压。",
                    requirement="应逐期匹配定价时点并考虑已有保护，核查保证金与流动性。",
                    priorities=["timing","funding"])
    if "案例对照" in payload:
        assert "逐期匹配" in payload["管理需求"]
        assert all("name" not in r and "case_id" not in r for r in payload["案例对照"].values())
        assert payload["案例对照"]["caution"]["use"] == "NOT_REFERENCEABLE"
        return dict(
                    lesson="可借鉴相似案例的核查口径，分别检查期末与期内的名义金额。",
                    warning="相似度无法替代筛查，不能把披露的零值直接解释为没有风险。",
                    gap="仍需取得实货合同及逐日现金流水，确认定价和资金到账时间。")
    if "可用工具" in payload:
        assert "逐期匹配" in payload["条件"]["风险需求"]["requirement"]
        assert "可行方案" not in payload
        menu = payload["可用工具"]
        vanilla = [k for k,v in menu.items() if v["产品"].startswith("AMERICAN_")]
        return dict(plans=[dict(legs=vanilla,aim="liquidity"),dict(legs=vanilla[:1],aim="premium")])
    if "业务" in payload:
        return dict(need="近端销售怕跌，远端采购怕涨，应核实已有保护。")
    if "可行方案" in payload:
        assert "breaches" in payload["列名"] and payload["合约复核"]
        assert any("barrier_type" in v["合约"]["条款"] and len(v["各模型净权利金元每吨"])>1
                   for v in payload["合约复核"].values())
        code = next(k for k,v in payload["可行方案"].items() if v[1]=="设计" and "+" in v[0])
        assert "必评编号" not in payload and "分期必评" not in payload
        grid = payload["动态敞口"]
        assert set(grid["窗口索引"])==set(payload["可行方案"])
        assert "checkpoint" not in str(grid) and "replay" not in str(grid)
        return dict(primary=code,backup=payload["程序参照"],priority="liquidity",
                    exception="保留两期单买期权结构以避免卖出义务及敲入条件，仍需复核其保护缺口。",
                    supplement="补充程序防护参照，便于核对加强保护对资金的影响。",
                    rationale="侧重分期保护与资金安排，需留意保护不足及换模后的成本差异。",
                    backup_when="若更强调极端情景下的防护，可比较备选方案。",
                    checks=["funding","path"])
    if "逐方案证据" in payload:
        assert "可行方案" not in payload
        ids=set(payload["逐方案证据"])
        template=payload["输出模板"]
        assert ids==set(template["dynamic_views"])==set(payload["动态敞口"]["窗口索引"])
        assert set(payload["已复核推荐顺序"])<=ids
        assert set(template["risk_views"])==set(payload["可用因素"])<ids
        views={k:[v[0],"quotes"] for k,v in payload["可用因素"].items()}
        return dict(risk_views=views,dynamic_views={k:max(payload["可选窗口"][k]) for k in ids})
    if "sections" in payload:
        if "精炼版" in str(payload.get("structure", "")):
            assert "149740" not in json.dumps(payload)
            parts = {sid: ["本地接口测试。" + title + "需要结合原始记录逐项复核边界条件，明确适用前提与核实方法，若业务窗口或资金安排发生变化，应及时重算剩余数量与覆盖缺口，不宜把情景测算结果当作必然结论。"]
                     for sid, title in payload["sections"].items()}
            return dict(sections=parts)
        if payload["chapter"] in ("S02","S03","S04","S05"):
            assert payload["analysis"]["风险研判"]
        if payload["chapter"] == "S05":
            first, second = payload["notes"]["S05.1"]
            assert "龙蟠" in first and "富临" in second
            assert "相似度无法替代" in payload["analysis"]["风险研判"]["warning"]
        assert "149740" not in json.dumps(payload)
        parts = {}
        for sid,title in payload["sections"].items():
            parts[sid] = [
                "本地接口测试。"+title+"需要结合原始记录逐笔查看风险，销售端的随行调整和采购端的付款并不同步。若销售先完成定价，随后原料上涨，既定收入未必能覆盖成本变化。应在两期分别核对实际业务量和资金占用。",
                "本地接口测试。在判断"+title+"的边界时，可以将原始记录作为复核起点。若采购合同的定价窗口出现调整，原有保护可能早于业务到期。复核人员应以更新后的原始合同为准，重新核算剩余数量及覆盖缺口。"]
        return dict(sections=parts)
    if "claims" not in payload:
        return dict(ready=True)
    if "context" in payload:
        return dict(results=[dict(claim_id=c["claim_id"],verdict="SUPPORTED",reason="本地接口测试")
                            for c in payload["claims"]])
    return dict(results=[dict(claim_id=c["claim_id"],turns=[
        dict(side=side,round=r,point="本地审核测试",anchors=c["anchor_refs"],verdict="SUPPORT",
             impact="MINOR",reason="本地接口测试") for side in ("pro","con") for r in (1,2)])
        for c in payload["claims"]])


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        assert self.path=="/chat/completions"
        assert self.headers["Authorization"]=="Bearer fixture-only"
        packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls += 1
        reply = fixture(json.loads(packet["messages"][1]["content"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(dict(id="test-"+str(self.server.calls),model=packet["model"],
            choices=[dict(finish_reason="stop",message=dict(content=json.dumps(reply)))],
            usage=dict(total_tokens=100,prompt_tokens=70,completion_tokens=30))).encode())


class OnlineTest(unittest.TestCase):
    def test_validation_feedback_is_local_to_failed_step(self):
        from derivative.backend.app.derivative import portfolio_ai as ai
        api=Session(Config("dummy-token"))
        model=ai.Advisor(api)
        chosen=dict(primary="P1",backup="P0",priority="terms",checks=["path","volume"],
                    rationale="优先考虑两期的剩余风险。",backup_when="资金安排发生改变时复核。")
        good=dict(risk_views={"P1":["exercise","quotes"]},dynamic_views={"P1":"near","P0":"far"})
        def validate(d):
            ai._check_decision(d,{"P0":"BASELINE","P1":"A"},True,{"A"},{"A":[]})
            return d
        def review(d):
            return ai._check_reviews(d,{"P1":["exercise"]},{"P1":["near"],"P0":["far"]},{"P1":["quotes"]})
        unexpected=dict(good,risk_views={**good["risk_views"],"untrusted-id":["noise","quotes"]})
        answers=[dict(chosen,rationale="P1",backup_when="wrong"),chosen,unexpected,good]
        with patch("httpx.post") as http:
            http.return_value.status_code=200
            http.return_value.json.side_effect=[{"choices":[dict(finish_reason="stop",message=dict(
                content=json.dumps(row)))]} for row in answers]
            self.assertEqual(model._ask(ai.DECIDE,"",{"decision":True},validate),chosen)
            self.assertEqual(model._ask(ai.REVIEW,"",{"review":True},review),good)
            prompts=[call.kwargs["json"]["messages"][0]["content"] for call in http.call_args_list]
            self.assertIn("rationale、backup_when",prompts[1])
            self.assertNotIn("rationale",prompts[2])
            self.assertIn("risk_views",prompts[3])
            self.assertIn("P1",prompts[3])
            self.assertNotIn("untrusted-id",prompts[3]+str(api.report()))
            self.assertEqual([call["stage"] for call in api.calls],[ai.DECIDE]*2+[ai.REVIEW]*2)
            self.assertEqual([e["stage"] for e in model.trace],[ai.DECIDE,ai.REVIEW])

    def test_review_uses_computed_order(self):
        from derivative.backend.app.derivative.portfolio_ai import checked_review
        def row(worst, premium, peak):
            return dict(worst_contribution_cny=worst, net_paid_premium_budget_cny=premium, peak_cny=peak)
        profile = dict(reference_id="rule",candidates=dict(BASELINE=row(-173,0,0),
                       model=row(-131,19,19),rule=row(-24,25,70)))
        result = checked_review(profile,"model",["funding","path"])
        self.assertIn("与不新增套保相比，最差经营贡献更高",result)
        self.assertIn("与固定规则参照相比，最差经营贡献更低、权利金占用更低、资金峰值更低",result)
        self.assertIn("先跌后涨",result)

    def test_resume_only_unfinished_same_request(self):
        from uuid import uuid4
        directory = Path(__file__).resolve().parents[1]/"runtime"/"online-tests"
        directory.mkdir(exist_ok=True,parents=True)
        with patch("httpx.post") as request:
            path = directory/("test-"+uuid4().hex+".json")
            self.addCleanup(path.unlink,missing_ok=True)
            config = Config("dummy-local-token")
            request.return_value.status_code = 200
            request.return_value.json.return_value = {"choices":[dict(finish_reason="stop",
                message=dict(content=json.dumps(dict(ready=True))))]}
            first = Session(config)
            first.resume_report(path)
            first.ask("测试","",{},dict)
            self.assertNotIn(config.key,path.read_text(encoding="utf8"))
            restored = Session(config)
            restored.resume_report(path)
            self.assertTrue(restored.ask("测试","",{},dict)["ready"])
            self.assertEqual(request.call_count,1)
            restored.ask("测试","",{"new":True},dict)
            self.assertEqual(request.call_count,2)
            with self.assertRaises(OnlineError):
                Session(Config("another-token")).resume_report(path)
            restored.save_pending(finished=True)
            fresh = Session(config)
            fresh.resume_report(path)
            fresh.ask("测试","",{},dict)
            self.assertEqual(request.call_count,3)

    def test_fail_closed(self):
        with self.assertRaises(OnlineError):
            Session(Config(""))
        with patch.dict(os.environ,WORKBENCH_TEST_ENDPOINT="https://example.com"):
            with self.assertRaises(OnlineError):
                configuration()
        with patch("httpx.post") as request:
            request.return_value.status_code = 401
            client = Session(Config("not-for-disclosure"))
            with self.assertRaisesRegex(OnlineError,"401"):
                client.ask("检查","",{},dict)
            self.assertNotIn(client.config.key,str(client.report()))
            self.assertEqual(client.stats()["accepted"],0)
            request.return_value.status_code = 200
            request.return_value.json.return_value = {"choices":[]}
            with self.assertRaises(OnlineError):
                client.ask("检查","",{},dict)
            self.assertEqual(client.stats()["attempts"],3)

    def test_out_of_range(self):
        from derivative.backend.app.derivative.portfolio_ai import Advisor
        api=Session(Config("dummy-token"))
        with patch("httpx.post") as http:
            http.return_value.status_code=200
            http.return_value.json.return_value={"choices":[dict(finish_reason="stop",message=dict(
                content=json.dumps(dict(need="近端与远端需要单独复核。",plans=[dict(legs=["P999"],aim="premium")]))))]}
            with self.assertRaises(OnlineError):
                Advisor(api).design([],{"near":1},{"F":dict(expiry="near",direction=-1,product="FUTURE",capacity_tonnes=1)},
                    dict(objective_label="并列比较",premium_budget_cny=0,incremental_liquidity_budget_cny=0,
                         quantity_fractions=[1],max_coverage=1,allow_short_options=True,allow_path_options=True))
            self.assertEqual(api.stats()["accepted"],1)

    def test_contracts_define_candidate_description(self):
        from derivative.backend.app.derivative.portfolio_ai import checked_design
        risk = dict(labels=["分期定价","数量匹配"], windows=[
            dict(date="near",direction="销售防跌",net=50),
            dict(date="far",direction="采购防涨",net=-45)])
        positions = [dict(expiry="near",product="AMERICAN_PUT",direction=-1,right="PUT",quantity_tonnes=50),
                     dict(expiry="far",product="OTC_COLLAR",direction=1,right="CALL",sold_right="PUT",quantity_tonnes=11)]
        reason = checked_design(risk,positions)["reason"]
        self.assertIn("买入看跌期权，名义数量匹配",reason)
        self.assertIn("买入看涨期权并卖出看跌期权，形成领口，名义数量部分匹配",reason)
        self.assertEqual(checked_design(risk,[])["reason"].count("不新增保护"),2)

    def test_request_cap(self):
        with patch.dict(os.environ,WORKBENCH_MAX_REQUESTS="1"), patch("httpx.post") as post:
            api = Session(Config("fixture-only"), previous=[{}])
            with self.assertRaisesRegex(OnlineError,"上限"):
                api.ask("test","",{},lambda d:d)
            post.assert_not_called()

    def test_riskcase_controls(self):
        import sys
        from .prepare import ROOT, frozen_riskcase
        with patch.object(sys, "path", [str(ROOT/"riskcase/riskcase-app"), *sys.path]):
            from src.lib.workbench_analysis import analyze, verify, _needs, _pair
            from .online import FormatIssue
            source = frozen_riskcase()
            limits = dict(objective="compare", premium_budget_cny=1000, incremental_liquidity_budget_cny=3000,
                          max_coverage=1, minimum_contribution_cny=0)
            net = {"2026-07-10":50, "2026-08-12":-45}
            held = {"2026-07-10":0, "2026-08-12":5}
            class Local:
                def ask(self, stage, system, payload, validate):
                    return validate(fixture(payload))
            risk = analyze(Local(), source, [], net, held, limits)
            base = dict(business_legs=[],residual_tonnes=net,existing_sensitivity_tonnes=held)
            result = dict(profiles=dict(BASE=base),inputs=dict(policy=limits))
            verify(risk,source,result)
            self.assertEqual(_needs(dict(risk,priorities=risk["labels"]))["priorities"],risk["priorities"])
            with self.assertRaises(FormatIssue):
                _needs(dict(risk,priorities=["timing","timing"]))
            with self.assertRaises(ValueError):
                _pair({"C5":{"use":"BACKGROUND","score":1}})
            with self.assertRaises(ValueError):
                verify(dict(risk,reference=dict(risk["reference"], score=1)),source,result)
            limits["premium_budget_cny"] += 1
            with self.assertRaises(ValueError):
                verify(risk,source,result)

    def test_full(self):
        from importlib.metadata import version
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            server.calls = 0
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                with patch.dict(os.environ,WORKBENCH_TEST_ENDPOINT=f"http://127.0.0.1:{server.server_port}",
                                TYPST_BIN="python:typst", TYPST_VERSION=version("typst")):
                    self.exercise(server)
            finally:
                server.shutdown()

    def exercise(self,server):
        sim = Simulation()
        created, state = sim.start(["--online"])
        self.assertTrue(created)
        end = monotonic()+240
        while monotonic()<end and (state:=sim.snapshot())["status"]=="running":
            sleep(.3)
        self.assertEqual(state["status"],"complete",state.get("error"))
        result = state["result"]
        chosen = result["advice"]["candidate"]
        self.assertEqual(set(result["dynamic"]["plans"]),set(result["advice"]["dynamic_views"]))
        self.assertEqual(result["advice"]["dynamic_views"][chosen],max(result["exposure"]))
        self.assertNotEqual(chosen,result["reference"])
        self.assertEqual(result["advice"]["backup"],result["reference"])
        self.assertEqual(len(result["advice"]["designs"]),2)
        self.assertEqual(result["advice"]["audit"][chosen]["source"],"DESIGN")
        self.assertIn("提前行权",result["advice"]["pricing_views"][chosen]["driver"])
        self.assertIn("障碍触发",result["advice"]["pricing_views"][result["advice"]["backup"]]["driver"])
        self.assertIn(chosen,[o["id"] for o in result["options"]])
        self.assertEqual(server.calls,6)
        self.assertEqual(result["advice"]["version"],"CONSTRAINED_PORTFOLIO_V5")
        self.assertEqual(result["advice"]["explanation_source"],"VERIFIED_METRICS")
        self.assertTrue(all("answer" not in step for step in result["advice"]["trace"]))
        self.assertEqual([e["stage"] for e in result["advice"]["trace"][-2:]],
                         ["Derivative · 综合推荐与复核","Derivative · 逐方案风险研判"])
        self.assertNotIn("十二吨",result["advice"]["reason"])
        self.assertIn("销售防跌",result["advice"]["reason"])
        self.assertIn("采购防涨",result["advice"]["reason"])
        risk = result["advice"]["riskcase"]
        self.assertEqual(risk["labels"],["分期定价","资金占用"])
        self.assertEqual(risk["caution"]["c1"],0)
        self.assertEqual(risk["reference"]["use"],"REFERENCEABLE")
        self.assertTrue(sim.export(dict(id=state["id"],selected_id=chosen))["pending"])
        while monotonic()<end and (pub:=sim.snapshot()["publication"])["status"]=="running":
            sleep(.3)
        self.assertEqual(pub["status"],"complete",pub.get("error"))
        receipt = pub["receipt"]
        self.assertEqual(len(receipt["accounting"]["relations"]),2)
        root = sim.artifacts[receipt["token"]]["summary"].parent
        def load(name):
            return json.loads((root/name).read_text(encoding="utf8"))
        summary = load("summary.json")
        self.assertTrue(summary["online"]["test"])
        self.assertEqual(summary["online"]["advice"]["riskcase"],risk)
        self.assertEqual(summary["online"]["attempts"],server.calls)
        self.assertEqual(server.calls,27)
        self.assertEqual(summary["online"]["tokens"],2700)
        self.assertEqual(summary["anchors"]["invalid_count"],0)
        self.assertEqual(load("verification-final.json")["semantic"]["total"],66)
        self.assertFalse(load("result-v3.json")["llm_usage_flag"])
        self.assertEqual(summary["online"]["advice"]["candidate"],chosen)
        self.assertNotIn("trace",summary["online"]["advice"])
        self.assertEqual(result["advice"]["rationale"],summary["online"]["advice"]["rationale"])
        eighth = "".join(s["text"] for s in load("checks.json")["sections"] if s["section_id"]=="S08")
        tenth = "".join(s["text"] for s in load("checks.json")["sections"] if s["section_id"]=="S10")
        eleventh = "".join(s["text"] for s in load("checks.json")["sections"] if s["section_id"]=="S11")
        self.assertIn("分期保护复核",tenth)
        self.assertIn("远端被模拟接口列为优先复核窗口",eleventh)
        self.assertIn("CRR 二叉树",eighth)
        self.assertIn(result["advice"]["pricing_views"][chosen]["driver"],eighth)
        self.assertNotIn(result["advice"]["pricing_views"][result["advice"]["backup"]]["driver"],eighth)
        import sys
        from .prepare import ROOT, frozen_riskcase
        from orchestrator.backend.app.comparison import assemble
        calculation = load("calculation.json")
        with patch.object(sys, "path", [str(ROOT/"riskcase/riskcase-app"), *sys.path]):
            for selection in (None, result["advice"]["backup"], "BASELINE"):
                _,bundle = assemble(frozen_riskcase(),calculation,selection)
                self.assertEqual(bundle["selected_id"],selection)
                self.assertEqual(bundle["focus_id"],selection or chosen)
        self.assertFalse(any("fixture-only" in f.read_text(encoding="utf8") for f in root.glob("*.json")))
        # Editing opens the frozen document. Do not run inference again.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"derivreport"))
        from deriv_report.adapters.upstream_v3 import build_logical_view
        from deriv_report.graph.nodes.n2_build_claims import n2_build_claims
        from deriv_report.graph.nodes.n3_debate import n3_debate
        from deriv_report.graph.nodes.n4_render import n4_render
        from deriv_report.graph.nodes.n5_verify import n5_verify
        view = build_logical_view(load("case-v3.json"),load("derivative-v3.json"))
        copy = dict(task_id="REVIEW-"+root.name+"-v3",logical_view=view,debate_enabled=True,
                    report_type="SYNTHETIC_MULTIBATCH",local_simulation=True,workspace_copy=True)
        with patch("httpx.post",side_effect=AssertionError("编辑副本不应调用模型")), \
             patch("deriv_report.store.traces.save_node_trace"):
            for step in (n2_build_claims,n3_debate,n4_render,n5_verify):
                copy.update(step(copy))
        self.assertEqual(copy["sections"],load("checks.json")["sections"])
        self.assertEqual(copy["semantic"]["total"],66)
        self.assertFalse(copy["blocking"])
        print("本机接口测试",root,flush=True)
