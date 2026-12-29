# src/lib/analyze.py
"""表单分析流主管线（Task 9）：企业表单 → 敞口判断 → 相似度配对 →
可参照/不可参照（反面教材）分流 → 基本建议 → 数字一致性后处理。

纪律（CLAUDE.md 可审计红线 1/2/4）：分数与分流全部由确定性代码完成
（similarity.score_match / rank_matches / 本模块 split_matches）；LLM 只做
解释，输入是算好的结构化明细（不含任何公告原文），输出逐数字经
verify.check_numbers 校验，未核验数字尾部标注、不删正文。

版本登记（改动在此追加，不改历史行）：
- v1（2026-12-01，Task 9）：初版四件套 CompanyForm / judge_exposure /
  build_advice_prompt / run_analysis（+ split_matches 分流三分）。
  控制器 2026-12-01 裁定逐条落位：
  1. 表单 → target dict 同构转换在 judge_exposure 内完成（键形态对齐
     similarity 短键路径）；direction 买入→INPUT_COST / 卖出→OUTPUT_REVENUE
     （主要腿口径，G2 登记口径）。C1/C2 现算源三字段
     （notional_end_100m/notional_purchased_100m/cost_total_100m）原样进 dict。
  2. 目标自身红线：自报数据 = 真实口径，允许判定（设计 §10-1）；复用
     similarity.red_line_status，单年度条目 {year: as_of 年, c1, c2,
     zero_disclosed: False, source_type: "USER_PROVIDED"}；notional 或 cost
     缺 → c1/c2 为 None，由 red_line_status fail-closed 判 unknown
     （与案例方同规：可算项触线仍 hit，缺失项未触线按 unknown 贡献）。
  3. 建议输入纪律：prompt 只含结构化明细（matches 九键 JSON + 表单摘要 +
     缺口清单），不含任何公告原文；四规则逐字进 system——①只依据明细，
     数字照读不许增删改 ②条件推断必须"若……则……"，禁用断言词
     [将导致/必然/已造成/实际亏损/公司损失]（直接来源支撑的事实平叙除外）
     ③存在 DEMO_ASSUMPTION 数据时必须向用户说明哪些是仿真填充
     ④资料没有的答"暂无数据"并说明缺口。
  4. advice 后处理：check_numbers 校验；allowed = prompt 全文中出现过的一
     切数字串（数字照读集合：LLM 看到什么才允许写什么），另收整数拼写变体
     （JSON repr "130.0" 与行文 "130" 同值异形，非模糊匹配——数字本身不改写）；
     未核验数字追加到 advice 尾部标注，不删除正文。
  5. 分流三分：反面教材 → not_referenceable（不可参照的操作；insufficient
     仍进——警示方向 fail-safe）；正面参考/未定级 → referenceable，但
     insufficient（coverage < 0.6，方案 §4.6-4 不出案例记录）拦截改入
     background 备查（fail-closed 不晋级）；行业背景参考 → background；
     出局（G1/G2 拦截或 band < 0.35）不进任何列，仅留 matches 备查。
     每条带 {company_id, company_name, band, total_score, red_line_status,
     action, reason}，reason 为 action 与红线明细的确定性字符串拼接，不过 LLM。
  6. commodity 默认 "碳酸锂"，2026-12-03 起表单可选其他品种（G1 v1 字符串判等；
     非碳酸锂品种将与现有案例库 G1 不匹配——属预期行为，扩库后自然匹配）。
  已知后果（v1 如实登记，v2 修复）：v1 把 E 维当作"表单没有的数据"置 None，
  三家配对 coverage 实算 0.49/0.35/0.54 全部 < 0.6，未定级/正面一律不得晋级
  referenceable——控制器 2026-12-03 裁定 1 判定根因：E 维是市场共享状态
  （方案 §4.4：E1/E2 为目标基准日行情分位、E3 两家共用同一条基差），企业
  用户不可能自报，目标侧应由系统注入，不是缺口，见 v2。
- v2（2026-12-03，Task 9 修复轮）：目标侧 E 维从共享行情参考注入
  （控制器 2026-12-03 裁定 1）。run_analysis 从 store["market_reference"]
  （data/market_reference.json，单例表，data_store TABLES 追加该键）把
  E1_price_percentile/E2_vol_percentile/E3_basis_rate 注入 target.indicators
  的 E1/E2/E3（短键）；judge_exposure（无 store 形参）保持 E=None，注入在
  run_analysis 原地完成并随 exposure 返回；market_reference 缺文件或缺值时
  才记 data_gaps（fail-honest），E 维不再默认算缺口。实算恢复：欣旺达×裕能
  3.45/5.0 = 0.69（反面教材渲染，B1/B3/C3 null 依旧如实降级）、欣旺达×德方
  3.7/5.0 = 0.74（德方无 deriv_notes 行，案例侧 C1/C2 不可现算，裁定预估的
  4.4/5.0=0.88 系未扣该项；0.74 ≥ 0.6 → 正面参考恢复）、万润 0.35 维持
  INSUFFICIENT 不入两列——三分流恢复。
"""

