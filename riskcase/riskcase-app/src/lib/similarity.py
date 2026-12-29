# src/lib/similarity.py
"""相似度硬门槛与归一化公式（纯函数模块，不依赖 llm/store）。

参数来源：《RiskCase_输入输出与相似度量化方案_2026-11-20》§4.4—4.7
（五维十五指标、归一化公式、缺失值处理与覆盖率、维度权重与分档）。
这些参数属于相似度框架登记参数：**任何改动须登记版本**（generation_id
换一次，历史匹配结果可追溯复现）——数值一个都不能改，改动是负责人的决定权。

版本登记（改动在此追加，不改历史行）：
- v1（2026-12-01，Task 3）：初版常量与六函数。
  G2 方向门槛 v1 按"主要腿"判等 direction_code（负责人 2026-12-01 批准登记）；
  G1 商品同链 v1 按字符串判等（产业链扩展为二期）。
  D_SCALE 的"运行期取案例库极差、极差 0 回退"接线在 Task 5，本模块只给常量与回退值。
- v2（2026-12-01，Task 4）：追加红线常量 RED_LINES 与红线判定、采纳矩阵
  （red_line_status / adoption_action，方案 §4.4 红线四线值）。
  红线为定性结论、fail-closed：DEMO_ASSUMPTION 年度记录直接整体 unknown
  （仿真数据不得驱动红线结论，控制器 2026-12-01 裁定）。
- v3（2026-12-01，Task 5）：追加单配对编排 score_match、采纳排序 rank_matches、
  分档 band_of 与运行期 d 值接线 _d_for（方案 §4.5—4.8）。
  match 级 coverage 口径（控制器 2026-12-01 裁定登记）：coverage 是**配对级
  数据覆盖**——指标两侧任一侧有值即计入分子，两侧皆无数据才计缺失
  （锚点 0.88 = 4.4/5.0，v1 仅 A3 两侧皆缺）；指标级打分仍按方案 §4.6-1：
  任一侧缺失 s=None，维度分内跳过该指标重算 β。与 §4.6-3"仅已算指标计入
  coverage"字面口径的差异在此显式登记（真实库中裕能 B1/B3/C3 为 null、
  目标侧常无 notional/cost，仅已算口径下演示配对 coverage=0.55，采纳矩阵
  无法渲染，与方案 §设计口径"演示配对 coverage 可达阈值"冲突）。
  A3 v1 恒缺失（无个股日线数据，控制器裁定 2）。
- v4（2026-12-01，Task 5 修复轮）：coverage 口径回归方案 §4.6 严格定义——指标
  两侧都有值（s 可算）才参与 coverage 与维度分（v3 的"任一侧有值即计入"
  措辞作废，控制器裁定：方案 > 计划锚点，仿 Task 3 的 0.75 修正先例）。
  计划锚点 0.88 系假设裕能指标全有值；真实转录 B1/B3/C3 为 null，且锚点
  fixture 无目标侧 notional/cost → 实算 2.75/5.0=0.55。
  match_id 改按方案 §4.8 示例形态去交易所后缀（301358.SZ → 301358）。
  整维缺失时总分按剩余维度权重重算加权（控制器登记采纳）。
- v5（2026-12-01，Task 5 修复轮 2）：计划 T5 锚点 fixture 补目标侧
  notional_end_100m/notional_purchased_100m/cost_total_100m 三字段（控制器
  裁定 A：系计划 fixture 缺陷，对照 Task 9 CompanyForm 该三项为填表必填），
  旗舰配对 coverage 实算 0.69 ≥ 0.6，锚点 0.88/0.55 两阶段假设均作废。
  本模块代码无改动，登记为口径演进备查。
- v6（2026-12-03，扩库适配轮）：red_line_status 分级 fail-closed（控制器
  2026-12-03 裁定）——v2"任一条目 DEMO_ASSUMPTION 即整体 unknown"收窄为
  按 source_type 构成分档：全部条目均为 DEMO_ASSUMPTION → 照算红线（整档
  仿真是自洽模拟叙事，红线结论随配对结果的 source_type 语境被上层披露）；
  真实与仿真混合（既有 REAL/USER_PROVIDED 等非仿真条目又有 DEMO_ASSUMPTION）
  → unknown（防仿真数据翻转真实企业红线结论）；全部 REAL → 照算（不变）；
  空/全 None → unknown（不变）。
  同期登记：d 极差扩库更新（控制器 2026-12-03 裁定 2）——案例库 3 家扩至
  8 家（新增 002805/603906/300432/300037/002407 五条 DEMO_ASSUMPTION 档案），
  数值型指标运行期 d 由 _d_for 取扩库后极差：B1 0.10（回退）→ 0.36、
  B2 231.329844 → 324.247683、C3 0.30（回退）→ 0.78、D1 0.1256 → 0.3356、
  D2 0.0618 → 0.1518、D3 0.093551 → 0.144665、E3 0.01 → 0.03；C4 不在
  _d_for 取值口径内（C4 是现算比值，非 companies.indicators 原始键），恒用
  回退值 0.10（不变）。d 是运行期取值、非登记参数，本模块代码零改动；
  Task 3/5 已审锚点按新极差实算修正（测试注释留痕，仿 Task 3 的 0.75
  修正先例）。
"""

