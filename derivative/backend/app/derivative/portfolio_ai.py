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


LEGACY_VERSION = "CONSTRAINED_PORTFOLIO_V2"
PRICING_VERSION = "CONSTRAINED_PORTFOLIO_V3"
JOINT_VERSION = "CONSTRAINED_PORTFOLIO_V4"
VERSION = "CONSTRAINED_PORTFOLIO_V5"
DYNAMIC_VERSIONS = (JOINT_VERSION, VERSION)
SUPPORTED = (LEGACY_VERSION, PRICING_VERSION, *DYNAMIC_VERSIONS)
DESIGN = "Derivative · 分期结构设计"
REVISE = "Derivative · 不可行结构调整"
DECIDE = "Derivative · 综合推荐与复核"
REVIEW = "Derivative · 逐方案风险研判"
PRIORITIES = {"protection":"极端损失防护","liquidity":"资金占用","premium":"权利金成本",
              "robustness":"估值稳健性","terms":"条款与操作复杂度","balance":"综合权衡"}
BASELINE = "BASELINE"

# The model prioritises a possible mechanism and a follow-up check per plan.
# Only statements supported by the actual terms may enter the report.
DRIVERS = {
    "exercise":"提前行权的价值可能随未来价格分布变化，临近行权边界时尤其值得关注。",
    "barrier":"价格路径会影响障碍触发概率。即使期末价格相同，保护也可能不同。",
    "average":"观察日之间的价格联动会影响均价波动，进而影响保护成本。",
    "collar":"买卖腿的估值变化可能相互抵消，净价差小也可能掩盖单腿变化。",
    "tails":"不同模型对极端涨跌赋予的概率不同，可能改变期权保护成本。",
    "noise":"抽样波动可能掩盖部分价差，目前难以分清模型假设和模拟误差各自的影响。",
}
FOLLOW_UP = {
    "quotes":"核对同日、同条款的独立询价，再判断预算是否需要调整。",
    "headroom":"按较高权利金和资金峰值分别核对可用额度，再确认覆盖数量。",
    "exercise":"重点复核提前行权时点与实货定价日能否衔接。",
    "barrier":"重点复测价格接近触发线时的保护缺口。",
    "average":"逐日核对期权观察日和实货计价日是否一致。",
    "collar":"分别核对买卖腿报价和卖出义务，避免只看净支出。",
    "noise":"增加模拟路径并独立复算，确认价差能否稳定重现。",
}


def _risk_menu(row, records):
    drivers = set()
    for leg in row["legs"]:
        product = leg["product"]
        if product == "FUTURE":
            continue
        drivers.add("tails")
        if product.startswith("AMERICAN_") or product=="LISTED_COLLAR":
            drivers.add("exercise")
        if product.endswith("COLLAR"):
            drivers.add("collar")
        if product.startswith("OTC_BARRIER_"):
            drivers.add("barrier")
        if product.startswith("OTC_ASIAN_"):
            drivers.add("average")
        if records[leg["quote_id"]].get("within_sampling_noise"):
            drivers.add("noise")
    return sorted(drivers)


def _risk_choices(raw, required, menu):
    if not isinstance(raw,dict) or set(raw)!=required:
        raise ValueError("定价研判须逐项覆盖所有展示的期权方案")
    for code,pair in raw.items():
        if (not isinstance(pair,list) or len(pair)!=2 or pair[0] not in menu[code]
                or pair[1] not in FOLLOW_UP or pair[1] not in [*menu[code],"quotes","headroom"]):
            raise ValueError("定价风险因素或核实建议与合约证据不符")
    return raw