from __future__ import annotations

import json
import re
from typing import Callable, Literal

from pydantic import BaseModel

from src.lib import scenario_presets
from src.lib.llm import chat
from src.lib.similarity import RED_LINES, rank_matches, red_line_status, score_match
from src.lib.verify import check_numbers


# ---------------------------------------------------------------------------
# 企业表单（brief 字段清单逐字；字段增删须走计划变更）
# ---------------------------------------------------------------------------

class CompanyForm(BaseModel):
    """企业套保资料表。notional/cost 三字段为填表必填项（可 None 值，缺填
    由 judge_exposure 记缺口并 fail-closed）。"""

    company_id: str
    company_name: str
    main_business: str
    direction: Literal["买入", "卖出"]
    lithium_dependence: Literal["主原料", "辅料之一", "边缘"]
    lithium_cost_ratio: float
    revenue_100m: float
    cost_total_100m: float
    procurement_mode: Literal["长协为主", "混合", "散单为主"]
    # 缺口字段可缺省（v13b：宁德等企业实际持仓名义金额未披露是常态——
    # 留空提交 → None → C1/C2 不可现算 → 红线 fail-closed unknown，缺口如实）
    notional_end_100m: float | None = None
    notional_purchased_100m: float | None = None
    futures_ratio: float | None = None
    hedge_years_disclosed: int | None = None
    hedge_years_required: int | None = None   # v24：默认留空（用户填写），None → 连续性不折算
    # v24 套保情况参数重设计（依据公告披露口径 + 企业自有不公开参数）
    authorized_margin_cap_100m: float | None = None   # 公告口径：保证金及权利金上限（亿元）
    margin_used_100m: float | None = None             # 企业自有：实际占用保证金（亿元，可不填）
    target_coverage_ratio: float | None = None        # 企业自有：目标覆盖率（0-1，可不填）
    # v24 财务韧性补充参数（选填，画像展示用，不进评分）
    net_profit_100m: float | None = None              # 净利润（亿元）
    revenue_growth: float | None = None               # 营收同比增速（0-1）
    inventory_days: float | None = None               # 存货周转天数
    current_ratio: float | None = None                # 流动比率
    # 框架 v2 新增（设计文档 §7）：套保治理披露组目标侧字段。
    # authorized 为公告现成数字（股东大会授权额度），填报负担低于翻附注找持仓；
    # 三字段均可缺（None → 对应 CG 指标 None，coverage 如实降级，不插补）。
    authorized_notional_100m: float | None = None   # 股东大会批准的商品衍生品授权额度（亿元，合约价值口径）
    hedge_system_disclosed: Literal["无", "仅提及", "齐备"] | None = None
    hedge_instruments: str | None = None            # 逗号分隔：期货,期权,掉期,远期
    # v13 情景预设（负责人 2026-12-26 确认）：经营情景三选一，决定目标自报
    # 红线的判定线值（参数包）；系统按毛利率给建议（suggest_scenario），
    # 以用户选择为准。preset_custom_key 为企业自定义参数包 key（大企业专家
    # 创设自己的预设），空则用系统预设。
    business_scenario: Literal["pessimistic", "normal", "optimistic"] = "normal"
    preset_custom_key: str | None = None
    # v14 E：无套保企业支持——从未开展套保的企业只填基本信息即可分析：
    # 覆盖率按 0 计（明确未建仓）→ 低配红线触发（完全裸露），
    # 需求生成"从零建立套保体系"路线，量化照常（净敞口=全额裸露）
    hedging_started: Literal["已开展", "未开展"] = "已开展"
    debt_ratio: float
    gross_margin: float
    ocf_to_revenue: float
    as_of: str = "2025"  # 资料基准日默认最近完整年度（行情基准同口径）；UI 留空即用
    commodity: str = "碳酸锂"  # 2026-12-03 起表单可选品种（此前固定碳酸锂，裁定 6 口径仍适用）


# 默认品种（登记裁定 6；表单 commodity 未填时的兜底值）
COMMODITY = "碳酸锂"

# 方向 → 主要腿 direction_code（G2 登记口径：买入=成本端 INPUT_COST）
_DIRECTION_CODES = {"买入": "INPUT_COST", "卖出": "OUTPUT_REVENUE"}

# matches 九键（方案 §4.8 输出包键，prompt 明细按此切片）
MATCH_KEYS = ("match_id", "gate_result", "total_score", "band", "coverage",
              "indicator_values", "dimension_scores", "red_line_status", "action")