import math

# ---------------------------------------------------------------------------
# 常量（方案 §4.4 指标 β、§4.7 AHP 维度权重；改动须登记版本）
# ---------------------------------------------------------------------------

# 维度权重（方案 §4.7 AHP，CR ≈ 0.01 < 0.1）
WEIGHTS = {"A": 0.32, "B": 0.20, "C": 0.28, "D": 0.10, "E": 0.10}

# 维度内指标 β（方案 §4.4 各指标表；D1/D2/D3 各 1/3）
BETAS = {
    "A": {"A3": 0.6, "A4": 0.4},
    "B": {"B1": 0.5, "B2": 0.2, "B3": 0.3},
    "C": {"CG2": 0.45, "CG3": 0.25, "CG1": 0.20, "CG4": 0.10},
    "D": {"D1": 1 / 3, "D2": 1 / 3, "D3": 1 / 3},
    "E": {"E1": 0.4, "E2": 0.3, "E3": 0.3},
}

# 尺度参数过渡值 d（方案 §4.5 注：C1 0.30、C2 0.50，随校准改为分布 IQR、下限 0.05）
# v2（框架 v2 §2.1/§8）：C1/C2 退居红线金标准；CG2 承诺比率沿用 0.30 量纲
# （同为"名义金额类比率"）；CG1/CG4 分级全量程固定 1.0
D_SCALE = {"C1": 0.30, "C2": 0.50, "CG2": 0.30, "CG1": 1.0, "CG4": 1.0}

# 其余数值型指标（B1/B2/CG3/D1—D3/E3）运行期取案例库极差（max − min）；
# 极差取不到或极差为 0 时用此回退值（完整契约，Task 5 接线时使用）。
# CG3 连续性沿用原 C4 回退 0.10（现算比值，恒用回退——不在极差口径内）。
D_SCALE_FALLBACK = {
    "B1": 0.10,
    "B2": 1.0,
    "CG3": 0.10,
    "D1": 0.15,
    "D2": 0.05,
    "D3": 0.05,
    "E3": 0.05,
}


# ---------------------------------------------------------------------------
# 硬门槛（方案 §4.4：G1 商品同链、G2 方向同侧，不过直接出局，不进打分）
# ---------------------------------------------------------------------------

def gate(target: dict, case: dict) -> str:
    """硬门槛判定，返回 "PASS" / "G1_FAIL" / "G2_FAIL"。

    G1 商品同链：v1 按 commodity 字符串判等（产业链扩展是二期）。
    G2 方向同侧：v1 按"主要腿"direction_code 判等（已登记版本变更）。
    先判 G1 再判 G2；任一侧缺失视为不同，判 FAIL（缺失不放行，
    fail-closed：G1/G2 一票否决，未知不得默认为允许——含两侧同缺）。
    """
    g1_t = target.get("commodity")
    g1_c = case.get("commodity")
    if g1_t is None or g1_c is None or g1_t != g1_c:
        return "G1_FAIL"
    g2_t = target.get("direction_code")
    g2_c = case.get("direction_code")
    if g2_t is None or g2_c is None or g2_t != g2_c:
        return "G2_FAIL"
    return "PASS"


# ---------------------------------------------------------------------------
# 归一化公式（方案 §4.5，全部映射到 0—1）
# ---------------------------------------------------------------------------

def norm_numeric(x_t, x_c, d) -> float:
    """数值型（§4.5 公式①）：s = exp(−|x_t − x_c| / d)。

    任一参数为 None → None（缺失语义，不是 0，不插补）。
    d 非正数视为尺度不可用，同样按缺失处理（正常运行期 d 由
    D_SCALE/D_SCALE_FALLBACK 或库极差给出，恒为正）。
    """
    if x_t is None or x_c is None or d is None:
        return None
    if d <= 0:
        return None
    return math.exp(-abs(x_t - x_c) / d)


