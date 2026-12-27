"""Model choices are distinct from the independent reference and human adoption."""
from copy import deepcopy
import unittest

from backend.app.derivative import portfolio_ai as ai
from backend.app.derivative import stress_comparison as rules


class Session:
    def __init__(self):
        self.calls = []
        self.initial = ("X","Y")
        self.reply = dict(primary="P0",backup="P1",priority="terms",checks=["volume","path"],
                          rationale="分期匹配并重视条款清晰度，换模后需保留预算余量。",
                          backup_when="保护要求提高时核对资金条件。",
                          exception="避免增加交割与盯市安排，保持操作简单。",
                          supplement="补充原设计遗漏的下跌保护。")

    def ask(self, stage, prompt, payload, validate):
        self.calls.append((stage,payload))
        if stage==ai.DECIDE:
            if "必评编号" not in payload:
                return validate(self.reply)
            ids = set(payload["必评编号"]) | {self.reply["primary"],self.reply["backup"]}
            views = {k:["exercise","quotes"] for k in ids if payload["可用因素"].get(k)}
            return validate({"risk_views":views,**self.reply})
        if stage in (ai.DESIGN,ai.REVISE):
            legs = self.initial if stage==ai.DESIGN else ("A","B")
            return validate(dict(plans=[dict(legs=[k],aim="balance") for k in legs]))
        return validate(dict(need="兼顾近端防跌和远端采购需求。"))

    def report(self):
        return dict(stages=[k for k,_ in self.calls])


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.rules=rules.protocol(dict(premium_budget_cny=100,incremental_liquidity_budget_cny=150,
            minimum_contribution_cny=0,quantity_fractions=[1]),["DOWN","FLAT"])
        self.terms={k:dict(quote_id=k,product="AMERICAN_PUT",direction=-1,expiry="near",
                           capacity_tonnes=1) for k in "ABXY"}
        self.records={}
        self.rows={}
        for key,premium,worst in (("A",40,-40),("B",30,-20),("X",102,-5),("Y",200,-5),("",0,-100)):
            legs=[]
            if key:
                legs=[dict(self.terms[key],quantity_tonnes=1,premium=premium)]
                self.records[key]=dict(terms=self.terms[key],models={"BASE":dict(premium=premium)},
                    selected="BASE",status="SINGLE_MODEL_ONLY",excluded={})
            cash={"DOWN":(worst,0,premium),"FLAT":(0,0,premium)}
            row=rules.assess(legs,cash,{"DOWN":0,"FLAT":0},self.rules)
            row.update(p95_liquidity_cny=None,tail_shortfall_cny=None,liquidity_over_budget_frequency=None)
            self.rows[key+":1" if key else "BASELINE"]=row
        self.profile=dict(candidates=self.rows,**rules.compare(self.rows,self.rules))
        self.api=Session()

    def run_model(self, model=None, trials=None):
        model=model or ai.Advisor(self.api)
        model.design([],{"near":1},self.terms,self.rules)
        model.recommend(self.profile,trials or {},self.records)
        return model.finish()

    def test_redesign_then_recommend_nonreference_and_replay(self):
        result=self.run_model()
        self.assertEqual(result["candidate"],"A:1")
        self.assertEqual(result["backup"],self.profile["reference_id"])
        self.assertIsNone(self.profile["adopted_id"])
        self.assertEqual(result["previous"][0]["failures"],{"premium_budget_exceeded":1})
        self.assertEqual(result["audit"]["A:1"]["dominated_by"],["B:1"])
        self.assertEqual(result["coverage"],dict(total=5,eligible=3,designed=2,extra=0))
        self.assertEqual([s for s,_ in self.api.calls][-3:],[ai.DESIGN,ai.REVISE,ai.DECIDE])
        payload=self.api.calls[-1][1]
        self.assertNotIn("X:1",[r[0] for r in payload["可行方案"].values()])
        self.assertNotIn("historical_proxy_replay",str(payload))
        self.assertEqual(self.run_model(ai.FrozenAdvisor(result)),result)
        wrong=deepcopy(result)
        wrong["candidate"]="B:1"
        with self.assertRaises(ValueError):
            self.run_model(ai.FrozenAdvisor(wrong))
        self.rows["B:1"]["peak_cny"]+=1
        with self.assertRaisesRegex(ValueError,"推荐重算"):
            self.run_model(ai.FrozenAdvisor(result))

    def test_hard_failures_and_required_explanation(self):
        for change in (dict(primary="P999"),dict(backup="P0"),dict(backup=None),dict(exception=""),
                       dict(checks=["not_a_check"]),dict(rationale="保证利润100元")):
            self.api=Session()
            self.api.reply.update(change)
            with self.assertRaises((KeyError,ValueError)):
                self.run_model()
        self.api=Session()
        self.rows["A:1"]["legs"][0]["quantity_tonnes"]=4
        with self.assertRaisesRegex(ValueError,"复核"):
            self.run_model()

    def test_pricing_views_match_instruments_and_frozen_choice(self):
        result = self.run_model()
        self.assertEqual(set(result["pricing_views"]),{"A:1","B:1"})
        wrong = deepcopy(result)
        wrong["pricing_views"]["A:1"]["action"] = "不必核查"
        with self.assertRaises(ValueError):
            self.run_model(ai.FrozenAdvisor(wrong))
        for pair in (["noise","quotes"],["exercise","barrier"],["collar","quotes"]):
            self.api.reply["risk_views"] = {"P0":pair,"P1":["exercise","quotes"]}
            with self.assertRaisesRegex(ValueError,"合约证据"):
                self.run_model()
        self.api.reply["risk_views"] = {}
        with self.assertRaisesRegex(ValueError,"逐项覆盖"):
            self.run_model()

    def test_v2_replays_without_inventing_ai_views(self):
        old = ai.Advisor(self.api)
        old.version = ai.LEGACY_VERSION
        saved = self.run_model(old)
        self.assertNotIn("pricing_views",saved)
        self.assertEqual(saved,self.run_model(ai.FrozenAdvisor(saved)))

    def test_coverage_requires_reason_and_does_not_override_primary(self):
        self.api.initial = ("A","X")
        result = self.run_model()
        self.assertFalse(result["previous"])
        self.assertEqual(result["coverage"]["extra"],1)
        self.assertEqual(result["audit"]["B:1"]["source"],"COVERAGE")
        self.assertEqual(result["candidate"],"A:1")
        self.api.reply["supplement"] = ""
        with self.assertRaises(ValueError):
            self.run_model()

    def test_only_baseline_and_no_design(self):
        self.rules["max_coverage"]=0
        self.rows={"BASELINE":self.rows["BASELINE"]}
        self.profile=dict(candidates=self.rows,**rules.compare(self.rows,self.rules))
        self.api.reply["backup"]=None
        result=self.run_model()
        self.assertEqual(result["candidate"],"BASELINE")
        self.assertIsNone(result["backup"])
        self.assertFalse(result["designs"])
        self.assertNotIn(ai.DESIGN,result["usage"]["stages"])

    def test_allowed_menu_and_duplicate_window(self):
        terms=deepcopy(self.terms)
        terms["X"]["sold_right"]="CALL"
        terms["Y"]["observation_dates"]=["near"]
        terms["B"]["direction"]=1
        menu=ai._catalog(terms,{"near":1},dict(self.rules,allow_short_options=False,allow_path_options=False))
        self.assertEqual(list(menu),["A"])
        with self.assertRaises(ValueError):
            ai._validate_design(dict(plans=[dict(legs=["A","A"],aim="terms")]),menu)

    def test_repricing_budget_warning_and_missing_forecast(self):
        trial={"options":{k:dict(replaced_positions=1 if k!="BASELINE" else 0,
                premium=101.,peak=103.,worst=-105.,issues=["premium_budget_exceeded"]) for k in self.rows}}
        result=self.run_model(trials={"JUMP":trial})
        metrics=result["audit"]["A:1"]["metrics"]
        self.assertEqual(metrics["breaches"],["JUMP"])
        self.assertEqual(metrics["premium_max"],101.)
        self.assertIsNone(metrics["p95"])
        self.assertIn("JUMP",str(self.api.calls[-1][1]["可行方案"]))
