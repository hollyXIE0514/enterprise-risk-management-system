"""Section-level research for the paired multi-period simulation."""
import re
from collections import defaultdict

from ..contracts.result import CHAPTER_TITLES
from ..report_spec import SECTION_TITLE
from .comparison import NAMES

VERSION = "research-v3"
TITLES = {**CHAPTER_TITLES, "S07":"分期工具与合约结构设计", "S08":"定价模型、校准与模型风险",
          "S09":"工具估值与风险规避效果评估", "S10":"头寸风险特征与指标敏感性"}


def enabled(view):
    return (view.pricing_result.parameters or {}).get("narrative_version") == VERSION


def headings(view, fallback):
    return TITLES if enabled(view) else fallback


PRICE_NAMES = {"LOGNORMAL_FUTURES":"对数正态期货", "BACHELIER":"Bachelier 正态",
               "BLACK_SMILE":"Black 期货期权微笑", "HESTON":"Heston 随机波动率",
               "MERTON":"Merton 跳跃扩散", "BATES":"Bates 随机波动与跳跃",
               "SCHWARTZ_SMITH":"Schwartz–Smith 双因子", "DUPIRE":"Dupire 局部波动率"}

METHOD_NAMES = {"AMERICAN_FUTURES_TREE_300_STEPS":"CRR 二叉树模型",
                "BLACK76":"Black-76 模型", "CONDITIONAL_PATH_MONTE_CARLO":"条件蒙特卡洛法",
                "LINEAR_FUTURE":"期货线性估值"}


def _model_risk(p, nums, add):
    data = p["pricing_disclosure"]
    quotes, trials = data["contracts"], data["groups"]
    if data["has_futures"]:
        add("8.2","展示方案中的期货采用线性核算，以建仓价和逐日盯市现金流核对，不参与期权模型换算。")
    if not quotes and not data["has_futures"]:
        add("8.2","本次展示保留原有保护，没有新增衍生品合约，无需为展示方案选取期权定价模型。")
    if quotes:
        add("8.2","展示方案的期权最终采用对数正态期货模型，沿用仿真合约的隐含波动率口径，逐腿通过数值复核后用于预算和排序。"
            "对照模型匹配同月欧式平值价格，曲面形状和价格动态采用研究假设。理论净价扣除卖出腿价值，未含买卖点差。")
        for q in quotes:
            k = q["prefix"]
            methods = "、".join(METHOD_NAMES[m] for m in q["methods"][q["selected"]])
            text = q["label"]+"采用"+methods+"，理论净价为【"+k+q["selected"]+"】。"
            if "low" in q:
                text += ("最低为"+PRICE_NAMES[q["low"]]+"的【"+k+"min】，最高为"+PRICE_NAMES[q["high"]]+"的【"+k+"max】。"
                         "每吨极差为【"+k+"spread】，跨模型标准差为【"+k+"std】，按本档数量折算的估值差为【"+k+"impact】。")
                if k+"relative" in nums:
                    text += "极差占净价中位数绝对值的【"+k+"relative】。"
                elif nums[k+"min"].value <= 0 <= nums[k+"max"].value:
                    text += "净价区间包含零，按金额判断差异。"
                else:
                    text += "净价中位数接近零，按金额判断差异。"
                if q["sampling_noise"]:
                    text += "价差与模拟抽样误差处于相近量级，暂难区分。"
            else:
                text += "仅有一项有效估值，无法衡量跨模型差异。"
            if q["excluded"] and data["version"]=="SYNTHETIC_MODEL_REVIEW_V2":
                text += "部分对照未通过复核，区间仅覆盖有效估值。"
            add("8.2",text,kind="MODEL_RESULT")
        if "focus_swap_count" in nums:
            text = "实际替换本方案报价的有【focus_swap_count】组。计入原估值后，组合权利金极差为【focus_premium_spread】"
            if "focus_premium_ratio" in nums:
                text += "，占原权利金的【focus_premium_ratio】"
            text += "。"
            if any(t["affected"] and t["issues"] for t in trials):
                text += "换模可能使方案超出预算，需复核额度或覆盖数量。"
            else:
                text += "在已测范围内，换模没有改变该方案的预算资格。"
            add("8.2",text,kind="MODEL_RESULT")
        if "assessment" in data:
            source = "模拟接口研判" if data["test"] else "智能体研判"
            add("8.2",source+"认为，"+data["assessment"]["driver"]+data["assessment"]["action"],
                refs=["CALC-MULTI."+q["prefix"]+q["selected"] for q in quotes])
    if not trials:
        add("8.2","候选集没有可执行的期权换模组，无法评估换模对排序和预算的影响。")
        return
    selection = ("至少一组换模改变了管理视角的首选。" if any(t["switched"] for t in trials)
                 else "各换模组的管理视角首选均未改变。")
    eligibility = ("部分候选的预算资格随模型改变，临近限额的方案需要复核。" if any(
        nums[t["prefix"]+x].value for t in trials for x in ("added","removed")) else "候选的预算资格保持不变。")
    effect = ""
    if "focus_premium_min" in nums:
        effect = "含原估值在内，展示方案的权利金占用为【focus_premium_min】至【focus_premium_max】。"
        effect += ("至少一组换模后展示方案超限。" if any(t["issues"] for t in trials) else "展示方案在各组均满足预算。")
    elif not quotes:
        effect = "换模仅影响其他候选的期权报价。"
    add("1.4","模型风险复核覆盖原有【total】个候选。"+selection+eligibility+effect)
    add("8.2","固定原有敞口、点差和压力路径后，各组只替换适用且通过复核的报价，其余沿用原值。"
        "换模档数按候选集统计。相对名次仅在两组共同可行的方案内比较。不同合约的最大价差可能来自不同模型，不能直接相加。"
        +selection+eligibility+effect+("部分适用报价缺少对照，换模覆盖不完整。" if any(t["partial"] for t in trials) else ""))
    if data["market_status"]=="NO_INDEPENDENT_QUOTES":
        add("8.2","本轮缺少同期、同条款的独立报价，无法计算市场定价的均方根误差（RMSE）和平均绝对误差（MAE）。"
            "上述区间衡量模型假设对估值的影响。抽样波动和离散误差也会影响结果，不能据此认定主模型最接近市场。")