def norm_ordinal(level_t, level_c, k) -> float:
    """有序等级型（§4.5，A4/B3，k 级）：s = 1 − |级差| / (k − 1)。

    3 级锚点：同级 1.0，差一级 0.5，差两级 0。
    任一等级为 None → None；k ≤ 1 无级差定义，按缺失处理。
    """
    if level_t is None or level_c is None:
        return None
    if not k or k <= 1:
        return None
    return 1 - abs(level_t - level_c) / (k - 1)


def norm_percentile(p_t, p_c) -> float:
    """分位型（§4.5，E1/E2）：s = 1 − |分位_t − 分位_c|。

    任一参数为 None → None。
    """
    if p_t is None or p_c is None:
        return None
    return 1 - abs(p_t - p_c)


# ---------------------------------------------------------------------------
# 缺失值处理与覆盖率（方案 §4.6：缺失跳过重算 β，不插补、不填 0）
# ---------------------------------------------------------------------------

def coverage_of(scores: dict[str, float | None], betas: dict[str, float]) -> float:
    """案例级数据覆盖率 = 已算指标 β 之和 ÷ 全部指标 β 之和。

    分母为 0 → 0.0（不抛异常）。scores 中取不到键或值为 None 均算缺失。
    """
    total = sum(b for b in betas.values())
    covered = sum(beta for code, beta in betas.items() if scores.get(code) is not None)
    if total == 0:
        return 0.0
    return covered / total


def dim_score(scores: dict[str, float | None], betas: dict[str, float]) -> float | None:
    """维度分：缺失跳过，S_维 = Σ(β_i × s_i) / Σ(β_i)，只对有值的 i 求和。

    全部指标缺失 → None（该维度无分，不是 0 分）。
    """
    weighted = 0.0
    beta_sum = 0.0
    for code, beta in betas.items():
        s = scores.get(code)
        if s is None:
            continue
        weighted += beta * s
        beta_sum += beta
    if beta_sum == 0:
        return None
    return weighted / beta_sum


# ---------------------------------------------------------------------------
# 红线状态与采纳矩阵（方案 §4.4 红线四线值；改动须登记版本）
# ---------------------------------------------------------------------------

# 红线四线：C1 < 1% 或 C2 < 2% 为低配；C1 > 150% 或 C2 > 300% 为超配。
# 严格不等式：恰好等于红线值归 clear 侧（比较前 round(v, 4)）。
RED_LINES = {"c1_low": 0.01, "c2_low": 0.02, "c1_high": 0.20, "c2_high": 0.40}  # v29 超配线下调（150%→20%：名义持仓超采购需求即投机敞口）


