"""Deterministic report for the opt-in, local multi-batch comparison."""
import re
from decimal import Decimal

TYPE = "SYNTHETIC_MULTIBATCH"
TITLES = {f"S{i:02d}": title for i, title in enumerate((
    "评估摘要", "企业资料与风险识别", "期限错配与分期敞口", "预算与结构约束", "比较方法与适用范围",
    "候选方案与保护代价", "本轮展示与仿真指定", "历史行情与估值口径", "固定情景下的经营贡献",
    "情景敏感性", "补充风险评估与资金复核", "会计交接与使用限制"), 1)}
NAMES = {"FLAT":"价格不变","UP":"持续上涨","DOWN":"持续下跌","UP_THEN_DOWN":"先涨后跌",
         "DOWN_THEN_UP":"先跌后涨","SPOT_BASIS_UP":"现货基差上升","SPOT_BASIS_DOWN":"现货基差下降"}
VIEWS = {"protection":"控制极端亏损", "premium":"降低权利金", "liquidity":"降低资金峰值"}


def validate(view):
    pricing = view.pricing_result
    params, nums = pricing.parameters, pricing.numeric_fields
    rows = params["rows"]
    ids = {r["id"] for r in rows}
    if (len(ids) != len(rows) or "BASELINE" not in ids or params["focus"] not in ids or
            params["selected"] not in (None, params["focus"]) or
            len(view.scenarios) != len(NAMES) or {s.conditional_label for s in view.scenarios} != set(NAMES)):
        raise ValueError("比较集或指定方案不完整")
    for r in rows:
        prefix = r["prefix"]
        if (nums[prefix+"peak"].value > nums["cap"].value or
                nums[prefix+"premium"].value > nums["premium_cap"].value):
            raise ValueError("比较项超预算")
        if r["id"] == params["focus"]:
            if (min(s.numeric_fields["after"].value for s in view.scenarios) != nums[prefix+"worst"].value
                    or max(s.numeric_fields["funding"].value for s in view.scenarios) != nums[prefix+"peak"].value):
                raise ValueError("展示项压力摘要不匹配")
        if r["id"] == "BASELINE" and min(s.numeric_fields["before"].value for s in view.scenarios) != nums[prefix+"worst"].value:
            raise ValueError("基准不匹配")
    for s in view.scenarios:
        f = s.numeric_fields
        if abs(f["after"].value - f["before"].value - f["change"].value) > Decimal("0.01"):
            raise ValueError("方案与基准贡献不平")