def _dynamic_risk(windows, nums, add):
    add("10.2","分期保护复核假设同一窗口期现每吨等额变动，存量保护只计一次。正净敞口怕跌，负净敞口怕涨。"
        "采用原定价模型，固定条款和数量，联合改变期价与隐含波动率。各期分别看局部风险，不跨期抵销，也不能据此预测到期损益。")
    for w in windows:
        k, label = w["prefix"], w["label"]
        text = f"{label}新增前净敞口为【{k}before】。"
        text += f"按当前市场假设计入方案后为【{k}current】。" if k+"current" in nums else "当前净敞口待复核。"
        if k+"adverse" in nums:
            text += (f"在对原敞口不利的有效格点中，当期价变动【{k}move】、隐波变动【{k}vol】个百分点时，"
                     f"剩余敞口绝对值最大，有符号净额为【{k}adverse】。")
        if k+"gamma" in nums and k+"vega" in nums:
            text += (f"全网格有效点中，期价每吨变动千元对应的局部工具敏感量变化幅度最高为【{k}gamma】，"
                     f"隐波变动一个百分点对应的估值变化幅度最高为【{k}vega】，两者可能出现在不同情景。")
        if w["missing"]:
            text += "部分格点精度不足，极值仅覆盖有效点，须先复价。"
        add("10.2",text,kind="MODEL_RESULT")
        action = label
        if w["priority"]:
            action += "被模拟接口列为优先复核窗口。" if w["test"] else "被智能体列为优先复核窗口。"
        else:
            action += "应在定价进度变化时复核。"
        if k+"later" in nums:
            action += (f"若价格和隐波不变、合约未提前行权，假设首次观察完成，剔除已定价部分后净敞口为【{k}later】。")
            if w.get("growing"):
                action += "即使行情不变，剩余绝对敞口也会扩大，应核对购销定价节奏和工具剩余期限。"
        if w["reversed"]:
            action += "即期网格出现方向反转，核对工具数量与剩余订单。"
        if w["amplified"]:
            action += "部分情景的绝对敞口超过新增前，复查行权条件与覆盖比例。"
        add("11.5",action)
    add("11.5","当市场接近上述不利情景，或实际定盘、障碍状态、订单数量发生变化时，业务部门先更新未锁价量，"
        "风控再按实际观察值重估，并比较维持与调整的资金需求。情景点仅供复核，未设企业授权限额，不触发自动交易。")