def red_line_status(yearly: list[dict], red_lines: dict | None = None) -> str:
    """红线判定，返回 "hit" / "clear" / "unknown"。

    条目结构：{year, c1, c2, zero_disclosed, source_type}，逐年判定，跨年汇总。

    判定顺序（控制器 2026-12-01 裁定；1 之 source_type 分级为 2026-12-03
    扩库适配轮裁定，v6）：
    0. 无任何年度数据 → unknown（fail-closed，"全部可算"不成立于零年度）。
    1. source_type 分级（v6）：
       - 真实与仿真混合（既有 REAL/USER_PROVIDED 等非仿真条目，又有
         DEMO_ASSUMPTION 条目）→ 直接整体 unknown，先于一切 hit 判定，
         与条目顺序无关（真实年 hit 也不放行）——防仿真数据翻转真实
         企业的红线结论；
       - 全部条目均为 DEMO_ASSUMPTION → 照算红线（整档仿真是自洽模拟
         叙事，红线结论随配对结果的 source_type 语境被上层披露，如建议
         缺口声明的"仿真档案"提示）；
       - 全部真实侧 → 照算（红线是定性结论；仿真数据不得驱动红线结论的
         fail-closed 纪律收窄为混合档拒绝，与 coverage 允许仿真参与的
         口径一致）。
    2. 真实零与缺失严格分离：zero_disclosed=True → 该年披露零持仓，
       c1/c2 的 None 按 0 计（0 < 1% 触低配线 → hit 路径）；
       缺失（None 且未声明零持仓）不按 0 计，对齐 §4.6 不插补纪律。
       仅一项可算的年度：可算项先判线——触线 → 该年 hit（缺失项不能
       掩盖已检出的触线，方案 §4.4：unknown 仅当"仅一项可算且未触线，
       另一项无法排除触线"）；未触线 → 该年 unknown 贡献。
    3. 任一年四线任触 → 整体 hit（跨年：任一年触线即整体 hit）。
    4. 有 unknown 贡献且未触线 → unknown；全部年度可算且四线未触 → clear。

    边界：比较前 round(v, 4)，严格不等式（恰好 1%/2%/150%/300% 归 clear 侧）。

    v13（情景预设）：red_lines 参数为经营情景参数包的四线值（框架 v2 预设
    机制）——None 时用默认 RED_LINES（案例方客观历史判定仍用默认线）；
    情景线值仅用于目标企业自报红线的情景化判定（judge_exposure）。
    """
    lines = red_lines or RED_LINES
    if not yearly:
        return "unknown"
    # v6 分级（控制器 2026-12-03 裁定）：混合档 fail-closed 先于一切 hit
    # 判定——既有仿真又有非仿真条目 → 整体 unknown，与条目顺序无关（真实
    # 年触线也不放行）；全仿真档照算（红线结论随配对结果 source_type 语境
    # 被上层披露），全真实档照算（v2 原行为）。
    types = [rec.get("source_type") for rec in yearly]
    if any(t == "DEMO_ASSUMPTION" for t in types) and \
            any(t != "DEMO_ASSUMPTION" for t in types):
        return "unknown"
    unknown_contrib = False
    for rec in yearly:
        c1 = rec.get("c1")
        c2 = rec.get("c2")
        if rec.get("zero_disclosed"):
            # 真实零：附注明确零持仓，None 按 0 计（0 触低配线 → hit），不是缺失
            if c1 is None:
                c1 = 0.0
            if c2 is None:
                c2 = 0.0
        missing = False
        touched = False
        for v, lo_key, hi_key in ((c1, "c1_low", "c1_high"),
                                  (c2, "c2_low", "c2_high")):
            if v is None:
                missing = True
                continue
            r = round(v, 4)
            if r < lines[lo_key] or r > lines[hi_key]:
                touched = True
        if touched:
            return "hit"
        if missing:
            unknown_contrib = True
    if unknown_contrib:
        return "unknown"
    return "clear"


def adoption_action(band: str, red_line: str) -> str:
    """采纳矩阵：相似度分档 × 红线状态 → 采纳建议。

    高/中相似 × hit    → 反面教材，进 case_records 首位
    高/中相似 × clear  → 正面参考，进 case_records
    高/中相似 × unknown → 进 case_records，transfer_boundary 注明质量未定级
    低相似             → 行业背景参考（不看红线）
    （S < 0.35 出局在门槛/分档层处理，不进本矩阵——Task 5 接线。）
    """
    if band == "低相似":
        return "行业背景参考"
    if red_line == "hit":
        return "反面教材，列入案例记录首位"
    if red_line == "clear":
        return "正面参考，列入案例记录"
    return "列入案例记录，参照边界注明质量未定级"


# ---------------------------------------------------------------------------
# 单配对编排与排序（Task 5，方案 §4.5—4.8）
# ---------------------------------------------------------------------------

# 指标键别名：登记键形态为 companies.json 的 indicators 键（控制器 2026-12-01
# 裁定 1：target 与 case 两侧键 schema 统一）；v1 同时接受表单短键——锚点
# fixture 与表单 v1 用短键，Task 9 组装为同构 dict 后短键路径保留兼容。
# 键存在即返回其值（显式 null 是数据缺口，不落到别名）。
_INDICATOR_KEYS: dict[str, tuple[str, ...]] = {
    "A4": ("A4", "A4_lithium_dependence"),
    "B1": ("B1", "B1_lithium_cost_ratio"),
    "B2": ("B2", "B2_revenue_100m"),
    "B3": ("B3", "B3_procurement_mode"),
    "C3": ("C3", "C3_futures_ratio"),
    "C4_years_disclosed": ("C4_years_disclosed",),
    "C4_years_required": ("C4_years_required",),
    "D1": ("D1", "D1_debt_ratio"),
    "D2": ("D2", "D2_gross_margin"),
    "D3": ("D3", "D3_ocf_to_revenue"),
    "E1": ("E1", "E1_price_percentile"),
    "E2": ("E2", "E2_vol_percentile"),
    "E3": ("E3", "E3_basis_rate"),
}