def claims(view):
    validate(view)
    p = view.pricing_result.parameters
    row = next(r for r in p["rows"] if r["id"] == p["focus"])
    def description(r):
        return "，".join(x["name"] + "【" + x["quantity"] + "】" for x in r["parts"]) or "不新增套保"
    def ref(key):
        return "【" + row["prefix"] + key + "】"
    chosen = ("未指定会计方案，仅生成比较报告。" if p["selected"] is None else
              "本轮明确保留基准，不新增套期关系。" if p["selected"] == "BASELINE" else
              "本轮明确指定该方案参与隔离账簿演练。完成报告核验后，另按期后资料核算。")
    recommendation = p.get("recommendation", {})
    def roles(r):
        labels = [VIEWS[v] for v in r["views"]]
        if r["id"]=="BASELINE":
            labels.append("比较基准")
        for k,label in (("primary","模型首选"),("backup","模型备选"),("reference","程序参照")):
            if recommendation.get(k)==r["id"]:
                labels.append(label)
        return "、".join(labels) or "敏感性对照"
    overview = "。".join(roles(r) + "对应" + description(r)
                         for r in p["rows"])
    sensitivity = ("逐条移出评分情景，移出" + "、".join(NAMES[s] for s in p["sensitivity"]) +
                   "会改变程序参照。" if p["sensitivity"] else "逐条移出评分情景后，程序参照保持不变。")
    model = ("随机样本不改变程序参照排序。以【target】为目标，最差【tail】路径的平均缺口为" + ref("gap") +
             "，新增资金需求的第九十五百分位为" + ref("pctl") + "，主样本资金超限频率为" + ref("frequency") +
             "。同一历史样本换种子复测，频率不能当作实际概率。" +
             ("样本出现资金超限，需复核资金安排。" if row["risk"] == "REVIEW" else "样本内未观察到资金超限。")
             if p["model"] == "READY" else
             ("已关闭随机评估。" if p["model"] == "DISABLED" else "模型校准不可用。") +
             "未计算随机资金超限频率，不能据此推断不存在超限风险。固定情景资金上限为【cap】。")
    risk = {"hit":"年报比例触及风险筛查线，需核对业务与持仓。",
            "clear":"年报比例未触及风险筛查线。", "unknown":"现有资料不足以判定风险筛查结果。"}[p["red_line"]]
    texts = [
        "本次以湖南裕能为业务原型，使用合成分期台账。共比较【total】个候选，符合约束的有【allowed】个。"
        "当前展示" + description(row) + "，最差经营贡献为" + ref("worst") + "。" + chosen,
        "碳酸锂价格影响采购支出和联动销售收入。按冻结年报资料复算，期末衍生品名义金额与成本之比为【end_ratio】，"
        "期内购入名义金额与成本之比为【bought_ratio】。" + risk + "上述比例只用于风险识别，未用于推算实际持仓。",
        "浮动采购为【purchases】。销售与采购的定价窗口不同。近端在七月结算，净敏感量为【near】，价格下跌不利。"
        "远端在八月结算。计入已有【existing】期货保护后，剩余【far】，价格上涨不利。两期不能直接抵销。",
        "新增资金上限为【cap】，权利金上限为【premium_cap】，各期新增数量不超过净敏感量的【max_cover】。"
        "领口的买入和卖出腿合并计算保护数量。资金需求按日合计，未假设跨头寸抵销。",
        "防护视角先比较最大亏损与极端组平均亏损，效果相同时考虑复杂度和成本。低资金与低权利金视角要求改善基准最差贡献，"
        "缺少改善时保留基准。经营目标为【target】，目标缺口与经营亏损分开衡量。",
        overview + "。下表列出固定情景结果。资金峰值与权利金均为新增口径。",
        "展示方案为" + description(row) + "，权利金预算占用为" + ref("premium") + "，压力资金峰值为" + ref("peak") +
        "。" + chosen + " 期货按涨跌结算，期权按执行价、观察条件及到期条款计算，领口同时包含权利和义务。",
        "下图截至估值日。案例使用主力连续行情代理两个月份的变动，保留合成初始月差。期权隐含波动率、报价与交易条件为仿真假设。"
        "期后行情不参与确定【allowed】个可行方案。",
        "基准保留已有保护。经营贡献包括台账中的销售收入、锂源成本和套保净损益。正向变化表示相对基准改善，"
        "负向变化代表机会成本。展示方案最差贡献为" + ref("worst") + "。",
        sensitivity + "检验保持原预算与资格集合不变。相邻吨数试算仅用于局部检查，当前分期上限为【max_cover】。",
        model,
        chosen + " 工具价值变动与对应业务变动独立核算，压力结果不能用于制证。案例仅用于本地仿真，"
        "应复核合同、资金来源及风险限额。模拟资金上限【cap】不能视为真实企业额度。",
    ]
    # Historical pairs must reproduce their original short report on re-opening.
    from . import research
    if research.enabled(view):
        return research.claims(view, texts, _analysis(view, p, row, description))
    extra = _analysis(view, p, row, description) if p.get("narrative_version") == "analysis-v2" else {}
    output = []
    for i, text in enumerate(texts, 1):
        for paragraph in [text, *extra.get(i, [])]:
            output.append(_claim(view, i, paragraph))
    return output


def _claim(view, i, text):
    refs = []

    def replace(match):
        field = match[1]
        ref = field if "." in field else view.pricing_result.run_id + "." + field
        refs.append(ref)
        return "{{mr:" + ref + "}}"

    return dict(section_id=f"S{i:02d}", claim_text=re.sub("【(.*?)】", replace, text),
                anchor_refs=refs, claim_type="MODEL_RESULT", criticality="BLOCKING")


