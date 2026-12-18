"""render/charts.py：SVG 图表生成（R2）。

从 LogicalView 的派生数据（CALC-/SCN-/CHK-）绘图，禁止重算定价。
返回 data URI（base64 SVG），供 html.py 以 <img> 内联。
"""

from __future__ import annotations

import base64
from io import BytesIO

import logging

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# 中文字体缺 bold 时 matplotlib 会刷屏告警；渲染效果不受影响，这里静音
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
import numpy as np
from matplotlib.patches import FancyBboxPatch

from ..contracts.logical import LogicalView
from .formatter import format_numeric
from .labels import commodity_zh, company_short

plt.rcParams["font.sans-serif"] = [
    "Microsoft YaHei",
    "SimHei",
    "SimSun",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
]
plt.rcParams["axes.unicode_minus"] = False
# 固定 SVG 内部 id 的盐值：同一输入两次导出字节一致（编译缓存与可复现性依赖此性质）
plt.rcParams["svg.hashsalt"] = "derivreport"

_SCENARIO_LABELS = {"OPTIMISTIC": "乐观", "NEUTRAL": "中性", "PESSIMISTIC": "悲观"}

_LAYER_LABELS = {"MACRO": "宏观", "INDUSTRY": "产业", "COMPANY": "企业"}

_SIDE_LABELS = {"BUY": "买入", "SELL": "卖出"}
_OPTION_LABELS = {"CALL": "看涨", "PUT": "看跌"}

_DIRECTION_LABEL = {
    "INPUT_COST": "采购成本上行",
    "OUTPUT_REVENUE": "收入端承压",
}


def _to_data_uri(fig: plt.Figure) -> str:
    buf = BytesIO()
    # metadata={"Date": None}：去掉 SVG 里的生成时间戳，保证同输入字节一致
    fig.savefig(buf, format="svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def scenario_comparison(view: LogicalView) -> str:
    """图 5：三情景下对冲前后现金流对比（S09）。"""
    scs = [s for s in view.scenarios if s.numeric_fields]
    if not scs:
        return ""
    names = [_SCENARIO_LABELS.get(s.scenario_type or "", s.run_id) for s in scs]
    unhedged = [float(s.numeric_fields["unhedged_cashflow"].value) / 1e8 for s in scs]
    hedged = [float(s.numeric_fields["hedged_cashflow"].value) / 1e8 for s in scs]

    x = np.arange(len(names))
    width = 0.35
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    bars1 = ax.bar(x - width / 2, unhedged, width, label="未对冲现金流", color="#e74c3c", alpha=0.85)
    bars2 = ax.bar(x + width / 2, hedged, width, label="对冲后现金流", color="#27ae60", alpha=0.85)

    for bars, vals in ((bars1, unhedged), (bars2, hedged)):
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.2f}", ha="center", va="bottom", fontsize=8)

    ax.set_xlabel("价格情景")
    ax.set_ylabel("现金流（亿元）")
    ax.set_xticks(x)
    ax.set_xticklabels(names)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    return _to_data_uri(fig)


def price_history(view: LogicalView) -> str:
    """图 4：碳酸锂期货主连收盘价走势（S08）。"""
    pts = view.market_snapshot.price_series
    if not pts:
        return ""
    dates = [p.as_of for p in pts]
    closes = [float(p.value) / 1e4 for p in pts]

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(dates, closes, color="#1f4e8c", linewidth=1.5)

    imax = closes.index(max(closes))
    ax.annotate(f"区间高点 {closes[imax]:.2f}", xy=(dates[imax], closes[imax]),
                xytext=(-80, 12), textcoords="offset points", fontsize=8, color="#c0392b",
                arrowprops=dict(arrowstyle="->", color="#c0392b", lw=0.8))

    ax.set_xlabel("日期")
    ax.set_ylabel("收盘价（万元/吨）")
    ax.grid(alpha=0.25)
    fig.autofmt_xdate()
    return _to_data_uri(fig)