# 有序等级锚点（方案 §4.4：三级，按表列序映射 1/2/3；|级差| 对称，方向无关）。
_ORDINAL_ANCHORS: dict[str, dict[str, int]] = {
    "A4": {"主原料": 1, "辅料之一": 2, "边缘": 3},
    "B3": {"长协为主": 1, "混合": 2, "散单为主": 3},
}

# 数值型指标（运行期 d 取案例库极差，控制器裁定 3；C1/C2 不在其列——固定 D_SCALE）。
_NUMERIC_CODES = ("B1", "B2", "CG3", "D1", "D2", "D3", "E3")

# companies.indicators 缺失时，这些指标可回退到该公司最新年度 financials 同名字段。
_FIN_FIELD_FOR_D = {"B2": "revenue_100m", "D1": "debt_ratio",
                    "D2": "gross_margin", "D3": "ocf_to_revenue"}

# 全指标 β（分母恒 5.0，含 A3——A3 恒缺失也是覆盖缺口，不豁免）。
_ALL_BETAS: dict[str, float] = {}
for _dim_betas in BETAS.values():
    _ALL_BETAS.update(_dim_betas)

_ALL_CODES = ("A3", "A4", "B1", "B2", "B3", "CG1", "CG2", "CG3", "CG4",
              "D1", "D2", "D3", "E1", "E2", "E3")

# 出局动作（方案 §4.7 处理列：只留 case_match_results 备查，不出现在输出包）。
# adoption_matrix 只覆盖高/中/低相似；出局在分档层承接，不进采纳矩阵。
ACTION_OUT = "相似度过低或门槛不符，仅作内部备查"


def _get_indicator(indicators, code: str):
    """按别名序取指标值：键存在即返回（显式 null 保留为 null，不落别名）。"""
    if not isinstance(indicators, dict):
        return None
    for key in _INDICATOR_KEYS.get(code, (code,)):
        if key in indicators:
            return indicators[key]
    return None


def _bare_id(company_id) -> str:
    """match_id 用去交易所后缀 id（301358.SZ → 301358，方案 §4.8 示例形态）。"""
    if not company_id:
        return "NA"
    return str(company_id).split(".")[0]