def claims(view, base, extras):
    p = view.pricing_result.parameters
    nums = view.pricing_result.numeric_fields
    prefix = next(r["prefix"] for r in p["rows"] if r["id"] == p["focus"])
    scenes = {s.conditional_label:s.run_id for s in view.scenarios}
    groups = defaultdict(list)
    path = view.risk_paths[0].path_id
    def add(key, text, refs=(), kind="MODEL_INTERPRETATION"):
        ch, sub = key.split(".")
        section = f"S{int(ch):02d}.{sub}"
        anchors = list(refs)
        def ref(m):
            field = m[1].replace("@",prefix)
            if field.startswith("fact:"):
                full = field
            elif "." in field:
                scenario, field = field.split(".",1)
                full = "mr:"+scenes.get(scenario,scenario)+"."+field
            else:
                full = "mr:CALC-MULTI."+field
            anchors.append(full.removeprefix("mr:"))
            return "{{"+full+"}}"
        body = re.sub("【([^】]+)】",ref,text)
        groups[section].append(dict(section_id=section[:3], section=section,
            subsection=SECTION_TITLE[section], claim_text=body, claim_type=kind,
            anchor_refs=list(dict.fromkeys(anchors)) or [path], criticality="BLOCKING"))

    # Keep the existing comparison arithmetic and attach each finding to its topic.
    for i,key in enumerate("1.2 2.2 1.1 4.1 4.2 6.3 7.1 8.1 9.1 10.2 11.3 12.2".split(),1):
        add(key,base[i-1],kind="MODEL_RESULT")
    destinations = ["1.3 1.4","2.2 3.3","3.3 6.2","4.1 6.2","4.2 9.3",
                    "6.3","7.1","8.2 8.1","9.2 11.3","9.2 10.2","11.3 11.4","11.6 12.1"]
    for i,keys in enumerate(destinations,1):
        dest = keys.split()
        for j,text in enumerate(extras.get(i,[])):
            add(dest[min(j,len(dest)-1)],text)

    add("1.1","本次评估要回答两个时间点上的问题。销售先按联动价格结算时，锂价回落会压低收入。采购后来才锁价时，锂价反弹又会增加付款。同一轮先跌后涨的行情可能连续侵蚀两次经营贡献。把全年采购量乘以一个套保比例，会忽略销售端已经承担的反向风险，也看不见两次现金收付之间的时间差。")
    add("1.2","报告将不新增工具作为比较起点，保留台账中的【existing】原有保护。可选方案依次接受业务方向、数量和资金校验。若代表项在某条路径中损失较小，需要追问改善来自哪一期、为此放弃了多少有利价格变化，以及需要提前筹措多少现金。不同管理目标可以指向不同组合，展示顺序不能替代授权。")
    add("1.3","假设先跌后涨，保留原头寸的经营贡献为【DOWN_THEN_UP.before】，展示方案为【DOWN_THEN_UP.after】，同路径变化为【DOWN_THEN_UP.change】。反向顺序下变化为【UP_THEN_DOWN.change】。比较这两个差额，能够把保护对不利行情的作用与有利行情中的机会成本分开。")
    add("1.4","本报告只验证合成合同、模拟报价和给定资金约束下的结果。真实审批前，业务部门需确认采购量与售价联动条款，资金部门需确认可用授信和保证金追缴时点。若无法逐笔核对，应把本轮结论限于方案研究，暂停数量指定。")

    add("2.1","湖南裕能在本案例中处于锂原料采购与磷酸铁锂正极材料销售之间。企业承担的是加工价差风险。原料价格下降可能减少后续采购支出，也可能先压低按锂价联动结算的产品收入。判断议价能力需要查阅调价频率、价格基准、最低供货承诺和违约条款。现有资料支持识别产业位置，无法据此给出市场份额排名。")
    add("2.1","冻结资料列示营业收入【fact:FACT-REVENUE_100M】，成本口径金额【fact:FACT-COST_TOTAL_100M】。这些汇总数能说明业务规模，但同时包含不同产品与期间。用总成本除以某日锂价推算采购吨数，会把其他材料、人工及制造费用一并当作锂源支出，因而不能用来确定名义量。",kind="FACT")
    add("2.2","资产负债率为【fact:FACT-DEBT_RATIO】，经营现金流与收入之比为【fact:FACT-OCF_TO_REVENUE】。评估期权预付和期货追保的承受力时，应另查票据、应收账款、受限资金及未使用授信。年报给出期间汇总，套保账户却可能在客户回款前需要现金。财务比率不能直接代替日内可动用余额。",kind="FACT")
    add("3.1","若融资成本上升，库存持有成本和贸易商备货意愿可能一起变化。加工企业即使没有直接融资敞口，也可能通过供应商缩短账期、提高预付款比例承受现金压力。检验这条传导路径需要把库存周转、信用期限和采购升贴水放在同一时间轴上。现有压力情景只改变价格路径，不包含信用收缩。")
    add("3.1","进口矿价、汇率与运输时滞可能经上游冶炼成本影响国内报价。合同若已按境内人民币指数结算，外部成本变化可能已经体现在基准价格里。再次叠加同方向冲击会重复计量。缺少采购来源、币种与调价公式时，本轮只把汇率列为补充检查项。")
    add("3.2","上游检修、到港节奏和下游补库会改变可交付现货的稀缺程度。若现货先涨而远月盘面变化较小，采购端需要支付的升水上升，期货或以期货为标的的期权只能覆盖共同价格部分。反过来，去库存阶段现货先跌，也可能令销售结算价低于工具参照价。")
    add("3.2","基差上升时，方案相对基准的贡献变化为【SPOT_BASIS_UP.change】，基差下降时为【SPOT_BASIS_DOWN.change】。应把品级、交割地、运费及含税口径拆开核对。若经营端按月均价结算、工具按单日收盘定价，即便两者都参考碳酸锂，月内波动仍会留下时间基差。")
    add("3.3","销售订单取消会直接缩减近端收入敞口，却不会自动撤销已约定的衍生品义务。采购量临时减少时，原本用于限制成本的头寸可能超过实际需要。业务台账应保留订单状态、预计交付量和最后可调整日期，变更先落到对应窗口，再评估剩余工具是否仍有业务依据。")
    add("4.1","经营部门关注交付后能否维持加工贡献，资金部门关注交付前能否完成每次付款。两者可能给出不同判断。某种结构能减少极端亏损，却可能需要在现金最紧张时缴纳担保。比较时应分别查看经营底线、最大现金占用、发生日期及资金来源。")
    add("4.2","当目标冲突时，先排除超过单期业务量和明确资金限额的候选，再比较同一目标下的经营底线。若管理层只希望减少初始支出，应同时披露卖方义务和保证金敞口。若首要目标改为减少现金缺口，应重新运行相应约束，不能沿用上一轮筛选结果。")

    add("5.1","案例库只用于检验管理机制是否可借鉴。对照时先看主营材料、采购方向和价格传导安排，再核对披露口径与风险筛查状态。下列企业名称用于识别仿真档案，档案指标不能用作对这些企业真实经营状况的判断。相似度衡量特征接近程度，不能解释套保收益。")
    peer_notes = {"REFERENCEABLE":"可借鉴披露口径和逐项复核方法。若采购定价周期不同，应重新匹配期限，不能沿用对方的覆盖数量。",
                  "NOT_REFERENCEABLE":"该记录受筛查条件限制。即使业务特征接近，也应先查明名义额口径和披露缺口，不能照搬其操作。",
                  "BACKGROUND":"仅作行业背景。现有材料不足以把该记录中的操作归因于特定风险，无法据此判断工具优劣。"}
    for peer in p["peers"]:
        k = peer["prefix"]
        metrics = ("期末与期内口径分别为【"+k+"c1】和【"+k+"c2】。" if k+"c1" in nums and k+"c2" in nums else "缺少可比名义额口径。")
        add("5.1",peer["name"]+"仿真档案与目标案例的相似度为【"+k+"score】。"+metrics+peer_notes[peer["use"]],
            ["case:"+peer["case_id"]],"CASE_CONCLUSION")
    add("5.2","可迁移的是检查顺序。先用业务合同确认哪一段价格变动由企业承担，再用存续合约抵减已有保护，最后核对授权范围。披露较完整的案例有助于检查期内累计交易和期末未平仓余额是否分列。若把累计交易额直接当成余额，会把滚动续作误读为更大的存续风险。")
    add("5.2","本组对照没有可核验的逐日成交价、现金流路径和未套保反事实。不能把筛查通过解释为套保有效，也不能把低配置直接认定为经营失误。企业可能通过长协锁价或销售联动转移风险。只有取得同期间的实货合同和资金流水，才有条件比较实际保护成本。")

    add("6.1","近端销售端的损失来自价格回落，保护需要在价格下行时增加价值。远端采购端的损失来自价格抬升，保护需要在价格上行时增加价值。买入看跌与卖出看跌在下跌时承担相反结果。复核时应先写清标的、方向和权利义务，再讨论权利金是否节省。")
    for key, role in (("near","近端销售"),("far","远端采购")):
        window = next(w for w in p["periods"] if w["key"]==key)
        tool = "、".join(window["names"]) or "未新增工具"
        add("6.1",f"{role}窗口对应{tool}。在【{key}】净敏感量中，新增合约名义量为【{key}_added】，尚有【{key}_gap】没有新增名义覆盖。若工具带有触发或平均观察条件，还需比较实际赔付对业务价格的响应。")
    add("6.3","展示方案距权利金上限尚余【@premium_room】，距固定情景资金上限尚余【@peak_room】。两项余量不能合并使用。若交易对手提高担保比例，或分期付款改为一次预付，仍需逐日重算资金占用后再判断资格。")

    add("7.1","条款复核按同一笔业务归组。先确认工具的参考合约和业务定价指数，再核对观察日、到期日与结算方式。两条腿共用一笔业务数量时，名义量只计一次；估值与现金支出仍按每条腿的方向分别记录。下表使用带符号的模拟单价，负值表示卖出腿收取的报价。")
    add("7.2","执行价决定权利开始具有到期内在价值的位置，触发价约束路径相关权利何时生效。两者都不能直接当作采购的最终含费成本。若条款要求指定日期观察，即使盘中价格越过障碍，仍需按合同约定的观察价格判断。报价和模型估值的差额也需与手续费、价差和流动性成本分开。")
    for leg in p["contracts"]:
        k = leg["prefix"]
        detail = "按入场价逐日盯市，资金压力可能早于现货结算。" if leg["model"]=="LINEAR_FUTURE" else (
            "卖出腿收取权利金并承担履约义务，价格越过不利一侧时会让渡经营端的收益。" if leg["name"].startswith("卖出") else
            "买入腿要先支付权利金，若到期不满足赔付条件，仍承担这笔支出。")
        if leg["barrier"]:
            detail += f"障碍水平为【{k}barrier】，按约定的【{k}obs】个观察日判断是否敲入。未敲入时不能按普通期权估算赔付。"
        elif leg["observations"]:
            detail += f"结算依赖【{k}obs】个观察日的记录，最后一天的价格无法单独确定平均值。"
        add("7.2",leg["product"]+"的"+leg["name"]+f"腿，参考远期价【{k}forward】，执行或入场价【{k}strike】，单位模型价值【{k}theory】，模拟单价【{k}premium】。"+detail)
        if leg["barrier"]:
            down = leg["barrier"]=="DOWN_IN"
            direction = "最低" if down else "最高"
            for scene, hit in leg["triggered"].items():
                conclusion = ("观察条件已经满足，实际赔付仍取决于到期价与执行价的关系。" if hit else
                              "观察日未触及障碍，即使实货已经出现不利变动，工具也不产生敲入赔付。")
                add("7.2",NAMES[scene]+f"路径中，{leg['product']}在指定观察日的{direction}价格为【{k}{scene}_extreme】，障碍为【{k}barrier】，到期标的价为【{k}{scene}_end】。"+conclusion)
            add("7.2","入账时应把观察记录和到期计算分开保存。业务计价取决于合同约定的定价窗口，障碍合约却只采纳指定观察日。若价格在两次观察之间急跌后回升，期间的销售均价可能已经下降，期权仍可能没有敲入。这类时间错配无法单靠提高名义覆盖量消除。")
        if all(k+g in nums for g in ("vega","theta","rho")):
            add("10.1",leg["product"]+"的"+leg["name"]+f"腿，在其他输入不变时，波动率上升一个百分点的估值影响为【{k}vega】，时间前进一个自然日的影响为【{k}theta】，年化贴现率上升一个百分点的影响为【{k}rho】。各项均为独立扰动，合并冲击应另行估值。")
    if not p["contracts"]:
        add("7.2","本次展示的基准没有新增合约，因此不存在新增执行价和权利金支付安排。原有保护的到期处理仍须依据历史成交确认书，不能用备选产品的示意报价替代。")

    add("8.1","估值日现货参考为【spot】，期货参考为【future】。各期初始远期价格按仿真合约月份分别设定。历史主连换月可能出现非经营性的价格跳变，估值复核应先检查合约拼接、缺失交易日和收盘时点，再把相同日期的现货与期货观测配对。")
    if p["model"]=="READY":
        add("8.1","条件波动模型使用【pairs】组成对历史残差。主样本模拟【paths】条路径，在相同历史窗口内重采样以保留现货与期货之间的共同变化。结果随历史区间和残差抽样而变，不能覆盖样本外的交割异常、交易暂停或信用冲击。")
    add("8.2","估值所用的波动率和情景模拟所用的条件波动率回答不同问题。前者影响今天为某项权利支付的理论成本，后者用来研究期间价格与资金占用的可能分布。若把历史波动直接当成可以成交的隐含波动率，可能系统性低估流动性紧张时的买入成本。")
    if p.get("pricing_disclosure"):
        _model_risk(p,nums,add)
        check = p.get("pricing_check",{})
        if check.get("barrier_integral"):
            add("8.2","将全部适用期权切换为正态模型后，共同可行的方案有【pricing_common】个，新增【pricing_added】个，退出【pricing_removed】个。"
                "主估值组和正态组的障碍腿均改用相同观察日的数值积分复核后，新增【pricing_integral_added】个，退出【pricing_integral_removed】个。"
                "临界方案应同时核对抽样误差和预算余量。")
    elif p.get("pricing_check"):
        check = p["pricing_check"]
        decision = "有管理视角的首选发生变化。" if check["switched"] else "各管理视角的首选均未改变。"
        scope = "部分期权无法复核，保留原定价。" if check["partial"] else ""
        effect = "展示方案的理论净值变化为【pricing_delta】。" if check["affected"] else "展示方案没有替换定价的期权。"
        if not check["feasible"]:
            effect += "换模后该方案不再符合预算要求。"
        audit = ("两组障碍期权改用离散积分复核后，新增【pricing_integral_added】个，退出【pricing_integral_removed】个。"
                 if check.get("barrier_integral") else "")
        extra = ("另有【pricing_groups】组使用仿真假设，只替换条款适用且复核通过的报价。各组可行方案为【pricing_low】至【pricing_high】个，"
                 "其中【pricing_switch】组改变了至少一个视角的首选。" if check.get("extended") else "")
        add("8.2","主估值沿用对数正态期货模型。对照组按相同期限的平值期权价格匹配正态波动率，重算期权报价与预算。"
            +scope+"两组共同可行的方案有【pricing_common】个，其中【pricing_changed】个防护名次变化。新增可行方案【pricing_added】个，退出【pricing_removed】个。"
            +decision+effect+audit+extra+"路径估值含抽样误差。缺少同期独立报价，无法据此判断哪种模型更接近市场。")
    else:
        add("8.2","普通欧式权利可按期货期权模型估值，美式条款还需比较提前行权与继续持有的价值。平均价和障碍条款要求在路径上逐日记录观察结果。估值模型必须服从确认书中的行权和结算安排。报价、观察频率或敲入规则改变时，应重新校准并保留版本。")

    for key, scenario, influence in (("9.1","UP","远端原料付款增加，近端销售收入也可能抬升。先确认销售增收能否在采购付款前到账，再判断工具收益是否足以缓解付款压力。"),
                                     ("9.2","DOWN","近端联动销售承压，后续采购可能受益。若存在卖出的看跌腿，低价采购的部分好处会被履约支出抵销。")):
        add(key,NAMES[scenario]+f"时，原有保护下的贡献为【{scenario}.before】，展示方案为【{scenario}.after】，两者相差【{scenario}.change】，新增资金峰值为【{scenario}.funding】。"+influence)
    add("9.3","近端未新增覆盖量为【near_gap】，远端为【far_gap】。这是按合同数量得到的差额，并不等于某一时点的价值敏感度。即使名义量全覆盖，期权处于虚值或尚未敲入时也可能只抵消很小一部分业务损失。未覆盖量应按结算窗口分别登记，不能相减后只报净数。")
    add("9.3","实际对账时，应分别列出销售结算、原料付款、权利金、保证金和衍生品结算净额。保证金划拨改变可用现金，但不能在经营损益里重复扣除。表中贡献变化已经以原有保护为比较基准，后续复核不得再把已有期货的盈亏作为新增改善计入。")

    add("10.1","德尔塔表示头寸对对应月份期货价格的小幅变动有多敏感。负值意味着标的下跌时工具价值倾向上升，正值则相反。伽马跟踪这项敏感度随价格变化的速度。买入腿与卖出腿可能部分抵销，但若参考月份、观察状态或结算窗口不同，合计值会掩盖局部风险。")
    add("10.1","维加描述隐含波动率上移一个百分点的估值变化，西塔关注时间推移一个自然日的影响，利率敏感度衡量折现条件改变的影响。表中数值按整条头寸列示，已计入方向和数量。空缺代表未取得可核验估计，不能按零处理。")
    for leg in p["contracts"]:
        k = leg["prefix"]
        if k+"delta" in nums:
            text = f"局部价格敏感量为【{k}delta】。"
            if k+"gamma" in nums:
                text += f"标的每吨上移一千元时，敏感量的一阶变化估计为【{k}gamma】。"
            text += "这一近似只适用于估值点附近，跨越执行价或观察边界时应重新估值。"
        else:
            text = "本轮缺少稳定的价格敏感度估计。应先检查步长、样本误差和触发条件，暂不依据该腿的局部指标调整数量。"
        add("10.1",leg["product"]+"的"+leg["name"]+"腿，"+text)
    if p.get("dynamic_windows"):
        _dynamic_risk(p["dynamic_windows"], nums, add)
    else:
        add("10.2","复验可先固定远期曲线，仅改变隐含波动率，再保持波动率不变、缩短剩余期限。若两种扰动同时发生，局部敏感度简单相加可能漏掉交互影响。路径型产品还应核对已发生的观察记录，跨过敲入边界后继续使用此前估计会错误描述剩余保护。")
    add("11.1","进入仿真指定前，采购与销售分别确认尚未锁价的订单、指数来源和最后定价日。财务根据实际到账日排出现金日历，风控独立复核支付方向和净敏感量。任何一项不一致，都应把该笔业务退回相应部门核实，避免按历史计划量继续办理。")
    add("11.1","若订单分批确认，可以按已核实的业务批次分别记录拟覆盖数量。集中办理便于核价，但更依赖单日市场深度。分批办理分散报价时点，却增加交易记录和剩余数量核对工作。选择哪种安排应取决于实货确定程度、最小交易单位和可用额度。")
    add("11.2","到期前先核对业务是否按原计划结算。业务已经定价时，续作可能引入新的方向性风险。若业务延后，应查明延期数量、原工具终止成本、新窗口基差和两笔保证金重叠时段，再比较保留、调整或结束原关系的后果。")
    add("11.2","对有观察日的工具，延期后不能把已完成的观察结果直接移到下一份合约。应保存原观察序列、缺失日处理办法和结算确认书。新合约需独立确认价格来源与观察安排，旧合同的履约义务在正式解除前仍占用额度。")
    add("11.4","每日记录两期净敏感量、未覆盖量、基差、估值与剩余授信。对临近执行价或观察日的合约，另列下一次观察时间、价格来源和触发前后可能发生的现金变化。若业务数据延迟，应保留上一次核对时间并标注缺口，避免把陈旧余额展示为当日可用额度。")
    add("11.5","当现金预测超过可用额度时，先确认到账时间和担保条款，再按业务影响比较缩小规模、改用其他结构或暂缓新增的结果。资金部门需记录冲击发生日、额度来源和剩余缺口；没有落实资金来源前，不能按期末预计收益抵减当日追保。")
    add("11.5","当价格触及观察边界、订单取消或指数停发时，应保留原始行情和合同依据，冻结受影响部分的新增指定。待交易对手确认观察结果、业务部门确认剩余数量后，再运行压力测试和独立估值。解除预警需要记录原因、复核人及恢复使用的数据版本。")
    add("11.6","业务人员负责证实订单和定价方式，交易经办人员保留询价与确认记录，风险岗位独立复核模型、方向和额度，会计岗位核对指定文件与有效性测试。审批记录应能区分方案提出人和最终复核人。工作台中的仿真账号只用于演练，不授予真实业务权限。")
    add("12.1","本次研究以冻结年报和历史行情说明企业背景，以合成购销合同、已有期货和模拟报价衡量经营效果。所有预算、数量与业务窗口均属于试验条件。缺少真实订单、可成交报价或完整担保条款时，不能把表内金额列作企业实际持仓、可用额度或正式公允价值。")
    add("12.2","固定情景没有概率权重，样本内最差值不是最大可能损失。若出现跳空、涨跌停、保证金标准突变或对手方违约，实际资金压力可能超过表中峰值。核验引用只能证明数字能回到本轮材料，不能证明输入假设一定成立。后续使用应保留原始合同、行情时间、计算版本和复核轨迹。")
    rec = p.get("recommendation")
    if rec:
        def position(key):
            row = next(r for r in p["rows"] if r["id"]==rec[key])
            return "、".join(x["name"]+"【"+x["quantity"]+"】" for x in row["parts"]) or "保留原有保护"
        backup = "备选为"+position("backup")+"。" if rec["backup"] else "本轮只有基准可行。"
        status = ("未作人工指定，按模型首选展示，不建立套期关系。" if p["selected"] is None else
                  "人工指定与模型首选一致。" if p["selected"]==rec["primary"] else
                  "人工指定与模型首选不同，后续合约与情景按人工指定展示。")
        add("1.2","模型侧重"+rec["priority"]+"，首选为"+position("primary")+"。"+backup+status)
        warning = ("另有【ai_stronger】个可行方案在最差经营贡献、权利金和资金峰值上均不差且至少一项更好。"
                   "应核对额外的期限、覆盖与条款要求能否支持这一取舍。" if rec["dominated"] else "")
        if rec["breached"]:
            warning += "首选在部分换模组下超限，采纳前需重核预算。"
        origin = {"DESIGN":"首选来自模型设计。","COVERAGE":"首选由模型从覆盖检查发现的遗漏项中补选。",
                  "BASELINE":"模型建议不新增保护。"}[rec["source"]]
        add("6.3",("初稿未产生可行新增组合，模型已根据淘汰原因调整。" if rec["revised"] else "")+
            "模型提交【ai_structures】组结构。按数量展开、定价和检查约束后，覆盖【ai_passes】个可行新增组合，"
            "全空间核对另发现【ai_extras】个可行新增组合。"+origin+"首选在固定情景防护排序中列第【ai_rank】位。"
            "程序参照为"+position("reference")+"。"+warning)
    _diagnostics(p, nums, add)
    if set(groups) != set(SECTION_TITLE) or any(len(rows)<2 for rows in groups.values()):
        raise ValueError("研究小节覆盖不足")
    return [c for key in SECTION_TITLE for c in groups[key]]