def payoff_diagram(view: LogicalView) -> str:
    """图 7：领式期权组合损益结构（S07）。

    两腿期权损益随标的价格的分段线性叠加，属确定性结构，非重新定价。
    """
    legs = view.contract_terms.legs
    if not legs:
        return ""

    def _pnl(S: float) -> float:
        total = 0.0
        for leg in legs:
            strike = float(leg.strike.value)
            premium = float(leg.premium_per_unit.value) if leg.premium_per_unit else 0.0
            intrinsic = max(S - strike, 0) if leg.option_type == "CALL" else max(strike - S, 0)
            sign = 1 if leg.side == "BUY" else -1
            total += sign * (intrinsic - premium)
        return total

    strikes = [float(l.strike.value) for l in legs]
    lo = min(strikes) * 0.8
    hi = max(strikes) * 1.2
    S = np.linspace(lo, hi, 400)
    pnl = np.array([_pnl(s) for s in S])

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.plot(S / 1e4, pnl, color="#2b6cb0", linewidth=2)
    ax.axhline(0, color="gray", linestyle="--", alpha=0.5)
    for l in legs:
        label = f"{_SIDE_LABELS.get(l.side, '')}{_OPTION_LABELS.get(l.option_type, '')} 执行价 {float(l.strike.value)/1e4:.1f} 万"
        ax.axvline(float(l.strike.value) / 1e4, color="#ed8936", linestyle="--", alpha=0.6, label=label)
    ax.set_xlabel("标的价格（万元/吨）")
    ax.set_ylabel("组合损益（元/吨）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.25)
    return _to_data_uri(fig)


def exposure_sensitivity(view: LogicalView) -> str:
    """图 10：敞口成本敏感性（S11）。

    每吨涨价 × 未覆盖敞口的确定性算术，不涉及定价模型。
    """
    uncovered = view.coverage_check.uncovered_quantity
    if uncovered is None:
        return ""
    monthly_exposure = float(uncovered.value)

    # 对冲期（月）：取风险路径的对冲期，缺省 6
    horizon = 6
    for rp in view.risk_paths:
        if rp.hedge_horizon_months is not None:
            horizon = int(rp.hedge_horizon_months)
            break

    deltas = np.array([0, 5000, 10000, 20000, 30000, 50000])
    monthly_cost = deltas * monthly_exposure / 1e4  # 万元/月
    horizon_cost = deltas * monthly_exposure * horizon / 1e8  # 亿元/对冲期

    fig, ax1 = plt.subplots(figsize=(7.5, 4.2))
    bars = ax1.bar(deltas / 1e4, monthly_cost, width=0.28, color="#2b6cb0", alpha=0.85,
                   label="月度成本增量（万元）")
    ax1.set_xlabel(f"{commodity_zh(view)}价格上涨幅度（万元/吨）")
    ax1.set_ylabel("月度成本增量（万元）")
    ax1.grid(axis="y", alpha=0.25)
    for b, v in zip(bars, monthly_cost):
        if v > 0:
            ax1.text(b.get_x() + b.get_width() / 2, v * 0.94, f"{v:,.0f}",
                     ha="center", va="top", fontsize=7.5, color="white", fontweight="bold")

    ax2 = ax1.twinx()
    ax2.plot(deltas / 1e4, horizon_cost, color="#c0392b", marker="o", linewidth=2,
             label=f"{horizon} 个月累计成本增量（亿元）")
    ax2.set_ylabel(f"{horizon} 个月累计成本增量（亿元）")

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=8)
    return _to_data_uri(fig)