_NUM_TOKEN_RE = re.compile(r"\d[\d,，.]*")
_INT_SPELLING_RE = re.compile(r"^(\d+)\.0+$")


def _year_of(value) -> int | None:
    """期间值 → 年份整数（取前 4 位数字）；取不到 → None。"""
    s = str(value) if value is not None else ""
    return int(s[:4]) if len(s) >= 4 and s[:4].isdigit() else None


# 框架 v2：制度披露表述 → C-G1 分级（设计文档 §2：无 0 / 仅提及 0.5 / 齐备 1）
_SYSTEM_LEVEL = {"无": 0.0, "仅提及": 0.5, "齐备": 1.0}

# v14 口径中文化：方向代码 → 中文（报告与 prompt 显示层用；内部枚举不变）
_DIRECTION_CN_MAP = {"INPUT_COST": "成本端（买入套保）", "OUTPUT_REVENUE": "销售端（卖出套保）"}


def _instruments_score(raw: str | None) -> float | None:
    """工具清单字符串 → C-G4 得分 n/4（期货/期权/掉期/远期）；空 → None。"""
    if not raw:
        return None
    known = {"期货", "期权", "掉期", "远期"}
    items = {s.strip() for s in str(raw).replace("，", ",").split(",") if s.strip()}
    hit = items & known
    return round(len(hit) / 4, 4) if hit else None


def _ratio(numerator, denominator):
    """比值：任一为 None 或分母非正 → None（不插补、不除零）。"""
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator


# ---------------------------------------------------------------------------
# 敞口判断（方向 + 目标自身红线 + 同构 target dict + 表单侧缺口）
# ---------------------------------------------------------------------------

def judge_exposure(form: CompanyForm) -> dict:
    """敞口判断（设计 §10-1）。

    返回 {company_id, company_name, direction, direction_code, commodity,
    as_of, c1, c2, red_line_status, target, form_summary, data_gaps}；
    target 为 Task 5 score_match 同构 dict（short-key 形态），C1/C2 由表单
    notional/cost 现算（裁定 1）。红线用自报数据判（裁定 2）：任一 notional
    或 cost 缺 → c1/c2 有 None → red_line_status 按 fail-closed 给 unknown
    或 hit（可算项触线优先），与案例方判定同规。
    """
    direction_code = _DIRECTION_CODES[form.direction]
    # v14 E：未开展套保 → 明确未建仓，覆盖率按 0 计（不是缺失——是事实性零）
    if form.hedging_started == "未开展":
        c1 = c2 = 0.0
        zero_disclosed = True
    else:
        c1 = _ratio(form.notional_end_100m, form.cost_total_100m)
        c2 = _ratio(form.notional_purchased_100m, form.cost_total_100m)
        zero_disclosed = False
    # v13（情景预设）：目标自报红线按所选经营情景参数包的四线值判——
    # 同样 C1=3%，正常情景 clear、悲观情景 hit_low（低配线收紧至 5%）
    preset = scenario_presets.get_preset(form.business_scenario,
                                         getattr(form, "preset_custom_key", None))
    red_line = red_line_status([{
        "year": _year_of(form.as_of),
        "c1": c1,
        "c2": c2,
        "zero_disclosed": zero_disclosed,
        "source_type": "USER_PROVIDED",   # 自报数据 = 真实口径（设计 §10-1）
    }], red_lines=preset["red_lines"])

    target = {
        "company_id": form.company_id,
        "commodity": form.commodity,
        "direction_code": direction_code,
        "period": form.as_of,
        "notional_end_100m": form.notional_end_100m,
        "notional_purchased_100m": form.notional_purchased_100m,
        "cost_total_100m": form.cost_total_100m,
        "indicators": {
            "A4": form.lithium_dependence,
            "B1": form.lithium_cost_ratio,
            "B2": form.revenue_100m,
            "B3": form.procurement_mode,
            "C3": form.futures_ratio,
            "C4_years_disclosed": form.hedge_years_disclosed,
            "C4_years_required": form.hedge_years_required,
            "D1": form.debt_ratio,
            "D2": form.gross_margin,
            "D3": form.ocf_to_revenue,
            # 框架 v2 C 维治理披露组目标侧值（缺失 → None，不插补）
            "CG1": _SYSTEM_LEVEL.get(form.hedge_system_disclosed),
            "CG2": _ratio(form.authorized_notional_100m, form.cost_total_100m),
            "CG4": _instruments_score(form.hedge_instruments),
            "E1": None,   # E 维预置 None（v2 裁定 1）：由 run_analysis 从
            "E2": None,   # market_reference 注入市场共享行情值，不插补、
            "E3": None,   # 缺参考才降级并记缺口
        },
    }

    gaps: list[str] = []
    missing = [name for name, v in (("期末名义金额", form.notional_end_100m),
                                    ("报告期内购入名义金额", form.notional_purchased_100m))
               if v is None]
    if missing:
        gaps.append("目标侧 " + "、".join(missing) + " 未填报，对应 C1/C2 不可现算"
                    + ("，红线无法排除触线按 unknown 处理" if red_line == "unknown" else ""))
    if form.futures_ratio is None:
        gaps.append("目标侧期货占比（C3）未填报，置 null")
    if form.hedge_years_disclosed is None:
        gaps.append("目标侧连续套保已披露年数（C4）未填报，置 null")
    # E 维不是表单缺口（v2 裁定 1）：E1/E2/E3 是市场共享状态，由 run_analysis
    # 从 market_reference 注入；注入缺值时才在该处记缺口。

    return {"company_id": form.company_id,
            "company_name": form.company_name,
            "direction": form.direction,
            "direction_code": direction_code,
            "commodity": form.commodity,
            "as_of": form.as_of,
            "c1": c1,
            "c2": c2,
            "red_line_status": red_line,
            "hedging_started": form.hedging_started,
            # v33：保证金占用比例确定性预计算（此前 LLM 自算 27.03% 这类衍生值，
            # 违反"LLM 不算分"纪律——明细先算好，LLM 照读）
            "margin_usage_pct": ((form.margin_used_100m / form.authorized_margin_cap_100m * 100)
                                 if (form.margin_used_100m and form.authorized_margin_cap_100m
                                     and form.authorized_margin_cap_100m > 0) else None),
            "hedging_note": ("企业尚未开展套保业务：覆盖率按 0 计（明确未建仓），"
                             "这是\"完全没有保障\"的警示，非操作不当；建议按\"从零建立套保体系\""
                             "路线推进" if form.hedging_started == "未开展" else None),
            # v13 情景预设：所用参数包可追溯 + 系统建议（用户选择优先）
            "scenario": {
                "business_scenario": form.business_scenario,
                "preset_id": preset["preset_id"],
                "preset_name": preset["name"],
                "preset_status": preset.get("param_status"),
                "emphasis": preset.get("emphasis"),
                "red_lines_applied": preset["red_lines"],
                "suggest": scenario_presets.suggest_scenario(form.gross_margin),
            },
            "target": target,
            "form_summary": form.model_dump(),
            "data_gaps": gaps}