def _diagnostics(p, nums, add):
    add("2.2","把每笔收支先按合同参考价入账，可得起始经营贡献【fixed_margin】。随后只对浮动条款逐笔计算与参考价的差额。销售端调价计入收入，采购端调价反向计入成本，已有期货单独列示。这样可以区分企业原有加工收益、锂价变化与新工具带来的增减，避免将整笔销售回款当作可承受亏损的缓冲。")
    labels = {"DEFERRED":"延期采购批次","INVENTORY":"库存批次","REPLENISH":"补库批次","EXISTING":"存量头寸"}
    for item in p["business"]:
        k = item["prefix"]
        title = labels.get(item["batch"],"业务批次")+"的"+item["kind"]
        if item["basis"] == "FIXED":
            note = ("库存已按历史成本计入，价格回落不会再次降低这批货的采购付款。若销售仍按浮动价结算，库存就承担了下跌损失。"
                    if item["kind"]=="固定库存成本" else
                    "销售端已经锁价，原料上涨无法自动转嫁给买方。只要采购尚未定价，这笔业务的毛利仍随成本上升而收窄。")
            add("2.2",title+f"按带符号金额【{k}fixed】计入。"+note)
        else:
            basis = "现货" if item["basis"]=="SPOT" else "对应月份期货"
            add("3.3",title+f"以{basis}为基准，参考价【{k}ref】，按【{k}days】个定价日取值，对价格的带符号敏感量为【{k}qty】。"+
                {"浮动销售收入":"价格上涨时联动收入增加，已经完成定价的日期不再受后续价格影响。跟踪剩余风险时，应逐日扣除已经确定的权重。",
                 "浮动采购成本":"价格上涨时采购支出增加。即使使用同月期货，也需要确认实货开票日与期货结算日是否相同，否则中间的价格变化会留下损益差额。",
                 "已有期货":"这笔历史保护已经进入所有候选方案的比较起点。若存量头寸提前平仓，应先修订台账，再重新计算可新增数量。"}[item["kind"]])
    add("4.1","经营目标为【target】，展示方案在固定情景中距离目标的最大缺口为【worst_target_gap】，以贡献跌破零为口径的最大亏损为【max_loss】。前一指标衡量经营计划偏差，后一指标衡量是否侵蚀本金。把未达目标的金额全部当作需要当天补缴的保证金，会混淆盈利考核与支付能力。")
    add("4.2","对展示方案，最差经营贡献出现在"+NAMES[p["worst_scene"]]+"。这一判断取决于所列冲击幅度及发生次序。采购与销售条款改变时，即使价格路径完全相同，最差情景也可能转换。重新比较应先冻结同一版业务台账和预算，再同时重算基准和备选方案，避免把业务变化误判为工具改善。")
    add("5.2","案例的可迁移性可用两项反事实检查。若把案例中的销售调价周期换成本企业的周期，原先同时结算的收入和支出是否仍能相互抵销。若把案例中的资金安排换成本企业的授信条件，遇到相同追缴要求时能否按时付款。任一项缺乏可核实条款，就只保留风险识别方面的启发，不据此设定交易数量。")
    add("6.2","名义覆盖应随实货状态更新。销售合同若提前完成部分均价观察，未决价格的权重就会下降，按原数量保留全部保护可能出现超额。采购若分批改用固定报价，只有剩余浮动部分可以继续与原工具配对。平仓和变更也会产生费用，需在同一报价时点比较继续持有与调整后的净结果。")
    for move in p["moves"]:
        k = move["prefix"]
        period = "近端销售" if move["near"] else "远端采购"
        add("10.2",f"仅将{period}的数量从【{k}old】改为【{k}new】，最差经营贡献变为【{k}worst】，较展示方案变化【{k}difference】。资金峰值变为【{k}peak】，较原方案变化【{k}cash】。"+
            ("该试算通过固定约束，仍须比较额外保护是否值得占用相应现金。" if move["eligible"] else
             "这一数量未通过固定约束，试算只用于解释边界，不进入合格方案。"))
    if p["moves"]:
        add("10.2","数量试算按实际交易单位改变单个窗口，其余条件保持不动。差额包含最差情景可能发生切换的影响，因此不能把相邻数量的改善额直接乘以计划增量。若同时调整两个窗口，资金占用还可能在同一天叠加，需要重新计算整个组合。")
    add("7.1","在价格持平的路径上，展示方案相对原有保护的成本为【flat_cost】，预算中计入的净付权利金为【@premium】。前者取自经营贡献差额，后者用于检验初始支付约束。交易费用、期末结算与资金成本的计量时点各异，复核时应从报价单出发逐项核对，不能把两笔金额直接相加。")
    for chapter, scene, note in (
        ("9.1","UP","同向上涨时，销售端和采购端相互缓冲的程度取决于定价量与时间权重。仅看采购端的最高付款会遗漏联动收入。"),
        ("9.1","DOWN_THEN_UP","先跌后涨会先压低销售定价，再推高原料成本。这时即使末日价格与单边上涨相近，已经锁定的低价销售也不能在期末补回。"),
        ("9.2","DOWN","下跌降低采购成本，同时压低浮动销售收入。判断组合是否值得保留，需要对照下行时让渡的采购收益和反转时取得的保护。"),
        ("9.2","UP_THEN_DOWN","先涨后跌可能同时抬高先期销售收入和降低后期采购支出。若工具在这条路径出现支出，应同时列出经营端的有利变化再解释机会成本。"),
        ("9.3","SPOT_BASIS_UP","现货相对期货走强时，按现货定价的销售与采购都会受到影响。期货端即使没有变化，经营端也可能留下无法由同月工具抵销的差额。"),
        ("9.3","SPOT_BASIS_DOWN","现货相对期货走弱时，应检查供应商结算指数、产品调价指数与工具标的之间的差异。增加期货数量无法单独消除指数错配。")):
        add(chapter,NAMES[scene]+f"路径上，相对合同参考价，销售收入对贡献的影响为【{scene}_sales】，采购成本的影响为【{scene}_cost】，存量工具的影响为【{scene}_existing】。在这三项之外，新增组合净影响为【{scene}.change】，最终贡献为【{scene}.after】。"+note)
    if "repeat_p95_liquidity" in nums:
        add("8.1","在相同校准区间重新抽样，主样本经营贡献未达目标的比例为【main_contribution_shortfall_frequency】，复验样本为【repeat_contribution_shortfall_frequency】。两组样本尾部平均缺口分别为【main_tail_shortfall】和【repeat_tail_shortfall】。前者比较未达标的频度，后者比较不利路径下缺口的深度，两项指标可能朝不同方向变化。")
        add("8.2","主样本平均成本为【main_expected_cost】，复验样本为【repeat_expected_cost】。两次计算共用历史资料，差异只反映抽样扰动的一部分。即使平均成本接近，也无法据此证明价格过程在供需结构改变后仍然适用。模型复核应另行检查极端行情持续时间、期现相关性与合约换月的影响。")
        add("11.4","主样本资金占用的百分之九十五分位为【main_p95_liquidity】，复验样本为【repeat_p95_liquidity】，对应超预算频率分别为【main_liquidity_over_budget_frequency】和【repeat_liquidity_over_budget_frequency】。资金部门应把分位金额和可调度额度【cap】放在同一日历上核对。分位金额未覆盖的尾部路径仍可能需要额外现金。")
    add("11.5","若实货价格已锁定而工具继续存续，应立即核对是否仍有同方向、同期限的剩余风险可供匹配。在业务和风控共同确认前暂停扩大头寸，记录原合同状态、解除报价和继续持有的最坏结果。恢复办理时应注明触发原因及处置对剩余额度的影响。")
    add("11.6","交接给会计复核的记录应能从每个指定关系回到对应订单、工具确认书与数量依据。多腿组合逐腿保存报价和估值，但同一业务不能重复指定。报告文字发生修改后，还需区分仅修订表述和变更定价依据两类情况，后者须重新计算并生成新版本。")