def _analysis(view, params, focus, description):
    """Explain the actual trade-offs of this run without introducing new estimates."""
    rows = params["rows"]
    base = next(r for r in rows if r["id"] == "BASELINE")
    scenarios = {s.conditional_label: s for s in view.scenarios}

    def field(row, key):
        return "【" + row["prefix"] + key + "】"

    def value(s, key):
        return s.numeric_fields[key].value

    def scenario(s, key):
        return "【" + s.run_id + "." + key + "】"

    def label(s):
        return "“" + NAMES[s.conditional_label] + "”"

    worst = min(view.scenarios, key=lambda s: value(s, "after"))
    unprotected = min(view.scenarios, key=lambda s: value(s, "before"))
    best_change = max(view.scenarios, key=lambda s: value(s, "change"))
    low_change = min(view.scenarios, key=lambda s: value(s, "change"))
    peak = max(view.scenarios, key=lambda s: value(s, "funding"))
    flat = scenarios["FLAT"]
    baseline = focus["id"] == "BASELINE"
    downside = ("最差情景下仍有经营亏损，需结合结算日现金流评估承受能力。"
                if value(worst, "after") < 0 else "固定样本内最差贡献未低于零，样本外仍可能发生亏损。")
    effect = ("本轮展示基准本身。各情景的贡献变化均为零，原有风险仍由业务与存量保护共同承担。"
              if baseline else
              "改善幅度最大的一组结果出现在" + label(best_change) + "，相对基准变化为" + scenario(best_change, "change")
              + "。相对变化最低的是" + label(low_change) + "，变化为" + scenario(low_change, "change")
              + ("。这部分让渡是获得其他情景保护的机会成本。" if value(low_change, "change") < 0 else "。仅凭这些情景不能排除其他路径上的机会成本。"))
    alternatives = []
    for r in rows:
        if r["id"] in (focus["id"], base["id"]):
            continue
        purpose = "、".join(VIEWS[k] for k in r["views"]) or "敏感性复核"
        alternatives.append("从" + purpose + "角度看，" + description(r) + "对应的最差经营贡献为"
                            + field(r, "worst") + "，资金峰值为" + field(r, "peak")
                            + "，权利金占用为" + field(r, "premium") + "。")
    if not alternatives:
        alternatives.append("本轮没有其他独立代表项。预算与覆盖比例共同限制了可比较的范围，不能由此推断市场上没有其他结构。")
    terms = []
    for part in focus["parts"]:
        name = part["name"]
        mechanism = next((text for key, text in [
            ("障碍", "保护取决于观察路径。应按条款核对触发水平和观察频率，比较触发前后是否仍能覆盖不利变动。"),
            ("领口", "买入腿限制不利变动，卖出腿同时限制有利行情中的收益。压力测试须计入卖出腿的履约和资金要求。"),
            ("亚式", "结算依赖观察期均价。若采购或销售按单日定价，均价与实际结算价的偏差会留下风险。"),
            ("美式", "可行权窗口与业务付款日可能不同。应核对提前行权后的资金安排及剩余业务期间的风险。"),
            ("期货", "价格变动会带来逐日结算现金流。即使到期抵销较好，期间的保证金需求也可能先于业务回款。"),
        ] if key in name), "保护受行权价与到期条件约束。需要核对结算方向、报价有效期和业务实际定价窗口。")
        terms.append(name + "覆盖【" + part["quantity"] + "】。" + mechanism)
    if not terms:
        terms.append("本轮只保留已有保护。现有期货覆盖远端的一部分成本上涨风险，近端联动销售的下跌风险仍需单独跟踪。")
    up, down = scenarios["UP_THEN_DOWN"], scenarios["DOWN_THEN_UP"]
    basis_up, basis_down = scenarios["SPOT_BASIS_UP"], scenarios["SPOT_BASIS_DOWN"]
    funding = ("按模拟路径排序，新增资金的高分位估计为" + field(focus, "pctl") + "，固定情景峰值为"
               + field(focus, "peak") + "。前者描述样本分布，后者只取预设路径中的最大值。"
               + ("样本出现超限，需核查可动用资金、追加保证金时点和授信到账速度，并在缩减覆盖量后重新测算。"
                  if focus["risk"] == "REVIEW" else "仍应核对实际授信到账时点，尤其关注业务现金流入滞后于工具结算的情况。")
               if params["model"] == "READY" else
               "目前可核对的资金压力以固定路径为限，展示方案峰值为" + field(focus, "peak")
               + "。缺少路径分布时无法判断尾部资金需求，不能把未测算的指标当作零。")
    return {
        1: ["保留现有保护时，最差经营贡献为" + field(base, "worst") + "，出现在" + label(unprotected)
            + "。展示方案的低点出现在" + label(worst) + "，对应贡献为" + scenario(worst, "after")
            + "。比较低点可以判断经营底线，逐情景差额则用来识别保护的代价。" + downside,
            "本轮需要同时核对经营结果和资金时点。展示方案在固定路径中的新增资金峰值为" + field(focus, "peak")
            + "，预算为【cap】。若资金先于业务回款占用，应按对应日期复核可用额度。"],
        2: ["期末比例【end_ratio】反映时点规模，期内比例【bought_ratio】反映一段时间的累计购入。滚动续作会影响累计口径，不能将二者相加，也不能用名义金额直接估算损失。",
            "从采购到销售，成本与售价可能在不同日期锁定。若销售调价晚于采购定价，原料上涨会先挤压经营贡献。需要用购销合同、定价公式及结算记录核实传导路径。本轮只使用合成台账中的【purchases】浮动采购。"],
        3: ["近端【near】净敏感量对应销售收入下行风险，远端【far】对应采购成本上升风险。把两个方向直接轧差，会掩盖前一期已经结算、后一期仍受价格影响的时间窗口。",
            "远端计算已经计入【existing】已有保护。核对新增数量时应从剩余敞口出发，避免再次扣减。若采购延期或销售调价提前，须先重建分期台账，再评价当前组合。"],
        4: ["权利金预算【premium_cap】约束初始支出，新增资金上限【cap】约束期间的现金占用。两项应分别核对。权利金较低的结构仍可能在卖出腿履约或追加保证金时产生资金压力。",
            "覆盖比例按单期剩余风险检查，比例上限为【max_cover】。同一领口中的两条腿作用于同一批业务，逐腿累加数量会高估保护范围。不同结算窗口则需分别检查数量和方向。"],
        5: ["比较从【total】个候选开始，先检查数量、资金与权利金约束，再对【allowed】个可行候选进行排序。下文保留不同目标的代表项，重复入选的组合只列一次。未列出的候选不等于全部被否决。",
            "经营贡献低于【target】会形成目标缺口。评价亏损时以零为界，评价目标缺口时则以经营目标为界。两种指标衡量不同问题，不能将目标未达成的规模直接解释为现金损失。"],
        6: alternatives,
        7: terms,
        8: ["连续行情可以反映共同价格变动，但无法还原各月份真实的报价深度和价差变化。现货基差上升时，展示方案的贡献为" + scenario(basis_up, "after")
            + "，基差下降时为" + scenario(basis_down, "after") + "。这组结果用于检查价格代理偏离实际采购和销售定价时的影响。",
            "图中历史价格仅用于说明估值日前的市场背景。核对【existing】已有期货和新增工具时，还需对应合约月份、观察日、行权规则与报价时间。后续真实行情只用于独立回放。"],
        9: ["价格不变时，基准贡献为" + scenario(flat, "before") + "，展示方案为" + scenario(flat, "after")
            + "，差额为" + scenario(flat, "change") + "。这组差异包含工具成本和结算影响，不能全部归因于行情方向。", effect,
            "资金峰值出现在" + label(peak) + "，占用为" + scenario(peak, "funding") + "。同一路径下的经营贡献为"
            + scenario(peak, "after") + "。期末经营贡献无法反映期间每个结算日的现金余量。"],
        10: ["先涨后跌时展示方案的贡献为" + scenario(up, "after") + "，先跌后涨时为" + scenario(down, "after")
             + "。由于购销合同在不同时间定价，相反的价格顺序会改变两期业务各自受到的冲击。对路径相关工具还应逐日核对观察条件。",
             "本轮用【max_cover】作为分期覆盖上限。移除单条情景检验的是方案排序对情景集合的依赖，无法说明该情景发生的概率。若结算窗口或预算发生变化，应重新生成候选集合。"],
        11: [funding, "将压力现金流逐日对齐业务缴款、保证金和权利金支付，按同一日期核对【cap】资金上限。若某天需要先支付、后回款，期末净额为正也不能证明当天资金足够。"],
        12: [("会计演练应将每期业务量、对应工具、指定比例和结算日逐项配对。复核人员需分别检查工具与被套期项目的价值变动、有效性结论和凭证来源。"
              if params["selected"] not in (None, "BASELINE") else "本轮没有新增指定。当前比较结果可供复核，但不应据此新建会计关系或生成新增分录。")
             + "远端已有的【existing】期货仍属于原有保护。",
             "复核时应区分企业公开资料、合成购销台账与模拟报价。以【purchases】浮动采购为例，数量来自演练输入，真实使用前需逐笔核对合同。若改变业务量、价格或条款，需重新计算并核验报告，不能仅改写文字。"],
    }