# ---------------------------------------------------------------------------
# 采纳分流三分（裁定 5）
# ---------------------------------------------------------------------------

def _fmt(v) -> str:
    """红线明细数值展示（round 4 位；None → 未披露）。仅用于确定性理由串。"""
    if v is None:
        return "未披露"
    return str(round(float(v), 4))


def _line_note(c1, c2) -> str:
    """案例方覆盖率相对红线四线值的确定性描述（全中文表述，v14 口径中文化）。"""
    notes = []
    for name, v, lo, hi in (("年末覆盖率", c1, "c1_low", "c1_high"),
                            ("年内动用覆盖率", c2, "c2_low", "c2_high")):
        if v is None:
            continue
        r = round(v, 4)
        if r < RED_LINES[lo]:
            notes.append(f"{name} {_pct_cn(v)}，低于低配线")
        elif r > RED_LINES[hi]:
            notes.append(f"{name} {_pct_cn(v)}，超过超配线")
        else:
            notes.append(f"{name} {_pct_cn(v)}，处于带内")
    return "、".join(notes) if notes else "案例方覆盖率不可现算（名义金额未披露，禁止插补）"


def _pct_cn(v) -> str:
    """0.004 → "0.4%"（红线明细中文表述用）。"""
    return f"{round(float(v) * 100, 2):g}%"


def _rl_cn(rl) -> str:
    """红线枚举 → 中文（未定/触发/未触发/未知）。"""
    return {"hit": "触发", "clear": "未触发", "unknown": "未定"}.get(rl, "未定")


def _reason(m: dict) -> str:
    """理由摘要：action 与红线明细的确定性拼接，不过 LLM（裁定 5）。"""
    band = m.get("band")
    rl = m.get("red_line_status")
    action = m.get("action") or ""
    iv = m.get("indicator_values") or {}
    line = _line_note((iv.get("C1") or {}).get("case"),
                      (iv.get("C2") or {}).get("case"))
    if action.startswith("反面教材"):
        head = (f"{band}，套保保障判定：存在风险（{line}）——不可参照其操作，"
                f"作反面教材警示")
    elif action.startswith("正面参考"):
        head = f"{band}，套保保障判定：正常（{line}）——披露与套保行为可正面参照"
    elif action.startswith("行业背景"):
        head = f"{band}（红线：{_rl_cn(rl)}）——相似度不足，仅作行业背景参考，不构成可参照案例"
    elif action.startswith("列入案例记录"):
        head = f"{band}，套保保障判定：无法判定（{line}）——质量未定级，参照前须核对原始披露"
    else:  # 出局（ACTION_OUT）
        head = f"{band}（{action}）"
    if m.get("insufficient") is True:
        head += "；coverage 不足 0.6（INSUFFICIENT_DATA），仅备查、不出案例记录"
    return head