def _digest(data):
    import hashlib
    import json
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def _catalog(terms, residual, rules):
    from .stress_comparison import quantities
    catalog = {}
    for qid, q in sorted(terms.items()):
        net = residual[q["expiry"]]
        sizes = quantities(net,q["capacity_tonnes"],rules)
        if (not sizes or net*q["direction"] >= 0 or
            ("sold_right" in q and not rules["allow_short_options"]) or
            ("observation_dates" in q and not rules["allow_path_options"])):
            continue
        catalog[qid] = dict(到期=q["expiry"],产品=q["product"],方向="防跌" if net>0 else "防涨",
                            可选吨数=sizes,卖出腿="sold_right" in q,路径依赖="observation_dates" in q,
                            条款={k:q[k] for k in ("venue","contract_month","entry_cny_per_tonne","exercise_style",
                                "right","strike_cny_per_tonne","sold_right","sold_strike","observation_dates",
                                "barrier_type","barrier_cny_per_tonne","touch_rule") if k in q})
    return catalog


def _validate_design(data,catalog):
    plans = data.get("plans")
    days = {q["到期"] for q in catalog.values()}
    maximum = 1
    for day in days:
        maximum *= 1+sum(q["到期"]==day for q in catalog.values())
    if not isinstance(plans,list) or not min(2,maximum-1)<=len(plans)<=5:
        raise AnswerIssue("plans 请提出两至五组结构，产品不足时覆盖可用结构")
    valid = []
    seen = set()
    for i,item in enumerate(plans):
        ids = item.get("legs") if isinstance(item,dict) else None
        if (not isinstance(ids,list) or not ids or any(not isinstance(k,str) or k not in catalog for k in ids)
                or len({catalog[k]["到期"] for k in ids})!=len(ids)
                or tuple(sorted(ids)) in seen):
            raise AnswerIssue(f"plans[{i}].legs 必须用目录完整编号，结构不重复，每个窗口最多一个工具")
        if not isinstance(item.get("aim"),str) or item["aim"] not in PRIORITIES:
            raise AnswerIssue(f"plans[{i}].aim 必须选择设计目标中的键")
        seen.add(tuple(sorted(ids)))
        valid.append(dict(legs=sorted(ids),aim=item["aim"]))
    return valid


def _match(plans, candidates, records):
    results = []
    for plan in plans:
        ids = plan["legs"]
        expanded = [key for key,row in candidates.items() if sorted(x["quote_id"] for x in row["legs"])==ids]
        passed = [key for key in expanded if not candidates[key]["issues"]]
        failures = {}
        for key in expanded:
            for issue in candidates[key]["issues"]:
                failures[issue] = failures.get(issue,0)+1
        if not expanded:
            if not any(records[k]["status"]=="VALUATION_SUSPENDED" for k in ids):
                raise ValueError("设计结构未进入数量展开")
            failures["valuation_suspended"] = 1
        results.append(dict(**plan,expanded=len(expanded),eligible=len(passed),failures=failures,ids=passed))
    return results


def _metrics(row, trials, key):
    switched = {name:t["options"][key] for name,t in trials.items() if t["options"][key]["replaced_positions"]}
    cost = row["net_paid_premium_budget_cny"]
    premium = [cost]+[x["premium"] for x in switched.values()]
    peak = row["peak_cny"]
    worst = row["worst_contribution_cny"]
    return dict(worst=worst, extreme_mean_loss=row["extreme_mean_loss_cny"], premium=cost, peak=peak,
                p95=row["p95_liquidity_cny"], over_frequency=row["liquidity_over_budget_frequency"],
                tail=row["tail_shortfall_cny"], repriced=len(switched),
                premium_min=min(premium),premium_max=max(premium),
                peak_max=max([peak]+[x["peak"] for x in switched.values()]),
                worst_min=min([worst]+[x["worst"] for x in switched.values()]),
                breaches=[name for name,x in switched.items() if x["issues"]])


def _dominates(left,right):
    def costs(m):
        return (-round(m["worst"],2),round(m["premium"],2),round(m["peak"],2))
    a,b=costs(left),costs(right)
    return a!=b and all(x<=y for x,y in zip(a,b))


