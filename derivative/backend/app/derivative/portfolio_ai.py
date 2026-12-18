"""Advisory design over a finite, independently priced two-window opportunity set."""
import re


def narrative(value):
    if (not isinstance(value,str) or not 8 <= len(value.strip()) <= 400
            or re.search(r"[0-9a-zA-Z<>#{}\[\]|\x00]",value) or not re.search("[一-鿿]",value)):
        raise ValueError("只接受中文定性分析")
    return value.strip()


RULE = ("你是湖南裕能碳酸锂合成案例的风险分析员。禁止交易指令、承诺收益或虚构事实。"
        "所有说明用一百至二百字中文，不得有阿拉伯数字、英文字母或编号，数值由程序展示。")

CHECKS = {
    "volume": "核对浮动采购与销售的实际数量，重算各期未覆盖敞口。",
    "timing": "核对定价日、行权窗口与收付款日，排查期间资金缺口。",
    "basis": "核对实货定价与工具结算基准，复测基差变化。",
    "funding": "逐日核对权利金、保证金与授信到账时间，复测压力资金占用。",
    "path": "复测先跌后涨与先涨后跌两种路径下的剩余风险。",
}


def checked_review(profile, candidate, checks=()):
    rows = profile["candidates"]
    chosen = rows[candidate]
    def compare(other, name):
        differences = []
        for key, label in (("worst_contribution_cny","最差经营贡献"),
                           ("net_paid_premium_budget_cny","权利金占用"),("peak_cny","资金峰值")):
            delta = round(chosen[key],2) - round(rows[other][key],2)
            differences.append(label + ("持平" if not delta else "更高" if delta>0 else "更低"))
        return "与"+name+"相比，"+"、".join(differences)+"。"
    return (compare("BASELINE","不新增套保") + compare(profile["reference_id"],"固定规则参照")
            + "".join(CHECKS[k] for k in checks))


def checked_design(risk, positions):
    """Describe validated contracts only. Direction denotes protection, not option ownership."""
    focus = "、".join(risk["labels"])
    need = ("围绕" + focus + "，近端对浮动销售防跌，远端对浮动采购防涨。"
            "核减已有保护后分别检查覆盖量，合并检查权利金和新增资金占用。")
    rights = {"CALL":"看涨", "PUT":"看跌"}
    lines = []
    for window in risk["windows"]:
        label = window["direction"]
        legs = [leg for leg in positions if leg["expiry"] == window["date"]]
        if not legs:
            lines.append(label + "窗口不新增保护，保留该期净敞口。")
            continue
        actions = []
        for leg in legs:
            if leg["product"] == "FUTURE":
                action = "买入期货" if leg["direction"] > 0 else "卖出期货"
            else:
                action = "买入" + rights[leg["right"]] + "期权"
                if "sold_right" in leg:
                    action += "并卖出" + rights[leg["sold_right"]] + "期权，形成领口"
            actions.append(action)
        covered = sum(leg["quantity_tonnes"] for leg in legs)
        extent = "部分匹配" if covered < abs(window["net"]) else "匹配"
        lines.append(label + "窗口" + "、".join(actions) + "，名义数量" + extent + "该期净敞口。")
    return dict(need=need, reason="".join(lines))


class Advisor:
    def __init__(self, session):
        self.session = session
        self.result = {}

    def propose(self, legs, residual, candidates, decision, rules):
        context = dict(经营目标=rules["objective"],分期净敏感吨=residual,
                       新增资金上限元=rules["incremental_liquidity_budget_cny"],
                       权利金预算元=rules["premium_budget_cny"],
                       业务=[dict(类型=x["kind"],敏感吨=x["sensitivity_tonnes"],
                                参考=x["price_basis"],末次定价=x["dates"][-1]) for x in legs])
        risk = self.result.get("riskcase")
        if risk:
            context["风险需求"] = {k: risk[k] for k in ("requirement","labels","lesson","warning","gap")}
        design_note = self.session.ask("Derivative · 方案设计约束" if risk else "Derivative · 需求分析",
            RULE+'输出 {"need":"结合管理重点具体解释两期保护方向、存量保护与资金约束，案例仅用于复核"}。',
            context, lambda v:narrative(v["need"]))

        # Give the model compact position alternatives, without the mechanical rank or future replay.
        menu = {}
        lookup = {}
        for index, key in enumerate(sorted(decision["ranking"])):
            code = f"P{index}"
            lookup[code] = key
            menu[code] = [[x["expiry"],x["product"],x["direction"],x["quantity_tonnes"]]
                          for x in candidates[key]["legs"]]

        def parse(data):
            key = lookup[data["code"]]
            return key, checked_design(risk, candidates[key]["legs"]) if risk else dict(
                need=design_note, reason=narrative(data["reason"]))

        proposed, design = self.session.ask("Derivative · 候选组合设计",
            RULE+'只从清单中提出一个符合需求的候选，空组合表示不新增。每腿依次为到期、产品、方向（正防涨负防跌）、吨数。'
            + ('仅输出 {"code":"清单中的编号"}，工具及数量由系统根据编号读取。' if risk else
               '输出 {"code":"清单中的编号","reason":"说明所选期限、工具、数量配合和代价"}。'),
            dict(需求=design_note,条件=context,清单=menu),parse)
        self.result.update(candidate=proposed, **design)
        return proposed

    def review(self, profile):
        metrics = ("worst_contribution_cny","worst_scenario","peak_cny","risk_status",
                   "net_paid_premium_budget_cny","liquidity_over_budget_frequency","stress_contributions_cny")
        rows = {k:{name:profile["candidates"][k][name] for name in metrics}
                for k in profile["comparison_ids"]}
        def parse(data):
            keys = data["checks"]
            if not isinstance(keys,list) or not 2 <= len(keys) <= 3 or len(set(keys))!=len(keys) or not set(keys)<=CHECKS.keys():
                raise ValueError("复核事项不在清单内")
            return keys
        checks = self.session.ask("Derivative · 方案复核",
            '根据固定压力结果与剩余风险，按优先级选择两至三项最重要的复核事项，使用清单键名。'
            '输出 {"checks":["volume","timing"]}。模拟频率仅作补充，缺失值不得解释为零。',
            dict(候选={k:v for k,v in self.result.items() if k!="riskcase"},固定规则参照=profile["reference_id"],测算结果=rows,复核清单=CHECKS),parse)
        self.result["checks"] = checks
        self.result["review"] = checked_review(profile,self.result["candidate"],checks)
        self.session.progress("Derivative · 审查完成")
        return dict(**self.result,usage=self.session.report())


def replay(advice):
    for key in ("need","reason","review"):
        narrative(advice[key])

    def choose(legs, residual, candidates, decision, rules):
        return advice["candidate"]
    return choose