def _paper_hedge_flags_safe(store: dict) -> dict:
    """纸面套保标志（similarity._paper_hedge_flags 包装：store 无治理表时静默空）。"""
    try:
        from src.lib.similarity import _paper_hedge_flags
        return _paper_hedge_flags(store)
    except Exception:
        return {}


def split_matches(ranked: list[dict], store: dict) -> dict:
    """采纳分流三分（裁定 5）：返回 {referenceable, not_referenceable, background}。

    - 反面教材 → not_referenceable（不可参照的操作；insufficient 仍进——
      警示方向 fail-safe，理由串注明 coverage 局限）；
    - 正面参考 / 未定级 → referenceable；insufficient（coverage < 0.6，
      方案 §4.6-4 不出案例记录）拦截 → background 备查（fail-closed 不晋级）；
    - 行业背景参考 → background；
    - 出局（G1/G2 拦截或 band < 0.35）→ 不进任何列，仅留 matches 备查。
    每条 entry：{company_id, company_name, match_id, band, total_score,
    red_line_status, action, insufficient, reason}。
    """
    companies = {str(c.get("company_id") or "").split(".")[0]: c
                 for c in store.get("companies", [])}
    paper_flags = _paper_hedge_flags_safe(store)
    referenceable: list[dict] = []
    not_referenceable: list[dict] = []
    background: list[dict] = []
    for m in ranked:
        mid = m.get("match_id") or ""
        company = next((companies[b] for b in companies if f"-REF-{b}-" in mid), {})
        action = m.get("action") or ""
        entry = {"company_id": company.get("company_id"),
                 "company_name": company.get("company_name"),
                 "match_id": mid,
                 "band": m.get("band"),
                 "total_score": m.get("total_score"),
                 "red_line_status": m.get("red_line_status"),
                 "action": action,
                 "insufficient": m.get("insufficient") is True,
                 "reason": _reason(m)}
        # 框架 v2 §5 纸面套保警告（占位规则待专家校准）：承诺高+结果差+无实际
        # 持仓披露 → 强制降入反面教材，理由注明触发依据（确定性规则，非 LLM）
        flag = paper_flags.get(str(company.get("company_id") or "").split(".")[0])
        if flag and not entry["insufficient"] and (
                action.startswith("正面参考") or action.startswith("列入案例记录")):
            entry["paper_hedge_warning"] = flag
            entry["reason"] = (
                f"纸面套保警告：授权承诺强度 {round(flag['cg2_ratio'] * 100, 1):g}%（不低于板块中位 "
                f"{round(flag['block_median'] * 100, 1):g}%），但毛利波动结果代理仅 "
                f"{round(flag['cg5_score'] * 100, 1):g} 分（结果剧烈波动），"
                "且无实际持仓披露——公告与授权齐备、财务结果剧烈波动，疑似纸面套保，"
                "不可参照其操作（占位规则待专家校准）")
            not_referenceable.append(entry)
            continue
        if action.startswith("反面教材"):
            not_referenceable.append(entry)
        elif action.startswith("行业背景"):
            background.append(entry)
        elif m.get("insufficient") is True:
            background.append(entry)
        elif action.startswith("正面参考") or action.startswith("列入案例记录"):
            referenceable.append(entry)
        # 出局：不进任何列
    return {"referenceable": referenceable,
            "not_referenceable": not_referenceable,
            "background": background}


# ---------------------------------------------------------------------------
# 建议 prompt（裁定 3：四规则逐字进 system；只含结构化明细，不含公告原文）
# ---------------------------------------------------------------------------

# 四规则逐字（控制器 2026-12-01 裁定 3；改动即纪律变更，须走计划变更）
ADVICE_RULES = (
    "一、只依据明细，数字照读不许增删改——数字必须按明细中的原样写法照抄："
    "禁止补零或改写小数位数（如把 600 写成 600.00、把 18.6 写成 18.60）；"
    "禁止自选百分比/小数换算形态（明细给 0.32 就写 0.32、给 32% 就写 32%）；"
    "禁止自己计算明细中没有的数字（如用两数相除得出占比——明细没有的数值一律视为暂无数据）。\n"
    "二、条件推断必须“若……则……”句式表达，禁用断言词"
    "[将导致/必然/已造成/实际亏损/公司损失]（直接来源支撑的事实平叙除外）。\n"
    "三、仿真数据的统一说明由系统在报告尾部数据说明节呈现，建议正文不必重复生成数据缺口或仿真说明类章节。\n"
    "四、资料没有的答“暂无数据”并说明缺口。\n"
    "五、全文使用中文表述，禁止出现任何项目内部专用词——包括指标代码（C1/C2/B1/B2/CG1/CG2/CG3/CG4、A3、E1 等）、方向代码（INPUT_COST/OUTPUT_REVENUE）、红线、红线状态、低配、超配等内部词汇——一律换用通俗中文：覆盖率（年末覆盖率/年内动用覆盖率）、碳酸锂成本占比、套保额度占年成本比例、套保制度披露、成本端（买入套保）、销售端（卖出套保）、相似度分档、套保保障判定。\n"
    "六、建议正文的子标题使用描述性短语（如【当前保障评估】【改进方向】），禁止使用中文数字序号（一、二、三），也不要复述系统各章节的标题结构。"
)