def _verify(key, row, rules, residual, records):
    from .stress_comparison import quantities
    from math import isclose
    seen = set()
    for leg in row["legs"]:
        record = records[leg["quote_id"]]
        terms = record["terms"]
        day = terms["expiry"]
        price = record["models"].get(record["selected"])
        if (day in seen or residual[day]*terms["direction"]>=0 or record["status"]=="VALUATION_SUSPENDED"
                or any(leg[k]!=v for k,v in terms.items())
                or leg["quantity_tonnes"] not in quantities(residual[day],terms["capacity_tonnes"],rules)
                or ("sold_right" in terms and not rules["allow_short_options"])
                or ("observation_dates" in terms and not rules["allow_path_options"])
                or (terms["product"]!="FUTURE" and (not price or price["premium"]!=leg["premium"]))):
            raise ValueError("推荐的估值、方向、数量或产品权限未通过独立复核")
        seen.add(day)
    premium = sum(max(0,x["premium"])*x["quantity_tonnes"] for x in row["legs"])
    peak = max(row["stress_peak_liquidity_cny"].values())
    identity = "+".join(f"{x['quote_id']}:{x['quantity_tonnes']}" for x in row["legs"]) or BASELINE
    if (key!=identity or row["issues"] or not isclose(premium,row["net_paid_premium_budget_cny"],abs_tol=1e-7)
            or peak!=row["peak_cny"] or peak>rules["incremental_liquidity_budget_cny"]
            or premium>rules["premium_budget_cny"] or min(row["stress_contributions_cny"].values())!=row["worst_contribution_cny"]):
        raise ValueError("推荐的预算、现金流或标识不符")


def _dynamic_table(screen, codes):
    # Deduplicate identical window positions. No holdouts, realized fixings or replay.
    positions, pairs = {}, {}
    for key,code in codes.items():
        pair = pairs[code] = []
        for end,item in sorted(screen[key].items()):
            values = [end,item["current"]["net"],item["min_net"],item["max_net"],
                      (item["adverse"] or {}).get("net"),item["max_gamma"],item["max_vega"],
                      item["reversals"],item["amplified"],*[item["missing"][g] for g in ("delta","gamma","vega")]]
            row = tuple(round(v,4) if isinstance(v,float) else v for v in values)
            pair.append(positions.setdefault(row,str(len(positions))))
    return dict(窗口索引=pairs,窗口数据={v:list(k) for k,v in positions.items()},
                列=["截止日","当前净吨","最低净吨","最高净吨","不利方向最大绝对敞口对应净吨",
                   "最大绝对Gamma吨每千元变动","最大绝对Vega元每波动率百分点",
                   "反向格数","放大格数","缺Delta","缺Gamma","缺Vega"])


class AnswerIssue(ValueError):
    """Controlled hints built only from field names and program-owned menus."""


def _check_decision(d, lookup, needs_backup, designed, dominates):
    fields = {"primary","backup","priority","checks","rationale","backup_when","exception","supplement"}
    errors = []
    if set(d)-fields:
        errors.append("本步仅填推荐字段，删除额外字段及逐方案研判")
    primary, backup = d.get("primary"), d.get("backup")
    valid = lambda code: isinstance(code,str) and code in lookup
    if not valid(primary):
        errors.append("primary 必须是可行方案编号")
    if "backup" not in d or (needs_backup and (not valid(backup) or backup==primary)):
        errors.append("backup 必须是另一可行编号" if needs_backup else "backup 应填 null")
    elif not needs_backup and backup is not None:
        errors.append("仅有基准，backup 应填 null")
    if not isinstance(d.get("priority"),str) or d["priority"] not in PRIORITIES:
        errors.append("priority 从权衡目标中选一个键")
    checks = d.get("checks")
    if (not isinstance(checks,list) or not 2<=len(checks)<=3 or
            any(not isinstance(k,str) or k not in CHECKS for k in checks) or len(set(checks))!=len(checks)):
        errors.append("checks 从复核清单选两到三个不同键")
    required = ["rationale"]
    if needs_backup:
        required.append("backup_when")
    if valid(primary) and dominates[lookup[primary]]:
        required.append("exception")
    if any(valid(code) and lookup[code]!=BASELINE and lookup[code] not in designed for code in (primary,backup)):
        required.append("supplement")
    invalid = []
    for field in required:
        try:
            narrative(d.get(field))
        except ValueError:
            invalid.append(field)
    if invalid:
        errors.append("、".join(invalid)+" 必须为八至四百字中文定性说明，去掉数字、英文、编号、括号占位符和合约代码")
    if errors:
        raise AnswerIssue("。".join(errors))