def _to_level(value, code: str):
    """等级值 → 数字级次：字符串按锚点表映射，数字直通；未知字符串 → None（不猜）。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    anchors = _ORDINAL_ANCHORS.get(code)
    if anchors is None:
        return None
    return anchors.get(value)


def _ratio(numerator, denominator):
    """覆盖率比值：任一为 None 或分母为 0 → None（不插补、不除零）。"""
    if numerator is None or denominator is None:
        return None
    if denominator == 0:
        return None
    return numerator / denominator


def _c4_ratio(indicators) -> float | None:
    """C4 连续性 = 已披露年数 / 要求年数（方案 §4.9 示例口径：3/3 → 1.00）。"""
    disclosed = _get_indicator(indicators, "C4_years_disclosed")
    required = _get_indicator(indicators, "C4_years_required")
    if disclosed is None or required is None or required == 0:
        return None
    return disclosed / required


def _year_of(value):
    """期间值 → 年份整数（取前 4 位数字）；取不到 → None。"""
    if value is None:
        return None
    s = str(value)
    if len(s) >= 4 and s[:4].isdigit():
        return int(s[:4])
    return None


# ---------------------------------------------------------------------------
# C 维治理披露组（框架 v2 §2）：案例侧值取 data/c_governance.json 治理专表
# ---------------------------------------------------------------------------

def _case_cg(store: dict, case_id: str) -> dict:
    """案例企业治理记录：c_governance.companies[case_id]，缺失 → {}（如实缺口）。
    v16：键归一——c_governance 表键为交易所前缀，case_id 可能为完整 ID。"""
    cg = store.get("c_governance") or {}
    companies = cg.get("companies") or {}
    rec = companies.get(str(case_id).split(".")[0])
    return rec if isinstance(rec, dict) else {}


def _case_cg1(cg: dict) -> float | None:
    v = (cg.get("cg1_system") or {}).get("level")
    return float(v) if isinstance(v, (int, float)) else None


def _case_cg2(cg: dict) -> float | None:
    return (cg.get("cg2_commitment") or {}).get("ratio")


def _case_cg3(cg: dict) -> float | None:
    v = (cg.get("cg3_continuity") or {}).get("score")
    return float(v) if isinstance(v, (int, float)) else None


def _case_cg4(cg: dict) -> float | None:
    v = (cg.get("cg4_instruments") or {}).get("score")
    return float(v) if isinstance(v, (int, float)) else None


def _paper_hedge_flags(store: dict) -> dict[str, dict]:
    """纸面套保警告（框架 v2 §5，占位规则待专家校准）：
    承诺高（CG2 ≥ 板块中位）+ 结果差（CG5 ≤ 0.2）+ 无实际持仓披露
    → {case_id: warning}。CG2/C-G5 任一缺失 → 不触发（不猜）。"""
    cg = store.get("c_governance") or {}
    companies = cg.get("companies") or {}
    ratios = [rec.get("cg2_commitment", {}).get("ratio")
              for rec in companies.values()
              if isinstance(rec.get("cg2_commitment", {}).get("ratio"), (int, float))]
    if not ratios:
        return {}
    rs = sorted(ratios)
    median = rs[len(rs) // 2] if len(rs) % 2 else (rs[len(rs)//2 - 1] + rs[len(rs)//2]) / 2
    flags: dict[str, dict] = {}
    for cid, rec in companies.items():
        r = (rec.get("cg2_commitment") or {}).get("ratio")
        g5 = (rec.get("cg5_result") or {})
        score = g5.get("score")
        has_real_position = bool(rec.get("has_real_position_disclosure"))
        if (isinstance(r, (int, float)) and r >= median
                and isinstance(score, (int, float)) and score <= 0.2
                and not has_real_position):
            flags[str(cid).split(".")[0]] = {"cg2_ratio": r, "cg5_score": score,
                                             "block_median": round(median, 4)}
    return flags


def _target_c1_c2(target: dict) -> tuple:
    """目标侧 C1/C2：从其自带 notional/cost 字段现算（表单由 Task 9 组装，可缺）。"""
    cost = target.get("cost_total_100m")
    return (_ratio(target.get("notional_end_100m"), cost),
            _ratio(target.get("notional_purchased_100m"), cost))


def _find_row(rows: list, company_id, year):
    for r in rows:
        if r.get("company_id") == company_id and r.get("year") == year:
            return r
    return None


def _case_c1_c2(store: dict, case_id, year) -> tuple:
    """案例侧 C1/C2（配对期间年度）：deriv_notes.notional / financials.cost 现算。"""
    deriv = _find_row(store.get("deriv_notes", []), case_id, year) if year else None
    fin = _find_row(store.get("financials", []), case_id, year) if year else None
    cost = fin.get("cost_total_100m") if fin else None
    if deriv is None:
        return None, None
    return (_ratio(deriv.get("notional_end_100m"), cost),
            _ratio(deriv.get("notional_purchased_100m"), cost))


def _case_yearly(store: dict, case_id: str) -> list[dict]:
    """红线年度记录（控制器裁定 5：红线只判案例方）。

    以 deriv_notes 行为锚，联接同年度 financials 的 cost_total_100m：
    有 notional 的年份给 c1/c2，notional null 的年份 c1/c2=None（万润 2023—2025），
    不插补。source_type 沿 deriv_notes 行，缺则退财务行。
    """
    fin_by_year = {}
    for r in store.get("financials", []):
        if r.get("company_id") == case_id:
            fin_by_year[r.get("year")] = r
    yearly: list[dict] = []
    for r in store.get("deriv_notes", []):
        if r.get("company_id") != case_id:
            continue
        fin = fin_by_year.get(r.get("year"))
        cost = fin.get("cost_total_100m") if fin else None
        source_type = r.get("source_type")
        if source_type is None and fin is not None:
            source_type = fin.get("source_type")
        yearly.append({
            "year": r.get("year"),
            "c1": _ratio(r.get("notional_end_100m"), cost),
            "c2": _ratio(r.get("notional_purchased_100m"), cost),
            "zero_disclosed": bool(r.get("zero_disclosed")),
            "source_type": source_type,
        })
    return yearly


def _d_for(code: str, store: dict) -> float:
    """数值型指标运行期尺度参数 d：案例库极差（max − min），极差 0 或取不到 → 回退字典。

    控制器裁定 3：值取自 store 的 companies/financials——companies.indicators
    优先，缺失时 B2/D1—D3 回退该公司最新年度 financials 同名字段。
    C1/C2 不走此函数（固定 D_SCALE，方案 §4.5 注）。
    """
    values: list[float] = []
    for company in store.get("companies", []):
        v = _get_indicator(company.get("indicators"), code)
        if v is None and code in _FIN_FIELD_FOR_D:
            rows = [r for r in store.get("financials", [])
                    if r.get("company_id") == company.get("company_id")
                    and r.get(_FIN_FIELD_FOR_D[code]) is not None]
            if rows:
                v = max(rows, key=lambda r: r.get("year") or 0).get(_FIN_FIELD_FOR_D[code])
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            values.append(float(v))
    if not values:
        return D_SCALE_FALLBACK[code]
    spread = max(values) - min(values)
    if spread <= 0:
        return D_SCALE_FALLBACK[code]
    return spread


def band_of(s: float) -> str:
    """总分分档（方案 §4.7，登记参数逐字）：≥0.75 高相似 / ≥0.55 中相似 /
    ≥0.35 低相似 / <0.35 出局。比较前 round(s, 4)（与红线同一边界纪律）。
    s 为 None（无任何可算维度）→ 出局（None 不进类型契约，是编排层的缺档语义）。
    """
    if s is None:
        return "出局"
    v = round(s, 4)
    if v >= 0.75:
        return "高相似"
    if v >= 0.55:
        return "中相似"
    if v >= 0.35:
        return "低相似"
    return "出局"


def score_match(target: dict, case_company: dict, store: dict) -> dict:
    """单配对编排：硬门槛 → 逐指标归一 → 维度分/总分/分档 → 红线 → 采纳动作。

    返回 {match_id, gate_result, total_score, band, coverage,
    indicator_values: {code: {target, case, s, source_ids}},
    dimension_scores: {A..E}, red_line_status, action}；
    match_id = f"M-{target_id}-REF-{case_id}-{period}"（id 去交易所后缀，
    period 取目标 period/as_of，控制器裁定）。

    口径（v4 版本登记，控制器裁定）：
    - 指标缺失任一侧 → s=None，该指标不参与维度分与 coverage（方案 §4.6
      严格定义：已算指标 β 之和 ÷ 全部指标 β 之和，分母 5.0 含 A3）；
    - 整维缺失时总分按剩余维度权重重算加权（§4.6-1 缺失跳过口径上推一层）；
    - C1/C2 两侧均现算（目标侧自带 notional/cost 字段，案例侧 deriv_notes/
      financials 配对期间年度）；红线只判案例方（裁定 5，目标方红线在 Task 9
      judge_exposure）；source_ids 记案例方数据出处，案例侧无数据 → []（裁定 6）。
    """
    target_id = _bare_id(target.get("company_id"))
    case_id = case_company.get("company_id") or "NA"
    period = target.get("period") or target.get("as_of") or "NA"
    match_id = f"M-{target_id}-REF-{_bare_id(case_company.get('company_id'))}-{period}"

    gate_result = gate(target, case_company)
    if gate_result != "PASS":
        # 方案 §4.7：触发 G1/G2 直接出局，不进打分
        return {"match_id": match_id, "gate_result": gate_result,
                "total_score": None, "band": "出局", "coverage": 0.0,
                "indicator_values": {},
                "dimension_scores": {d: None for d in WEIGHTS},
                "red_line_status": "unknown", "action": ACTION_OUT}

    red_line = red_line_status(_case_yearly(store, case_id))
    year = (_year_of(target.get("period")) or _year_of(target.get("as_of"))
            or _year_of(case_company.get("period")))
    c1_t, c2_t = _target_c1_c2(target)
    c1_c, c2_c = _case_c1_c2(store, case_id, year)
    target_ind = target.get("indicators")
    case_ind = case_company.get("indicators")
    case_src = [f"companies:{case_id}"] if case_company.get("company_id") else []

    scores: dict[str, float | None] = {}
    indicator_values: dict[str, dict] = {}
    # C1/C2 金标准记录（框架 v2 §6）：退居红线专用，不占评分槽、s 恒 None，
    # 保留现算值供红线明细文案与增强层审计（原 v1 评分槽由 CG1-CG4 接替）
    for code, tv, cv in (("C1", c1_t, c1_c), ("C2", c2_t, c2_c)):
        gold_src = []
        if year:
            if _find_row(store.get("deriv_notes", []), case_id, year):
                gold_src.append(f"deriv_notes:{case_id}:{year}")
            if _find_row(store.get("financials", []), case_id, year):
                gold_src.append(f"financials:{case_id}:{year}")
        indicator_values[code] = {"target": tv, "case": cv, "s": None,
                                  "kind": "red_line_gold",
                                  "source_ids": gold_src if cv is not None else []}
    cg_rec = _case_cg(store, case_id)
    cg_src = [f"c_governance:{case_id}"] if cg_rec else []
    for code in _ALL_CODES:
        if code == "A3":
            # 控制器裁定 2：v1 无个股日线数据，A3 恒缺失（相关系数型不接线）
            t = c = None
            s = None
            src: list[str] = []
        elif code in ("CG1", "CG2", "CG3", "CG4"):
            # 框架 v2：C 维治理披露组。目标侧 CG1/CG2/CG4 由表单组装进
            # target.indicators；CG3 沿用 C4_years_* 现算比值。案例侧全部
            # 取 c_governance 治理专表（转录值，缺失如实 None）。
            if code == "CG1":
                t = _get_indicator(target_ind, "CG1")
                c = _case_cg1(cg_rec)
                s = norm_numeric(t, c, D_SCALE["CG1"])
            elif code == "CG2":
                t = _get_indicator(target_ind, "CG2")
                c = _case_cg2(cg_rec)
                s = norm_numeric(t, c, D_SCALE["CG2"])
            elif code == "CG3":
                t = _c4_ratio(target_ind)
                c = _case_cg3(cg_rec)
                s = norm_numeric(t, c, _d_for("CG3", store))
            else:
                t = _get_indicator(target_ind, "CG4")
                c = _case_cg4(cg_rec)
                s = norm_numeric(t, c, D_SCALE["CG4"])
            src = list(cg_src) if c is not None else []
        elif code in _ORDINAL_ANCHORS:
            t = _get_indicator(target_ind, code)
            c = _get_indicator(case_ind, code)
            s = norm_ordinal(_to_level(t, code), _to_level(c, code), 3)
            src = list(case_src) if c is not None else []
        elif code in ("E1", "E2"):
            t = _get_indicator(target_ind, code)
            c = _get_indicator(case_ind, code)
            s = norm_percentile(t, c)
            src = list(case_src) if c is not None else []
        else:
            t = _get_indicator(target_ind, code)
            c = _get_indicator(case_ind, code)
            s = norm_numeric(t, c, _d_for(code, store))
            src = list(case_src) if c is not None else []

        scores[code] = s
        indicator_values[code] = {"target": t, "case": c, "s": s, "source_ids": src}

    dimension_scores = {dim: dim_score(scores, BETAS[dim]) for dim in WEIGHTS}

    # 总分：维度缺失跳过重算（方案 §4.6-1 缺失跳过口径上推一层；coverage 兜底缺口）
    weighted = 0.0
    weight_sum = 0.0
    for dim, w in WEIGHTS.items():
        s_dim = dimension_scores.get(dim)
        if s_dim is None:
            continue
        weighted += w * s_dim
        weight_sum += w
    total_score = weighted / weight_sum if weight_sum > 0 else None

    band = band_of(total_score)
    action = ACTION_OUT if band == "出局" else adoption_action(band, red_line)

    return {"match_id": match_id, "gate_result": gate_result,
            "total_score": total_score,
            "band": band,
            "coverage": coverage_of(scores, _ALL_BETAS),
            "indicator_values": indicator_values,
            "dimension_scores": dimension_scores,
            "red_line_status": red_line,
            "action": action}


def _action_tier(action) -> int:
    """采纳排序层级（方案 §4.7 采纳矩阵 + §4.8 排序）：反面教材 0 <
    正面参考/未定级 1 < 行业背景/出局 2。"""
    if isinstance(action, str) and action.startswith("反面教材"):
        return 0
    if isinstance(action, str) and (action.startswith("正面参考")
                                    or action.startswith("进 case_records")):
        return 1
    return 2


def rank_matches(matches: list[dict]) -> list[dict]:
    """采纳排序：coverage < 0.6 的标 insufficient=True 尾置（保留原相对序）；
    其余按 反面教材 > 正面参考/未定级 > 行业背景 排序，同级 total_score 降序
    （None 最后），同级同级保持稳定。insufficient 的只尾置不排序——它们不出
    case_records（方案 §4.6-4），只在输出包备查。
    """
    kept: list[dict] = []
    thin: list[dict] = []
    for m in matches:
        cov = m.get("coverage")
        if cov is None or cov < 0.6:
            m["insufficient"] = True   # 原地标注（锚点断言 ranked[-1] is m_thin）
            thin.append(m)
        else:
            kept.append(m)
    kept.sort(key=lambda m: (_action_tier(m.get("action")),
                             -(m["total_score"] if m.get("total_score") is not None
                               else float("-inf"))))
    return kept + thin