# 读者身份附加规则（2026-12-03 负责人需求：结论一致、表述分层）。
# boss 版追加——只动表述层，数字照读与纪律规则不变；
# audience 参数（"analyst"/"boss"）由 CLI 读者选择传入。
AUDIENCE_BOSS_RULE = (
    "六、读者是企业经营者：用经营语言表达，避免金融术语，"
    "结论先行；数字仍须照读原文。"
)


def build_advice_prompt(analysis: dict, audience: str = "analyst",
                        extra_docs: list[dict] | None = None) -> str:
    """纯函数：敞口分析 dict → 完整建议 prompt。

    内容仅三类结构化明细：matches 九键 JSON + 表单摘要 + 缺口清单，外加
    逐字四规则（run_analysis 将整段作为 system 消息发出）。不含任何公告原文。
    analysis 允许只含部分键（exposure/matches/data_gaps 均可缺省）。
    audience="boss" 时追加经营者读者规则（表述分层、结论不变）。
    """
    exposure = analysis.get("exposure") or {}
    matches = analysis.get("matches") or []
    gaps = analysis.get("data_gaps") or []
    summary = exposure.get("form_summary")
    if summary is None:
        summary = {k: exposure.get(k) for k in
                   ("company_id", "company_name", "direction", "direction_code", "as_of")}
    # v33：九键里的 red_line_status 裸枚举（clear/hit）译成中文再进 prompt——
    # LLM 有照抄输入明细的前科（"判定为 clear"泄漏），bundle 输出不受影响
    _rl_cn_p = {"hit": "存在风险", "clear": "正常", "unknown": "无法判定"}
    nine = []
    for m in matches:
        d = {k: m.get(k) for k in MATCH_KEYS}
        if d.get("red_line_status"):
            d["red_line_status"] = _rl_cn_p.get(d["red_line_status"], d["red_line_status"])
        nine.append(d)
    rules = ADVICE_RULES + ("\n" + AUDIENCE_BOSS_RULE if audience == "boss" else "")
    lines = ["【角色】企业套保风险分析助手，基于结构化明细撰写分析建议。",
             "【输出纪律】",
             rules]
    if extra_docs:
        lines += ["【用户上传资料】（企业自行提供，视为已核实用户提供数据，"
                  "引用时注明出自用户上传文件）"]
        lines += [f"- {d['filename']}：{d['text'][:1500]}" for d in extra_docs]
    # v33：判定枚举先译成中文再进 prompt（此前裸值 clear/hit 会原文泄漏进建议——
    # 规则五禁内部词，但 LLM 照抄了输入明细里的英文枚举）
    rl_cn = {"hit": "存在风险", "clear": "正常", "unknown": "无法判定"}.get(
        exposure.get("red_line_status") or "", "无法判定")
    # v33：保证金口径预计算值随敞口判断进 prompt（LLM 照读，不自算）
    mu = summary.get("margin_used_100m")
    mc = summary.get("authorized_margin_cap_100m")
    margin_line = (f"，保证金占用比例（已用 {mu:g} 亿 ÷ 授权上限 {mc:g} 亿）"
                   f"＝ {exposure['margin_usage_pct']:.1f}%"
                   if exposure.get("margin_usage_pct") is not None else "")
    lines += ["【目标企业表单摘要】",
             json.dumps(summary, ensure_ascii=False),
             f"【敞口判断】方向 {exposure.get('direction') or '?'}"
             f"（{_DIRECTION_CN_MAP.get(exposure.get('direction_code') or '', '未判定')}），"
             f"套保保障程度判定：{rl_cn}"
             + (f"，年末覆盖率 {exposure['c1'] * 100:.2f}%、年内动用覆盖率 {exposure['c2'] * 100:.2f}%"
                if exposure.get("c1") is not None and exposure.get("c2") is not None else "")
             + margin_line,
             "【匹配明细】（九键结构化 JSON，全部分数由确定性代码算定）",
             json.dumps(nine, ensure_ascii=False),
             "【缺口清单】",
             json.dumps(gaps, ensure_ascii=False)]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 数字照读集合与主流程