def _check_reviews(d, menu, windows, actions):
    errors = []
    if set(d)!={"risk_views","dynamic_views"}:
        errors.append("只返回 risk_views 和 dynamic_views，不得改选方案")
    for field,expected in (("risk_views",menu),("dynamic_views",windows)):
        view = d.get(field)
        if not isinstance(view,dict) or set(view)!=set(expected):
            keys = "、".join(sorted(expected)) or "空对象 {}"
            errors.append(field+" 必须逐项覆盖且仅包含 "+keys)
            continue
        for code,allowed in expected.items():
            value = view[code]
            if field=="dynamic_views":
                if not isinstance(value,str) or value not in allowed:
                    errors.append(field+"."+code+" 窗口只能选 "+"/".join(allowed))
            elif (not isinstance(value,list) or len(value)!=2 or
                  value[0] not in allowed or value[1] not in actions[code]):
                errors.append(field+"."+code+" 与合约证据不符，数组第一项选 "+
                              "/".join(allowed)+"，第二项选 "+"/".join(actions[code]))
    if errors:
        raise AnswerIssue("。".join(errors))
    return d


def verified_explanation(advice):
    """Publish measured comparisons. Original prose remains in the decision trace."""
    if advice.get("version")!=VERSION:
        return advice
    main, alt = advice["candidate"], advice["backup"]
    audit = advice["audit"]
    first = audit[main]["metrics"]

    def funding(key, name):
        frequency = audit[key]["metrics"]["over_frequency"]
        if frequency is None:
            return name+"未做补充资金模拟。"
        if frequency==0:
            return name+"在本次补充模拟中未出现资金超限。"
        return name+f"补充模拟资金超限频率为 {frequency:.2%}，指定前需复核资金安排。"

    rationale = ("智能体侧重"+advice["priority"]+"。首选通过固定情景资金和权利金约束。"
                 +funding(main,"首选"))
    caution = None
    if audit[main]["dominated_by"]:
        caution = "有其他可行方案在最差贡献、权利金和资金峰值上均不差且至少一项更好，请人工复核保留首选的依据。"
    extra = [label for key,label in ((main,"首选"),(alt,"备选"))
             if key and audit[key]["source"]=="COVERAGE"]
    supplement = "、".join(extra)+"由智能体从设计清单之外的可行方案中补选。" if extra else None
    alternate = None
    if alt:
        other = audit[alt]["metrics"]
        differences = []
        for field,label in (("premium","权利金占用"),("peak","固定资金峰值"),("worst","最差经营贡献")):
            change = round(other[field],2)-round(first[field],2)
            differences.append(label+("持平" if not change else
                                      ("高 " if change>0 else "低 ")+f"{abs(change):,.2f} 元"))
        alternate = "备选相对首选，"+"，".join(differences)+"。"+funding(alt,"备选")
        if main in advice["pricing_views"] and alt in advice["pricing_views"]:
            alternate += "备选复核建议："+advice["pricing_views"][alt]["action"]
    return dict(advice,explanation_source="VERIFIED_METRICS",rationale=rationale,backup_when=alternate,
                exception=caution,supplement=supplement)