def risk_path_diagram(view: LogicalView) -> str:
    """图 1：风险传导路径图（S03）。三层风险因子汇聚到敞口方向，再指向盈利影响。"""
    paths = view.risk_paths
    if not paths:
        return ""

    by_layer: dict[str, list[str]] = {"MACRO": [], "INDUSTRY": [], "COMPANY": []}
    for p in paths:
        for f in p.factors:
            if f.name not in by_layer[f.layer]:
                by_layer[f.layer].append(f.name)

    direction = _DIRECTION_LABEL.get(paths[0].exposure_direction, "敞口变化")

    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    ax.axis("off")
    ax.set_xlim(0, 10.6)
    ax.set_ylim(0, 7.0)

    # 三层框：等高、等间距、互不重叠
    boxes = {
        "MACRO": (4.70, 6.40),
        "INDUSTRY": (2.55, 4.25),
        "COMPANY": (0.40, 2.10),
    }
    box_x, box_w = 0.40, 3.40

    for layer, (bottom, top) in boxes.items():
        cx = box_x + box_w / 2
        ax.add_patch(
            FancyBboxPatch(
                (box_x, bottom), box_w, top - bottom,
                boxstyle="round,pad=0.02,rounding_size=0.12",
                fc="#eef3fa", ec="#2b6cb0", lw=1.3,
            )
        )
        ax.text(cx, top - 0.30, f"{_LAYER_LABELS[layer]}因素",
                ha="center", va="top", fontsize=10, fontweight="bold", color="#1a365d")
        factors = by_layer.get(layer, [])
        ax.text(cx, top - 0.80, "\n".join("· " + n for n in factors),
                ha="center", va="top", fontsize=8.8, color="#2d3748")

    # 传导框
    ax.add_patch(
        FancyBboxPatch((4.85, 2.55), 2.15, 1.70, boxstyle="round,pad=0.02,rounding_size=0.12",
                       fc="#fff7ed", ec="#ed8936", lw=1.6)
    )
    ax.text(5.92, 3.40, direction, ha="center", va="center",
            fontsize=11.5, color="#c05621", fontweight="bold")

    # 影响框
    ax.add_patch(
        FancyBboxPatch((7.65, 2.55), 2.15, 1.70, boxstyle="round,pad=0.02,rounding_size=0.12",
                       fc="#fdecea", ec="#c0392b", lw=1.6)
    )
    ax.text(8.72, 3.40, "毛利挤压\n盈利风险", ha="center", va="center",
            fontsize=11.5, color="#a93226", fontweight="bold")

    # 箭头：每层框右侧中点 → 传导框左侧中点（起点在框外，不穿文字）
    for bottom, top in boxes.values():
        yc = (bottom + top) / 2
        ax.annotate("", xy=(4.85, 3.40), xytext=(3.85, yc),
                    arrowprops=dict(arrowstyle="-|>", color="#718096", lw=1.3,
                                    shrinkA=0, shrinkB=1))
    # 传导 → 影响
    ax.annotate("", xy=(7.65, 3.40), xytext=(7.02, 3.40),
                arrowprops=dict(arrowstyle="-|>", color="#c0392b", lw=2.0, shrinkA=0, shrinkB=1))

    return _to_data_uri(fig)


def case_shock_comparison(view: LogicalView) -> str:
    """图 2：可比案例冲击幅度对比（S05）。过滤无实际冲击的案例。"""
    filtered: list[tuple[str, float]] = []
    for c in view.case_records:
        if c.shock_magnitude is None:
            continue
        v = float(c.shock_magnitude.value)
        if c.shock_magnitude.unit == "ratio":
            v *= 100
        if abs(v) < 1e-9:
            continue
        filtered.append((c.case_id, v))
    if not filtered:
        return ""

    names = [n for n, _ in filtered]
    shocks = [v for _, v in filtered]

    fig, ax = plt.subplots(figsize=(7.5, 4))
    colors = ["#c0392b" if v >= 0 else "#1a7f4b" for v in shocks]
    bars = ax.bar(names, shocks, color=colors, alpha=0.85)
    ax.set_xlabel("可比案例")
    ax.set_ylabel("冲击幅度（%）")
    ax.grid(axis="y", alpha=0.3)
    for b, v in zip(bars, shocks):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:+.1f}%", ha="center",
                va="bottom" if v >= 0 else "top", fontsize=9)
    return _to_data_uri(fig)


_DEMAND_LAYER_LABELS = {
    "COST_CONTROL": "成本控制",
    "SUPPLY_SECURITY": "供应保障",
    "STRATEGIC_HEDGE": "战略对冲",
}


def _wrap_cn(text: str, width: int) -> str:
    """中文按字数换行。"""
    return "\n".join(text[i : i + width] for i in range(0, len(text), width))