# ---------------------------------------------------------------------------

# 目标侧 E 维共享行情参考的注入源键（market_reference 单例表 → 短键）
_E_MARKET_KEYS = (("E1", "E1_price_percentile"),
                  ("E2", "E2_vol_percentile"),
                  ("E3", "E3_basis_rate"))


def _market_reference(store: dict) -> dict:
    """store 中的单例行情参考（data_store 兼容行表/单例两种装载形态）。"""
    ref = store.get("market_reference") or {}
    if isinstance(ref, list):
        ref = ref[0] if ref else {}
    return ref if isinstance(ref, dict) else {}


def _inject_market_e(exp: dict, store: dict) -> list[str]:
    """目标侧 E 维注入（v2 裁定 1，控制器 2026-12-03）。

    E1/E2/E3 是市场共享状态（方案 §4.4：E1/E2 为目标基准日行情分位、E3
    两家共用同一条基差），企业表单不收集，由系统从 store["market_reference"]
    注入 target.indicators（原地修改，exposure 随 run_analysis 返回时已带值）。
    仅在表单侧预置 None 时注入——不覆盖任何已填值；注入不改变 provenance：
    exposure["market_reference"] 记 {as_of, source_type, source_note}。
    返回缺值的 E 键列表（供缺口清单）：缺文件或缺值 fail-honest，不插补。
    """
    ref = _market_reference(store)
    ind = exp["target"]["indicators"]
    missing = []
    for code, key in _E_MARKET_KEYS:
        if ind.get(code) is None:
            v = ref.get(key)
            if v is None:
                missing.append(code)
            else:
                ind[code] = v
    if ref:
        exp["market_reference"] = {k: ref.get(k)
                                   for k in ("as_of", "source_type", "source_note")}
    return missing


def _payload_numbers(text: str) -> set[str]:
    """prompt 载荷中出现过的一切数字串（裁定 4：LLM 看到什么才允许写什么）。

    另收整数拼写变体：JSON repr 写 "130.0" 而行文写 "130" 是同值异形，
    数字本身未增删改（非模糊匹配——除该尾零形态外不做任何变换）。
    """
    out: set[str] = set()
    for tok in _NUM_TOKEN_RE.findall(text):
        t = tok.replace(",", "").replace("，", "")
        out.add(t)
        m = _INT_SPELLING_RE.match(t)
        if m:
            out.add(m.group(1))
        try:  # ×100 同值异形（0.0915 → 9.15）：仅比值 token（0 < v ≤ 1）
            # 才有百分比形态——量纲数字（如 5.0 亿元）×100 会撞车放行编造值
            # （2026-12-03 实测误报两连：先修 9.15 误拦，后堵 500 误放）
            f = float(t)
            if 0 < f <= 1:
                out.add(f"{f * 100:.2f}".rstrip("0").rstrip("."))
        except ValueError:
            pass
    return out


def _unverified_note(flagged: list[str]) -> str:
    return "⚠ 未核验数字：" + "、".join(flagged) + "（未能在结构化明细中核验到，请勿采信）"