class Advisor:
    """The model chooses structures and recommendations. The program owns all numbers."""
    version = VERSION
    def __init__(self, session):
        self.session = session
        self.result = {}
        self.trace = []

    def _ask(self, stage, prompt, payload, validate):
        def checked(data):
            try:
                return validate(data)
            except AnswerIssue as error:
                # The standalone engine does not depend on the host HTTP client.
                raise getattr(self.session,"format_issue",AnswerIssue)(str(error)) from None
        answer = self.session.ask(stage,prompt,payload,checked)
        self.trace.append(dict(stage=stage,input_hash=_digest(payload),answer=answer))
        return answer

    def design(self, legs, residual, terms, rules):
        self.rules, self.residual = rules, residual
        self.catalog = _catalog(terms,residual,rules)
        self.context = dict(管理目标=rules["objective_label"],分期净敏感吨=residual,
            新增资金上限元=rules["incremental_liquidity_budget_cny"],权利金预算元=rules["premium_budget_cny"],
            覆盖上限=rules["max_coverage"],允许卖出腿=rules["allow_short_options"],允许路径期权=rules["allow_path_options"],
            业务=[dict(类型=x["kind"],敏感吨=x["sensitivity_tonnes"],参考=x["price_basis"],末次定价=x["dates"][-1]) for x in legs])
        risk = self.result.get("riskcase")
        if risk:
            self.context["风险需求"] = {k:risk[k] for k in ("requirement","labels","lesson","warning","gap")}
        def validate_need(d):
            try:
                return dict(need=narrative(d.get("need")))
            except ValueError:
                raise AnswerIssue("need 必须用八至四百字中文解释分期需求，不要写阿拉伯数字、英文或编号") from None
        self.need = self._ask("Derivative · 方案设计约束" if risk else "Derivative · 需求分析",
            RULE+'输出 {"need":"结合管理重点解释分期方向、存量保护和约束"}。不得假定未给出的偏好。',
            self.context,validate_need)["need"]
        self.plans = self._design(DESIGN,[]) if self.catalog else []

    def _design(self, stage, rejected):
        payload = dict(条件=self.context,需求=self.need,可用工具=self.catalog,设计目标=PRIORITIES,上轮淘汰=rejected)
        return self._ask(stage,RULE+
            '请先设计两至五种不同的备选结构，每个到期窗口最多一个工具，可省略某期。仅有一种结构时只填一种。'
            '按需要组合两期工具，分散对条款、资金和价格路径的依赖。数量由程序展开，基准由程序另列。'
            '只输出 {"plans":[{"legs":["可用工具中的完整编号"],"aim":"设计目标中的键"}]}，不可自行填写价格或吨数。',
            payload,lambda d:dict(plans=_validate_design(d,self.catalog)))["plans"]

    def _review(self, profile, selected, codes, records, details, metric):
        keys = sorted(set(profile["comparison_ids"]).union(selected))
        screen = profile["dynamic"]
        rows = profile["candidates"]
        subset = {k:codes[k] for k in keys}
        windows = {codes[k]:sorted(screen[k]) for k in keys}
        menu = {codes[k]:_risk_menu(rows[k],records) for k in keys}
        menu = {code:drivers for code,drivers in menu.items() if drivers}
        actions = {code:sorted((set(drivers)&FOLLOW_UP.keys()) | {"quotes","headroom"})
                   for code,drivers in menu.items()}
        offers = {leg["quote_id"] for k in keys for leg in rows[k]["legs"]}
        payload = dict(需求=self.need,分期净敏感吨=self.residual,已复核推荐顺序=[codes[k] for k in selected],
            逐方案证据={codes[k]:dict(合约及吨数=k,指标=metric[k]) for k in keys},
            合约复核={k:details[k] for k in sorted(offers)},动态敞口=_dynamic_table(screen,subset),
            因素说明=DRIVERS,核实建议=FOLLOW_UP,可用因素=menu,可用建议=actions,可选窗口=windows,
            输出模板=dict(risk_views={code:["因素键","建议键"] for code in menu},
                          dynamic_views={code:"窗口截止日" for code in windows}))
        return self._ask(REVIEW,
            '仅复核已列出的仿真方案，不得改变推荐、增减编号或补造事实。严格复制输出模板的对象结构和全部键，'
            '仅替换值。risk_views 只含有期权的方案，空对象保持为空。根据合约、模型价差、抽样噪声和换模超限，'
            '为每个编号分别从本编号可用因素和可用建议中各选一个键，按顺序填入数组。'
            'dynamic_views 包含所有展示方案，包括基准和期货。按窗口索引查每期九格净敞口，正怕跌、负怕涨，'
            '兼顾原不利方向剩余风险、反转、放大和缺测，不跨期抵消。每个编号仅填最需复核的一个可选窗口日期字符串。'
            '不写说明文字，不输出任何其他字段。',payload,
            lambda d:_check_reviews(d,menu,windows,actions))

    def recommend(self, profile, trials, records):
        rows = profile["candidates"]
        keys = sorted(k for k,row in rows.items() if not row["issues"])
        if set(keys)!=set(profile["ranking"]) or BASELINE not in keys:
            raise ValueError("可行集合不一致")
        designs = _match(self.plans,rows,records)
        previous = []
        if len(keys)>1 and not any(d["eligible"] for d in designs):
            previous = designs
            designs = _match(self._design(REVISE,previous),rows,records)
        designed = {k for d in designs for k in d["ids"]}
        codes = {k:f"P{i}" for i,k in enumerate(keys)}
        lookup = {v:k for k,v in codes.items()}
        metric = {k:_metrics(rows[k],trials,k) for k in keys}
        ref = profile["reference_id"]
        # Alphabetic identifiers, independent of the deterministic ranking. No post-valuation replay.
        compact = {}
        dominates = {k:[other for other in keys if _dominates(metric[other],metric[k])] for k in keys}
        for k in keys:
            x = metric[k]
            compact[codes[k]] = [k, "设计" if k in designed else "基准" if k==BASELINE else "核漏",
                *[round(v, 5 if n=="over_frequency" else 2) if isinstance(v,float) else v for n,v in x.items()],
                [codes[c] for c in dominates[k][:3]]]
        details = {k:dict(合约=self.catalog[k],状态=v["status"],采用模型=v["selected"],
                          各模型净权利金元每吨={name:round(m["premium"],2) for name,m in v["models"].items()},
                          模型数=len(v["models"]),净价极差=(v.get("dispersion") or {}).get("spread"),
                          抽样难区分=v.get("within_sampling_noise"),对照失败=list(v["excluded"]))
                   for k,v in records.items() if k in self.catalog}
        payload = dict(条件=self.context,需求=self.need,结构复核=[{k:v for k,v in d.items() if k!="ids"} for d in designs],
            合约复核=details,程序参照=codes[ref],比较基准=codes[BASELINE],管理视角={k:codes[v] for k,v in profile["perspectives"].items()},
            列名=["合约及吨数","来源",*metric[BASELINE],"三项占优示例"],可行方案=compact,权衡目标=PRIORITIES,复核清单=CHECKS)
        risk_prompt = ""
        if self.version in (PRICING_VERSION,JOINT_VERSION):
            menu = {codes[k]:_risk_menu(rows[k],records) for k in keys}
            fixed = {codes[k] for k in profile["comparison_ids"] if menu[codes[k]]}
            payload.update(必评编号=sorted(fixed),可用因素=menu,因素说明=DRIVERS,核实建议=FOLLOW_UP)
            risk_prompt = (
                '同一回复还须包含 risk_views 对象。键为全部必评编号，另加首选和备选中有可用因素的编号，去重，不加其他编号。'
                '每个值为长度二的数组。根据条款、价差、抽样噪声、换模超限和企业需求，第一项选该编号最值得解释的可用因素键，'
                '第二项从核实建议选最有用的后续检查键，只能选该方案可用因素中有对应建议的键或 quotes、headroom。'
                '示例 "risk_views":{"P1":["exercise","quotes"]}。无须评估时填空对象。')
        dynamic = self.version in DYNAMIC_VERSIONS
        if dynamic:
            if set(profile.get("dynamic",{}))!=set(keys) or any(
                    set(w)!=set(self.residual) for w in profile["dynamic"].values()):
                raise ValueError("候选分期敏感性或窗口不完整")
            payload.update(动态敞口=_dynamic_table(profile["dynamic"],codes))
            risk_prompt += (
                '比较动态敞口后再推荐。按窗口索引分别查两期，禁止跨期抵消。每期固定条款，期现同步上下百分之十或不变，'
                '隐波上下五个百分点或不变，共九格。正净吨怕跌，负净吨怕涨。区分不利方向保护缺口和有利方向收益保留，'
                '关注方向反转、绝对值放大、曲率与波动率风险，缺值不代表零。没有企业敏感度上限，不能据此判定违规。'
                '在理由中说明分期保护取舍。')
            if self.version==JOINT_VERSION:
                review_codes = {codes[k] for k in profile["comparison_ids"]}
                payload["分期必评"] = sorted(review_codes)
            else:
                risk_prompt += (
                    '此步只返回上述推荐对象，逐方案研判另行处理。primary、backup、priority、checks 直接填写键名。'
                    'rationale、backup_when、exception、supplement 必须写中文定性描述，不得写阿拉伯数字、'
                    '方案编号、英文或希腊字母名称，使用“近端”“远端”“净敞口”等中文。无需解释的字段填 null。')
        def choose(d):
            if self.version==VERSION:
                _check_decision(d,lookup,len(keys)>1,designed,dominates)
            main = lookup[d["primary"]]
            alt = lookup[d["backup"]] if d["backup"] is not None else None
            if (main==alt or (len(keys)>1 and alt is None) or d["priority"] not in PRIORITIES):
                raise ValueError("首选与备选须不同且有效")
            checks = d["checks"]
            if not isinstance(checks,list) or not 2<=len(checks)<=3 or len(set(checks))!=len(checks) or not set(checks)<=CHECKS.keys():
                raise ValueError("须从清单选择复核项")
            supplement = any(k and k!=BASELINE and k not in designed for k in (main,alt))
            extra = {}
            if self.version==JOINT_VERSION:
                views = d["dynamic_views"]
                required = review_codes | {codes[k] for k in (main,alt) if k}
                if not isinstance(views,dict) or set(views)!=required or any(
                        not isinstance(day,str) or day not in profile["dynamic"][lookup[c]] for c,day in views.items()):
                    raise ValueError("分期复核方案或窗口不匹配")
                extra["dynamic_views"] = views
            if self.version in (PRICING_VERSION,JOINT_VERSION):
                required = fixed | {codes[k] for k in (main,alt) if k and menu[codes[k]]}
                extra["risk_views"] = _risk_choices(d["risk_views"],required,menu)
            return dict(**extra,primary=d["primary"],backup=d["backup"],priority=d["priority"],checks=checks,
                        exception=narrative(d["exception"]) if dominates[main] else None,
                        supplement=narrative(d["supplement"]) if supplement else None,
                        rationale=narrative(d["rationale"]),backup_when=narrative(d["backup_when"]) if alt else None)
        choice = self._ask(DECIDE,RULE+
            '你负责推荐，不得照抄参照或擅自指定。比较设计内方案、程序参照、基准和核漏项，可主动补选更合适的遗漏组合。'
            '合约及吨数按加号拆分，每项末尾冒号后为吨数。逐合约报价为元每吨，方案金额为元。均为仿真假设。'
            'worst 为最差经营贡献，越高越好。extreme_mean_loss 为极端平均亏损。premium 为权利金，peak 为固定资金峰值。'
            'p95、over_frequency、tail 为补充模拟的资金分位、超限频率和尾部缺口，空值表示未测。repriced 是实际替换组数，'
            '后续列是含原估值的换模范围与超限组。无对照不可解释为零风险。'
            '三项占优示例指最差贡献、权利金、压力峰值均不差且至少一项更好的可行编号。若首选存在占优示例，'
            '必须在 exception 解释为何仍选它，例如从覆盖期限、条款义务或换模风险举证。首选或备选取自核漏项时必须在 supplement 说明补选原因。'
            '按管理需求选择首选和不同的备选，可选择基准。解释为何相对参照值得取舍、换模风险、补选理由及备选适用条件，'
            '不得编造数值、企业偏好或声称市场定价准确。仅有基准时备选及其条件均为 null。'
            '输出 {"primary":"可行方案编号","backup":"另一编号","priority":"权衡目标键","rationale":"定性取舍",'
            '"exception":"保留首选的具体原因","supplement":"补选依据","backup_when":"定性启用条件",'
            '"checks":["funding","path"]}。复核项按风险从清单选取，解释均须八字以上中文。'+risk_prompt,payload,choose)
        primary, backup = lookup[choice["primary"]], lookup.get(choice["backup"])
        selected = [k for k in (primary,backup) if k]
        audit = {}
        for k in selected:
            _verify(k,rows[k],self.rules,self.residual,records)
            better = dominates[k]
            audit[k] = dict(source="BASELINE" if k==BASELINE else "DESIGN" if k in designed else "COVERAGE",
                            metrics=metric[k],dominated_by=better,rank=profile["ranking"].index(k)+1,
                            comparison=checked_review(profile,k),verified=True)
        risk=self.result.get("riskcase")
        design=checked_design(risk,rows[primary]["legs"]) if risk else dict(need=self.need,reason="依据可行方案清单核对分期工具。")
        if self.version==VERSION:
            review = self._review(profile,selected,codes,records,details,metric)
        else:
            review = choice
        if dynamic:
            self.result["dynamic_views"] = {lookup[c]:day for c,day in review["dynamic_views"].items()}
        if self.version!=LEGACY_VERSION:
            self.result["pricing_views"] = {
                lookup[code]:dict(driver=DRIVERS[driver],action=FOLLOW_UP[action])
                for code,(driver,action) in review["risk_views"].items()}
        self.result.update(**design,version=self.version,candidate=primary,backup=backup,
            exception=choice["exception"],supplement=choice["supplement"],
            priority=PRIORITIES[choice["priority"]],rationale=choice["rationale"],backup_when=choice["backup_when"],
            checks=choice["checks"],review=checked_review(profile,primary,choice["checks"]),
            designs=designs,previous=previous,audit=audit,trace=self.trace,
            coverage=dict(total=len(rows),eligible=len(keys),designed=len(designed),extra=len(keys)-len(designed)-1))
        return selected

    def finish(self):
        return verified_explanation(dict(**self.result,usage=self.session.report()))


