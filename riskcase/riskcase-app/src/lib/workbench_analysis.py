"""湖南裕能工作台。模型解释已核定的风险，分类、数值和方向由底稿决定。"""
import re

from orchestrator.backend.app.comparison import digest, risks
from orchestrator.backend.app.v1_bridge import report_cases
from simulation.online import FormatIssue

STAGES = ("RiskCase · 风险传导与管理需求", "RiskCase · 案例对照与复核")
PRIORITIES = dict(timing="分期定价", basis="基差变化", funding="资金占用", volume="数量匹配")
RULE = ("你是湖南裕能碳酸锂仿真案例的研究员。仅解释给定条件，严禁预测、交易指令、承诺收益、"
        "虚构案例行为或业绩。正文每项用五十至一百二十字中文，不写编号、数值、英文或公司名。"
        "近端销售防跌，远端采购防涨，不得跨期轧差。筛查命中仅提示复核，不能推断违规或套保成败。")


def material(source, legs, residual, existing, policy):
    dates = sorted(residual)
    if len(dates) != 2 or not residual[dates[0]] > 0 > residual[dates[1]]:
        raise ValueError("风险分析仅适用于近端销售、远端采购的双窗口仿真")
    windows = [dict(date=d, net=residual[d], existing=existing[d], direction=direction)
               for d, direction in zip(dates, ("销售防跌", "采购防涨"))]
    limits = {k: policy[k] for k in ("objective", "premium_budget_cny", "incremental_liquidity_budget_cny",
                                     "max_coverage", "minimum_contribution_cny")}
    business = [dict(kind=x["kind"], sensitivity=x["sensitivity_tonnes"],
                     basis=x["price_basis"], end=x["dates"][-1]) for x in legs]
    case = risks(source)
    peers = {}
    for i, row in enumerate(report_cases(source), 1):
        facts = {k: (row["indicators"].get(k) or {}).get("value")
                 for k in ("score", "band", "c1", "c2", "red_line_status")}
        peers[f"C{i}"] = dict(case_id=row["case_record_id"], use=row["adoption_class"],
                              name=row["summary"].split("（")[0].removeprefix("案例 ").strip(), **facts)
    return dict(source=case["source_id"], path=source["risk_paths"][0]["business_link"]["allowed_wording"],
                screen={k: case[k] for k in ("year", "c1", "c2", "status")},
                windows=windows, business=business, limits=limits, peers=peers)


def _text(value):
    if (not isinstance(value, str) or not 18 <= len(value.strip()) <= 300
            or re.search(r"[\da-zA-Z<>{}\[\]#\x00]|(?:近端|销售)(?:需要|应|端)?防涨|(?:远端|采购)(?:需要|应|端)?防跌", value)
            or not re.search("[一-鿿]", value)):
        raise FormatIssue("请按近端销售防跌、远端采购防涨的方向，用纯中文定性说明，不抄写数值或代码")
    return value.strip()


def _needs(data):
    codes = data["priorities"]
    if isinstance(codes, list):
        aliases = {name: key for key, name in PRIORITIES.items()}
        codes = [aliases.get(k,k) for k in codes]
    if (not isinstance(codes, list) or len(codes) != 2 or codes[0] == codes[1]
            or any(k not in PRIORITIES for k in codes)):
        raise FormatIssue("请按优先顺序选择两个不同的管理重点代码")
    return dict(transmission=_text(data["transmission"]), requirement=_text(data["requirement"]),
                priorities=codes, labels=[PRIORITIES[k] for k in codes])


def _pair(peers):
    # Never rely on the model to classify peers or transcribe identifiers.
    def best(use):
        eligible = [row for row in peers.values() if row["use"] == use and row["score"] is not None]
        if not eligible:
            raise ValueError("冻结档案缺少可比较的同类案例")
        return max(eligible, key=lambda row: row["score"])
    return dict(reference=best("REFERENCEABLE"), caution=best("NOT_REFERENCEABLE"))


def _review(data):
    return dict(lesson=_text(data["lesson"]), warning=_text(data["warning"]), gap=_text(data["gap"]))


def _pack(facts, needs, review):
    return dict(source=facts["source"], windows=facts["windows"], basis_hash=digest(facts),
                **needs, **_pair(facts["peers"]), **review)


def analyze(session, source, legs, residual, existing, policy):
    facts = material(source, legs, residual, existing, policy)
    needs = session.ask(STAGES[0], RULE +
        '解释原料价格如何通过两个定价窗口影响经营贡献，考虑存量保护和预算，提出可测算的管理需求。'
        'priorities 必须从 timing、basis、funding、volume 中选两个不同的英文键名，代码字段允许英文。输出示例 {"transmission":"传导路径","requirement":"交给方案设计的要求","priorities":["basis","funding"]}。',
        dict(产业链=facts["path"], 分期敞口=facts["windows"], 业务腿=facts["business"],
             预算及目标=facts["limits"], 管理重点=PRIORITIES), _needs)
    menu = {k: {f: v for f, v in row.items() if f not in ("case_id", "name")}
            for k, row in _pair(facts["peers"]).items()}
    review = session.ask(STAGES[1], RULE +
        '用相似度和筛查状态复核管理需求。两个比率为期末名义金额、购入名义金额分别除以成本。'
        '针对可参考档案 reference 说明可借鉴的核对方法，针对警示档案 caution 说明为何不可照搬。'
        '缺失值不得补算，零值不证明没有风险。说明仿真资料之外还需核实的证据。'
        '仅输出三项中文说明，不写案例编号。输出 {"lesson":"借鉴","warning":"警示","gap":"资料缺口"}。',
        dict(案例对照=menu, 主体筛查=facts["screen"], 管理需求=needs["requirement"]),
        _review)
    return _pack(facts, needs, review)


def verify(note, source, result):
    profile = result["profiles"]["BASE"]
    facts = material(source, profile["business_legs"], profile["residual_tonnes"],
                     profile["existing_sensitivity_tonnes"], result["inputs"]["policy"])
    expected = _pack(facts, _needs(note), _review(note))
    if digest(note) != digest(expected):
        raise ValueError("RiskCase 复核失败，底稿、敞口或案例分类已变化")