def run_analysis(form: CompanyForm, store: dict,
                 llm: Callable = chat, audience: str = "analyst",
                 extra_docs: list[dict] | None = None) -> dict:
    """表单分析流主管线。

    敞口判断 → E 维共享行情注入（v2 裁定 1）→ 案例库逐企业 score_match →
    rank_matches 采纳排序 → split_matches 三分 → build_advice_prompt →
    llm 建议 → check_numbers 后处理（未核验数字尾部标注，不删正文）。
    audience（"analyst"/"boss"）只影响建议的表述层级，结论与数字同源。

    返回 {exposure, matches（排序后，含 insufficient 标记）, referenceable,
    not_referenceable, background, advice, data_gaps}（brief 六键 + 裁定 5
    要求单列的 background）。缺口清单 = 表单侧缺口 + 案例方数据缺口 +
    仿真档案声明（DEMO_ASSUMPTION 数值不得作为真实结论引用）。
    llm 默认真实 chat（temperature 0，哈希台账由 chat 记）；测试注入替身。
    """
    exp = judge_exposure(form)
    missing_e = _inject_market_e(exp, store)
    target = exp["target"]
    # v33：自匹配剔除——目标企业本身也在案例库（如宁德 300750.SZ 既是用户
    # 也是案例）时，自己不能做自己的参照标杆（与档案页相似企业同规剔除）。
    # 键归一为交易所前缀，兼容 .SZ/.SH 后缀写法差异。
    target_code = str(form.company_id or "").split(".")[0]
    matches = [score_match(target, company, store)
               for company in store.get("companies", [])
               if str(company.get("company_id") or "").split(".")[0] != target_code]
    self_excluded = len(matches) < len(store.get("companies", []))
    ranked = rank_matches(matches)
    split = split_matches(ranked, store)
    gaps = list(exp["data_gaps"])
    if self_excluded:
        gaps.insert(0, f"目标企业 {form.company_name}（{form.company_id}）本身在案例库内，"
                       "相似度与参照结论已剔除自匹配（自己不做自己的标杆）")
    if missing_e:
        gaps.append("目标侧 E 维（" + "、".join(missing_e) + "）共享行情参考缺值"
                    "（data/market_reference.json 未配置），置 null，配对 coverage 相应下降")
    for company in store.get("companies", []):
        name = company.get("company_name") or company.get("company_id")
        if company.get("source_type") == "DEMO_ASSUMPTION":
            gaps.append(f"案例方 {name}（{company.get('company_id')}）档案为仿真数据"
                        f"（DEMO_ASSUMPTION），数值不得作为真实结论引用")
        for g in company.get("data_gaps", []):
            gaps.append(f"案例方 {name}：{g}")

    analysis = {"exposure": exp, "matches": ranked, "data_gaps": gaps,
                "referenceable": split["referenceable"],
                "not_referenceable": split["not_referenceable"],
                "background": split["background"]}
    prompt = build_advice_prompt(analysis, audience=audience,
                                 extra_docs=extra_docs)
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": "请依据以上明细与纪律输出分析建议。"}]
    advice = llm(messages) or ""

    flagged = check_numbers(advice, _payload_numbers(prompt))
    if flagged:
        advice = advice + "\n\n" + _unverified_note(flagged)

    # v30：建议子标题去中文数字序号（与报告主节头区分）——行首"一、二、…"→"▍"
    cn_head = re.compile(r"^([一二三四五六七八九十]+)、", re.M)
    advice = cn_head.sub("▍", advice)

    return {"exposure": exp,
            "matches": ranked,
            "referenceable": split["referenceable"],
            "not_referenceable": split["not_referenceable"],
            "background": split["background"],
            "advice": advice,
            "data_gaps": gaps,
            "data_statement": _data_statement(store, exp)}


# v14 A5：报告尾部"数据说明"统一节（老师要求：仿真数据报告最后说清楚）
_FIELD_CN = {
    "B1_lithium_cost_ratio": "碳酸锂成本占比",
    "B3_procurement_mode": "采购模式",
    "notional_end_100m": "年末持仓名义金额",
    "notional_purchased_100m": "期内购入名义金额",
    "inventory_100m": "期末存货",
    "inventory_days": "存货周转天数",
}


def _data_statement(store: dict, exp: dict) -> dict:
    """数据来源统计（确定性）：真实 / WIND 实算 / 仿真占位 三类计数 + 声明。"""
    demo_fields: dict[str, int] = {}
    real_fields = 0
    for c in (store.get("companies") or []):
        for note in (c.get("transcription_notes") or []):
            if note.get("source_type") == "DEMO_ASSUMPTION":
                fcn = _FIELD_CN.get(note.get("field") or "", note.get("field") or "")
                demo_fields[fcn] = demo_fields.get(fcn, 0) + 1
            else:
                real_fields += 1
    deriv_rows = store.get("deriv_notes") or []
    deriv_demo = sum(1 for r in deriv_rows if r.get("source_type") == "DEMO_ASSUMPTION")
    deriv_real = sum(1 for r in deriv_rows if r.get("source_type") == "REAL")
    fin_rows = store.get("financials") or []
    inv_sim = sum(1 for r in fin_rows if r.get("inventory_simulated"))
    target_id = exp.get("company_id")
    target_demo = target_id in {c.get("company_id") for c in (store.get("companies") or [])
                                if any(n.get("source_type") == "DEMO_ASSUMPTION"
                                       for n in (c.get("transcription_notes") or []))}
    return {
        "kind": "DataStatement",
        "real": {
            "financial_series": len({r.get("company_id") for r in fin_rows
                                     if r.get("source_type") == "REAL"}),
            "deriv_notes_real_rows": deriv_real,
            "transcription_real_entries": real_fields,
        },
        "simulated": {
            "c1_c2_companies": len({r.get("company_id") for r in deriv_rows
                                    if r.get("source_type") == "DEMO_ASSUMPTION"}),
            "deriv_notes_demo_rows": deriv_demo,
            "inventory_rows": inv_sim,
            "fields_by_name": demo_fields,
        },
        "target_in_library": target_id in {c.get("company_id") for c in (store.get("companies") or [])},
        "declaration": ("本报告采用\"逻辑优先\"演示口径：推理链完整呈现，库内缺失数据以仿真值占位"
                        "（严格标注），真实数据与仿真数据在上方分类列明。仿真值系行业合理区间推断，"
                        "不得作为真实结论引用；全部真实替换后将逐字段公示来源。"),
    }