class FrozenAdvisor(Advisor):
    """Replay recorded choices against a rebuilt, hashed pre-decision information set."""
    def __init__(self, saved):
        super().__init__(None)
        self.version = saved["version"]
        if self.version not in SUPPORTED:
            raise ValueError("未知的推荐版本")
        self.saved = saved
        if "riskcase" in saved:
            self.result["riskcase"] = saved["riskcase"]

    def _ask(self, stage, prompt, payload, validate):
        if len(self.trace)>=len(self.saved["trace"]):
            raise ValueError("推荐重算记录不完整")
        entry=self.saved["trace"][len(self.trace)]
        if entry["stage"]!=stage or entry["input_hash"]!=_digest(payload):
            raise ValueError("推荐重算的条件、估值或候选集合不一致")
        self.trace.append(entry)
        return validate(entry["answer"])

    def finish(self):
        checked=dict(**self.result,usage=self.saved["usage"])
        # Early V5 snapshots stored the raw narrative before the projection.
        published=verified_explanation(checked)
        if (published if "explanation_source" in self.saved else checked)!=self.saved:
            raise ValueError("推荐或复核记录与重算不一致")
        return published



def replay(advice):
    for key in ("need","reason","review"):
        narrative(advice[key])

    def choose(legs, residual, candidates, decision, rules):
        return advice["candidate"]
    return choose