def company_profile_chart(view: LogicalView) -> str:
    """图 1：企业产业链位置与画像（S02）。上游原料 → 企业 → 下游客户。"""
    prof = view.company_profile
    if not prof.company_name:
        return ""

    ff = prof.financial_features
    cost_ratio = ff.get("core_cost_ratio")
    cust_conc = ff.get("customer_concentration")

    fig, ax = plt.subplots(figsize=(9.6, 5.0))
    ax.axis("off")
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.0)

    # 顶部：企业名 + 副标题
    ax.text(6.0, 5.60, prof.company_name, ha="center", va="center",
            fontsize=13, fontweight="bold", color="#1a365d")
    sub = " · ".join(x for x in (prof.industry, prof.sub_industry, prof.listing_code) if x)
    ax.text(6.0, 5.12, sub, ha="center", va="center", fontsize=9, color="#718096")

    # 上游原材料
    ax.add_patch(FancyBboxPatch((0.35, 1.55), 2.95, 2.6, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="#f4f7fb", ec="#8fa8c8", lw=1.2))
    ax.text(1.82, 3.75, "上游原材料", ha="center", va="center", fontsize=9.5, color="#2d3748", fontweight="bold")
    ax.text(1.82, 3.20, _wrap_cn(prof.key_raw_material or "—", 9), ha="center", va="center",
            fontsize=9, color="#2b6cb0")
    if cost_ratio is not None:
        ax.text(1.82, 2.25, f"成本占比 {format_numeric(cost_ratio)}", ha="center", va="center",
                fontsize=8.5, color="#c05621")

    # 企业（中，突出）
    ax.add_patch(FancyBboxPatch((4.05, 1.30), 3.90, 3.10, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="#eef3fa", ec="#2b6cb0", lw=1.8))
    ax.text(6.0, 3.85, f"{company_short(view)}（本企业）", ha="center", va="center", fontsize=10,
            color="#1a365d", fontweight="bold")
    ax.text(6.0, 3.30, _wrap_cn(prof.main_product or "—", 10), ha="center", va="center",
            fontsize=9.5, color="#2b6cb0")
    if prof.capacity_note:
        ax.text(6.0, 2.30, _wrap_cn(prof.capacity_note, 16), ha="center", va="center",
                fontsize=8, color="#4a5568")

    # 下游客户
    ax.add_patch(FancyBboxPatch((8.70, 1.55), 2.95, 2.6, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="#f4f7fb", ec="#8fa8c8", lw=1.2))
    ax.text(10.17, 3.75, "下游客户", ha="center", va="center", fontsize=9.5, color="#2d3748", fontweight="bold")
    ax.text(10.17, 3.15, _wrap_cn(prof.major_customers or "—", 8), ha="center", va="center",
            fontsize=7.6, color="#2b6cb0")
    if cust_conc is not None:
        ax.text(10.17, 2.15, f"客户集中度 {format_numeric(cust_conc)}", ha="center", va="center",
                fontsize=8.5, color="#c05621")

    # 箭头：原料 → 企业 → 客户
    ax.annotate("", xy=(4.05, 2.85), xytext=(3.30, 2.85),
                arrowprops=dict(arrowstyle="-|>", color="#718096", lw=2.2))
    ax.annotate("", xy=(8.70, 2.85), xytext=(7.95, 2.85),
                arrowprops=dict(arrowstyle="-|>", color="#718096", lw=2.2))

    # 底部：规模
    if prof.scale_tier:
        ax.text(6.0, 0.55, "规模：" + prof.scale_tier, ha="center", va="center",
                fontsize=8, color="#718096")

    return _to_data_uri(fig)


def demand_layer_chart(view: LogicalView) -> str:
    """图 3：需求分层（S04）。按优先级排列的 3 条需求。"""
    needs = view.demand_profile.needs
    if not needs:
        return ""
    needs = sorted(needs, key=lambda n: n.priority if n.priority is not None else 99)

    n = len(needs)
    fig, ax = plt.subplots(figsize=(9, 3.3))
    ax.axis("off")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 3.1)

    cw = 9.2 / n
    palette = ["#2b6cb0", "#4a7fb5", "#7fa3c9"]
    for i, need in enumerate(needs):
        x = 0.4 + i * cw
        color = palette[i % len(palette)]
        ax.add_patch(
            FancyBboxPatch((x, 0.25), cw - 0.22, 2.35, boxstyle="round,pad=0.02,rounding_size=0.12",
                           fc="#eef3fa", ec=color, lw=1.4)
        )
        cx = x + (cw - 0.22) / 2
        ax.text(cx, 2.25, f"优先级 {need.priority}", ha="center", va="center", fontsize=8,
                color="white", bbox=dict(boxstyle="round,pad=0.25", fc=color, ec="none"))
        layer = _DEMAND_LAYER_LABELS.get(need.layer, need.layer or "")
        ax.text(cx, 1.60, layer, ha="center", va="center", fontsize=11.5, color="#1a365d", fontweight="bold")
        text = need.need_statement
        wrapped = "\n".join(text[j : j + 14] for j in range(0, len(text), 14))
        ax.text(cx, 0.95, wrapped, ha="center", va="center", fontsize=8.5, color="#4a5568")

    return _to_data_uri(fig)


def clause_match_matrix(view: LogicalView) -> str:
    """图 5：风险—条款匹配关系（S06）。左侧风险路径，右侧条款，箭头标注匹配强度与理由。"""
    matches = view.design_rationale.clause_risk_matches
    if not matches:
        return ""

    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    matches = sorted(matches, key=lambda m: order.get(m.match_strength, 3))
    risks = sorted({m.risk_id for m in matches})
    direction = ""
    if view.risk_paths:
        direction = _DIRECTION_LABEL.get(view.risk_paths[0].exposure_direction, "")

    n = len(matches)
    box_h, gap, top_pad = 1.15, 0.30, 0.55
    total_h = n * box_h + (n - 1) * gap
    ymax = total_h + top_pad * 2

    fig, ax = plt.subplots(figsize=(9.4, max(2.0, ymax * 0.95)))
    ax.axis("off")
    ax.set_xlim(0, 12)
    ax.set_ylim(0, ymax)

    # 左：风险路径
    risk_w = 3.1
    risk_h = min(total_h, 2.3)
    risk_y = top_pad + (total_h - risk_h) / 2
    ax.add_patch(FancyBboxPatch((0.3, risk_y), risk_w, risk_h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="#fdecea", ec="#c0392b", lw=1.8))
    cx_risk = 0.3 + risk_w / 2
    ax.text(cx_risk, risk_y + risk_h - 0.32, "风险路径", ha="center", va="center",
            fontsize=9.5, color="#a93226", fontweight="bold")
    ax.text(cx_risk, risk_y + risk_h / 2 - 0.10, "\n".join(risks), ha="center", va="center",
            fontsize=9.5, color="#2d3748")
    if direction:
        ax.text(cx_risk, risk_y + 0.28, direction, ha="center", va="center",
                fontsize=8.5, color="#c05621")

    # 右：条款（按匹配强度从上到下）
    clause_x, clause_w = 5.1, 6.5
    strength_color = {"HIGH": "#2b6cb0", "MEDIUM": "#8fa8c8", "LOW": "#cbd5e0"}
    strength_label = {"HIGH": "高", "MEDIUM": "中", "LOW": "低"}
    for i, m in enumerate(matches):
        y = top_pad + (n - 1 - i) * (box_h + gap)
        color = strength_color.get(m.match_strength, "#8fa8c8")
        ax.add_patch(FancyBboxPatch((clause_x, y), clause_w, box_h,
                                    boxstyle="round,pad=0.02,rounding_size=0.10",
                                    fc="#eef3fa", ec=color, lw=1.4))
        ax.text(clause_x + 0.22, y + box_h - 0.30, m.clause_field, ha="left", va="center",
                fontsize=9.5, color="#1a365d", fontweight="bold")
        if m.rationale:
            ax.text(clause_x + 0.22, y + box_h - 0.72, _wrap_cn(m.rationale, 22), ha="left", va="center",
                    fontsize=7.8, color="#4a5568")
        ax.annotate("", xy=(clause_x, y + box_h / 2), xytext=(0.3 + risk_w, y + box_h / 2),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=1.8))
        ax.text((0.3 + risk_w + clause_x) / 2, y + box_h / 2 + 0.12,
                strength_label.get(m.match_strength, ""), ha="center", va="bottom",
                fontsize=8.5, color=color, fontweight="bold")

    return _to_data_uri(fig)
