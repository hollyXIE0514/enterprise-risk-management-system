"""render/lite.py：精炼版（report-template-lite.md v0.2）文档装配与图表。

模板要求的版式骨架：
- 封面方案要素卡（5–8 行）
- 8 章正文（S01–S08），共 10 张表、3 幅图（CHART-04 / CHART-01 / CHART-03）
- 所有数值以 mr 片段引用 LITE-001 或既有运行号，系统代码回填。
"""

from __future__ import annotations

import base64
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ..claims.lite import _info
from ..contracts.doc_model import Block, Column, CoverItem, DocModel, Row, Segment
from ..contracts.logical import DirectionCode, LogicalView
from ..lite_metrics import (
    GRID_SIZE,
    LITE_RUN_ID,
    _procurement_legs,
    _structure_unit_cost,
    build_lite_numeric,
)
from ..report_spec import LITE_CHAPTER_TITLES, LITE_SPEC
from .charts import _to_data_uri
from .doc_builder import mr_ref, text_segment
from .inline import parse_segments
from .labels import company_short, commodity_zh
from .numbering import assign_numbers

_SCENARIO_ZH = {"PESSIMISTIC": "悲观情景", "NEUTRAL": "中性情景", "OPTIMISTIC": "乐观情景"}
_CN_NUM = "一二三四五"


def _t(text: str) -> Segment:
    return text_segment(text)


def _mr(field: str, fmt: str = "full") -> Segment:
    return mr_ref(f"{LITE_RUN_ID}.{field}", fmt=fmt)


def _cell(*segs: Segment | None) -> list[Segment]:
    return [s for s in segs if s is not None] or [text_segment("—")]


def _band(low_field: str, high_field: str) -> list[Segment]:
    return [_mr(low_field), _t(" 至 "), _mr(high_field)]


def _has(fields: dict, name: str) -> bool:
    return name in fields


def _table(block_id: str, chapter_id: str, table_id: str, owner: str, caption: str,
           columns: list[Column], rows: list[Row]) -> Block:
    return Block(
        block_id=block_id,
        type="table",
        chapter_id=chapter_id,
        table_id=table_id,
        owner_claim_id=owner,
        caption=caption,
        columns=columns,
        rows=rows,
        origin="system",
    )


def _figure(block_id: str, chapter_id: str, chart_id: str, src: str, caption: str) -> Block:
    return Block(
        block_id=block_id,
        type="figure",
        chapter_id=chapter_id,
        chart_id=chart_id,
        src=src,
        figure_caption=caption,
        origin="system",
    )


# ---------------------------------------------------------------------------
# 十张表
# ---------------------------------------------------------------------------


def _kpi_table(view, block_id, owner, info) -> Block:
    multi = info["multi"]
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    rows = [
        Row(row_id="R1", cells={"kpi": _cell(_t("月采购敞口")),
                                "value": _cell(_mr("monthly_exposure")),
                                "note": _cell(_t("按浮动采购量口径核算"))}),
        Row(row_id="R2", cells={"kpi": _cell(_t("净权利金")),
                                "value": _cell(_mr("net_premium")),
                                "note": _cell(_t(
                                    "不新增套保，无新增权利金" if info["facts"].is_baseline else
                                    "期货模式不产生期权权利金" if info["facts"].is_futures_only else
                                    "买入期权支出减卖出期权收入" if info["facts"].has_sell_leg else
                                    "买入期权支出合计"))}),
        Row(row_id="R3", cells={"kpi": _cell(_t("权利金资金成本")),
                                "value": _cell(_mr("funding_cost")),
                                "note": _cell(_t("按上游利率与期限计算；未提供利率时按零计并标注"))}),
        Row(row_id="R4", cells={"kpi": _cell(_t("月度管理成本")),
                                "value": _cell(_mr("monthly_management_cost")),
                                "note": _cell(_t("净权利金加权利金资金成本"))}),
        Row(row_id="R5", cells={"kpi": _cell(_t("有效成本带" if input_cost else "有效回款带")),
                                "value": _cell(*_band("effective_cost_lower", "effective_cost_upper")),
                                "note": _cell(_t(
                                    "不新增套保，按现货基准展示" if info["facts"].is_baseline else
                                    "期货开仓价锁定，上下沿重合" if info["facts"].is_futures_only else
                                    "采购腿执行价边界加单位净权利金" if input_cost else
                                    "销售腿执行价边界减单位净权利金"))}),
        Row(row_id="R6", cells={"kpi": _cell(_t("覆盖比例")),
                                "value": _cell(_mr("hedge_ratio")),
                                "note": _cell(_t("已覆盖数量占全部期间敞口的比例"))}),
    ]
    return _table(block_id, "S01", "lite_tab_s01_kpi", owner, "关键指标汇总",
                  [Column(key="kpi", label="指标", width="1.45fr"),
                   Column(key="value", label="数值", align="right", width="1.5fr"),
                   Column(key="note", label="说明", width="2.5fr")],
                  rows)


def _risk_table(view, block_id, owner, info) -> Block:
    multi = info["multi"]
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    rows: list[Row] = []
    if multi:
        rows = [
            Row(row_id="R1", cells={
                "factor": _cell(_t("近端销售价格")),
                "side": _cell(_t("价格下跌不利")),
                "quant": _cell(_t("净敏感量 "), _mr("near_exposure")),
                "chain": _cell(_t("售价随行就市，下跌压低回款")),
            }),
            Row(row_id="R2", cells={
                "factor": _cell(_t("远端采购价格")),
                "side": _cell(_t("价格上涨不利")),
                "quant": _cell(_t("净敏感量 "), _mr("far_exposure"), _t("，存量保护 "), _mr("existing_protection")),
                "chain": _cell(_t("采购按浮动价结算，上涨抬高支出")),
            }),
            Row(row_id="R3", cells={
                "factor": _cell(_t("波动与基差")),
                "side": _cell(_t("双向")),
                "quant": _cell(_t("历史区间 "), _mr("price_low"), _t(" 至 "), _mr("price_high"),
                               _t("，振幅 "), _mr("price_amplitude"), _t("，隐含波动率 "), _mr("implied_volatility")),
                "chain": _cell(_t("基差变动放大套保有效成本偏差")),
            }),
            Row(row_id="R4", cells={
                "factor": _cell(_t("预算与资金约束")),
                "side": _cell(_t("权利金与资金上限")),
                "quant": _cell(_t("权利金上限 "), _mr("premium_budget"), _t("，资金上限 "), _mr("liquidity_budget")),
                "chain": _cell(_t("超限触发规格复核与结构调整")),
            }),
        ]
    else:
        rows = [
            Row(row_id="R1", cells={
                "factor": _cell(_t("原料价格上涨" if input_cost else "产品价格下跌")),
                "side": _cell(_t("采购成本上行" if input_cost else "销售回款下行")),
                "quant": _cell(_t("现货 "), _mr("spot_price"), _t("，期货 "), _mr("futures_price"),
                               _t("，基差 "), _mr("basis")),
                "chain": _cell(_t("采购按浮动价结算，上涨直接抬高支出" if input_cost else "售价随行就市，下跌直接压低收入")),
            }),
            Row(row_id="R2", cells={
                "factor": _cell(_t("历史波动区间")),
                "side": _cell(_t("双向")),
                "quant": _cell(_t("区间低点 "), _mr("price_low"), _t(" 至高点 "), _mr("price_high"),
                               _t("，振幅 "), _mr("price_amplitude"),
                               *([_t("，隐含波动率 "), _mr("implied_volatility")]
                                 if _has(info["lift"], "implied_volatility") else [])),
                "chain": _cell(_t("极端行情放大成本波动与预算缺口")),
            }),
            Row(row_id="R3", cells={
                "factor": _cell(_t("资金与权利金")),
                "side": _cell(_t("预算约束")),
                "quant": _cell(_t("净权利金 "), _mr("net_premium"), _t("，月度管理成本 "), _mr("monthly_management_cost")),
                "chain": _cell(_t("占用授信并需要交易对手确认成交")),
            }),
        ]
    return _table(block_id, "S02", "lite_tab_s02_risk", owner, "风险画像与量化表现",
                  [Column(key="factor", label="风险因子", width="1.3fr"),
                   Column(key="side", label="敞口方向", width="1.15fr"),
                   Column(key="quant", label="量化表现", width="2.6fr"),
                   Column(key="chain", label="传导链条", width="1.9fr")],
                  rows)


def _tools_table(view, block_id, owner, info) -> Block:
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    rows = [
        Row(row_id="R1", cells={
            "tool": _cell(_t("期货")),
            "spec": _cell(_t("线性盯市、无权利金、缴纳保证金")),
            "meaning": _cell(_t("锁定价格并放弃有利波动；期货价 "), _mr("futures_price")),
            "source": _cell(_t("估值日快照与交易所规则")),
        }),
        Row(row_id="R2", cells={
            "tool": _cell(_t("香草期权")),
            "spec": _cell(_t("支付权利金，按执行价行权")),
            "meaning": _cell(_t("保留有利波动；单位净权利金 "), _mr("unit_net_cost")),
            "source": _cell(_t("上游合约条款与仿真报价")),
        }),
        Row(row_id="R3", cells={
            "tool": _cell(_t("场外领口")),
            "spec": _cell(_t("买入看涨与卖出看跌组合，净权利金较低")),
            "meaning": _cell(_t("有效成本带 "), *_band("effective_cost_lower", "effective_cost_upper")),
            "source": _cell(_t("上游合约条款与仿真报价")),
        }),
        Row(row_id="R4", cells={
            "tool": _cell(_t("障碍与亚式期权")),
            "spec": _cell(_t("按路径或均价条件结算，权利金较低")),
            "meaning": _cell(_t("降低权利金，存在触发条件或均价偏差")),
            "source": _cell(_t("上游合约条款（如有）")),
        }),
    ]
    return _table(block_id, "S03", "lite_tab_s03_tools", owner, "工具对照与关键规格",
                  [Column(key="tool", label="工具", width="1.2fr"),
                   Column(key="spec", label="关键规格", width="2.2fr"),
                   Column(key="meaning", label="对本场景的含义", width="2.4fr"),
                   Column(key="source", label="来源与时点", width="1.6fr")],
                  rows)


def _modes_table(view, block_id, owner, info) -> Block:
    multi = info["multi"]
    run_id = view.pricing_result.run_id
    nf = info["nf"]
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    rows: list[Row] = []
    if multi:
        base_pre = info["base"]["prefix"]
        fut = info["futures"]
        fut_pre = fut.get("prefix") or ""
        alt_pre = info["alt"].get("prefix") or ""
        rows.append(Row(row_id="R1", cells={
            "mode": _cell(_t("不新增套保（基准）")),
            "cost": _cell(_t("无权利金、无保证金")),
            "pro": _cell(_t("保留全部有利波动，操作最简")),
            "con": _cell(_t("不设成本上限；最差经营贡献 "), mr_ref(f"{run_id}.{base_pre}worst")),
        }))
        if fut_pre:
            rows.append(Row(row_id="R2", cells={
                "mode": _cell(_t(f"期货（{fut.get('label','期货')}）")),
                "cost": _cell(_t("权利金 "), mr_ref(f"{run_id}.{fut_pre}premium"),
                              _t("，资金峰值 "), mr_ref(f"{run_id}.{fut_pre}peak")),
                "pro": _cell(_t("线性锁价、条款简单、流动性较好")),
                "con": _cell(_t("放弃有利波动；最差经营贡献 "), mr_ref(f"{run_id}.{fut_pre}worst")),
            }))
        if alt_pre:
            ac = info.get("alt_compare") or {}
            compare_role = "对照方案" if info.get("selection_kind") in ("manual", "model_alternative") or info.get("alt_source") == "模型首选" else "备选方案"
            alt_cov = ac.get("alt_period_text") or "部分期间"
            pro_alt = f"覆盖{alt_cov}"
            if ac.get("worst") == "alt":
                pro_alt += "；最差经营贡献较优"
            con_alt = f"最差经营贡献 " if not ac or ac.get("worst") != "alt" else "最差经营贡献 "
            rows.append(Row(row_id="R3", cells={
                "mode": _cell(_t(f"{compare_role}（{info['alt_label']}）")),
                "cost": _cell(_t("权利金 "), mr_ref(f"{run_id}.{alt_pre}premium"),
                              _t("，资金峰值 "), mr_ref(f"{run_id}.{alt_pre}peak")),
                "pro": _cell(_t(pro_alt)),
                "con": _cell(_t(con_alt), mr_ref(f"{run_id}.{alt_pre}worst")),
            }))
        facts = info["facts"]
        if not facts.is_baseline:
            if facts.is_futures_only:
                pro, con = "线性锁定价格、条款简单", "放弃有利波动；需应对追加保证金"
            elif facts.has_collar:
                pro, con = "上下边界可控、保留部分有利波动", "让渡部分有利波动；须以现货背景承接卖出义务"
            elif facts.has_sell_leg:
                pro, con = "卖出权利金可抵扣部分买入支出", "卖出腿义务真实存在"
            elif input_cost and not facts.has_buy_call and facts.has_buy_put:
                pro, con = "销售回款下行保护、仅承担买入权利金", "不提供采购成本上限；支付权利金换取保护"
            elif (not input_cost) and not facts.has_buy_put and facts.has_buy_call:
                pro, con = "采购成本上行保护、仅承担买入权利金", "不提供销售回款下限；支付权利金换取保护"
            else:
                pro, con = "边界清晰、仅承担买入权利金", "支付权利金换取保护，无卖出收入抵扣"
            rows.append(Row(row_id="R4", cells={
                "mode": _cell(_t(f"{info['subject']}（{info['structure']}）")),
                "cost": _cell(_t("净权利金 "), _mr("net_premium"), _t("，资金峰值 "), _mr("liquidity_peak")),
                "pro": _cell(_t(pro)),
                "con": _cell(_t(con)),
            }))
        elif not fut_pre and not alt_pre:
            rows.append(Row(row_id="R2", cells={
                "mode": _cell(_t("其他模式")),
                "cost": _cell(_t("—")),
                "pro": _cell(_t("—")),
                "con": _cell(_t("本轮预算与覆盖约束下无其他可行方案")),
            }))
    else:
        rows = [
            Row(row_id="R1", cells={
                "mode": _cell(_t("不新增套保（基准）")),
                "cost": _cell(_t("无权利金、无保证金")),
                "pro": _cell(_t("保留全部有利波动，操作最简")),
                "con": _cell(_t("不设成本上限；极端价格下单位成本可达 "), _mr("price_high")),
            }),
            Row(row_id="R2", cells={
                "mode": _cell(_t("期货模式")),
                "cost": _cell(_t("无权利金，缴纳保证金；期货价 "), _mr("futures_price")),
                "pro": _cell(_t("线性锁价、条款简单")),
                "con": _cell(_t("放弃有利波动并需应对追加保证金")),
            }),
            Row(row_id="R3", cells={
                "mode": _cell(_t(f"{info['subject']}（{info['structure']}）")),
                "cost": _cell(_t("净权利金 "), _mr("net_premium"), _t("，月度管理成本 "), _mr("monthly_management_cost")),
                "pro": _cell(_t("有效成本带 "), *_band("effective_cost_lower", "effective_cost_upper")),
                "con": _cell(_t("支付权利金或让渡部分有利波动；供方案比较")),
            }),
        ]
    return _table(block_id, "S04", "lite_tab_s04_modes", owner,
                  "采购/对冲模式横向比较（金额单位万元）",
                  [Column(key="mode", label="模式", width="2.1fr"),
                   Column(key="cost", label="成本结构", width="2.2fr"),
                   Column(key="pro", label="优势", width="1.9fr"),
                   Column(key="con", label="局限与判断", width="2.4fr")],
                  rows)


def _structure_cost_table(view, block_id, owner, info) -> Block:
    multi = info["multi"]
    facts = info["facts"]
    rows: list[Row] = []
    if multi:
        option_plan = facts.has_option_legs
        rows.append(Row(row_id="R1", cells={
            "struct": _cell(_t(f"{info['subject']}（{info['structure']}）")),
            "call": _cell(_mr("buy_premium_total") if option_plan else _t("—")),
            "income": _cell(_mr("sell_premium_total") if facts.has_sell_leg else _t("—")),
            "net": _cell(_mr("net_premium")),
            "month": _cell(_mr("monthly_management_cost")),
            "band": _cell(*_band("effective_cost_lower", "effective_cost_upper")),
        }))
        if facts.has_collar:
            rows.append(Row(row_id="R2", cells={
                "struct": _cell(_t("领口组合（"), _mr("collar_quantity"), _t("）")),
                "call": _cell(_mr("collar_call_cost")),
                "income": _cell(_mr("collar_put_income")),
                "net": _cell(_mr("collar_net_premium")),
                "month": _cell(_mr("collar_management_cost")),
                "band": _cell(*_band("effective_cost_lower", "effective_cost_upper")),
            }))
    else:
        rows = [
            Row(row_id="R1", cells={
                "struct": _cell(_t(f"{info['subject']}（{info['structure']}）")),
                "call": _cell(_mr("buy_premium_total") if facts.has_option_legs else _t("—")),
                "income": _cell(_mr("sell_premium_total") if facts.has_sell_leg else _t("—")),
                "net": _cell(_mr("net_premium")),
                "month": _cell(_mr("monthly_management_cost")),
                "band": _cell(*_band("effective_cost_lower", "effective_cost_upper")),
            }),
            Row(row_id="R2", cells={
                "struct": _cell(_t("期货锁定（对照）")),
                "call": _cell(_t("—")),
                "income": _cell(_t("—")),
                "net": _cell(_mr("futures_net_premium")),
                "month": _cell(_mr("futures_management_cost")),
                "band": _cell(*_band("futures_band_lower", "futures_band_upper")),
            }),
        ]
    return _table(block_id, "S05", "lite_tab_s05_cost", owner,
                  "结构成本对比（金额单位万元）",
                  [Column(key="struct", label="结构", width="2.2fr"),
                   Column(key="call", label="买入期权支出", align="right", width="1.2fr"),
                   Column(key="income", label="卖出期权收入", align="right", width="1.2fr"),
                   Column(key="net", label="净权利金", align="right", width="1.1fr"),
                   Column(key="month", label="月度管理成本", align="right", width="1.2fr"),
                   Column(key="band", label="有效成本带", align="right", width="2.0fr")],
                  rows)


def _savings_table(view, block_id, owner, info) -> Block | None:
    multi = info["multi"]
    fields = info["lift"]
    rows: list[Row] = []
    if multi:
        for idx, (label, key) in enumerate((
            ("相对不新增套保（最差经营贡献改善）", "baseline"),
            ("相对期货模式（最差经营贡献改善）", "futures"),
            ("相对最接近备选（最差经营贡献改善）", "alternative"),
        ), start=1):
            if not _has(fields, f"worst_saving_vs_{key}"):
                continue
            rows.append(Row(row_id=f"R{idx}", cells={
                "base": _cell(_t(label)),
                "saving": _cell(_mr(f"worst_saving_vs_{key}")),
                "monthly": _cell(_mr(f"worst_saving_vs_{key}_monthly")),
            }))
    else:
        idx = 0
        for i, sc in enumerate(view.scenarios[:3], start=1):
            if not _has(fields, f"scenario_saving_{i}"):
                continue
            idx += 1
            name = _SCENARIO_ZH.get(sc.scenario_type or "", f"情景{_CN_NUM[i-1] if i <= 5 else i}")
            rows.append(Row(row_id=f"R{idx}", cells={
                "base": _cell(_t(f"相对不新增套保（{name}）")),
                "saving": _cell(_mr(f"scenario_saving_{i}")),
                "monthly": _cell(_mr(f"scenario_saving_{i}_monthly")),
            }))
    if not rows:
        rows = [Row(row_id="R1", cells={
            "base": _cell(_t("本轮仅基准可行，无其他可行对照方案")),
            "saving": _cell(_t("—")),
            "monthly": _cell(_t("—")),
        })]
    return _table(block_id, "S05", "lite_tab_s05_saving", owner,
                  "节省额与月均折算（金额单位万元）",
                  [Column(key="base", label="对比基准", width="2.8fr"),
                   Column(key="saving", label="节省额", align="right", width="1.3fr"),
                   Column(key="monthly", label="折算月成本", align="right", width="1.3fr")],
                  rows)


def _quote_table(view, block_id, owner, info) -> Block:
    facts = info["facts"]
    side_zh = {"BUY": "买入", "SELL": "卖出"}
    opt_zh = {"CALL": "看涨", "PUT": "看跌"}
    rows: list[Row] = []
    if facts.is_baseline or not facts.legs:
        rows.append(Row(row_id="R1", cells={
            "leg": _cell(_t("无新增合约" if facts.is_baseline else "期货（买入套保）")),
            "strike": _cell(_t("—") if facts.is_baseline else (
                _mr("leg_1_strike") if _has(info["lift"], "leg_1_strike") else _mr("futures_price"))),
            "premium": _cell(_t("—")),
            "qty": _cell(_t("—") if facts.is_baseline else _mr("covered_quantity")),
            "settle": _cell(_t("不适用" if facts.is_baseline else "逐日盯市结算")),
        }))
    else:
        for i, leg in enumerate(facts.legs[:3], start=1):
            if leg.is_option:
                label = f"{leg.period_label}{side_zh.get(leg.side, '买入')}{opt_zh.get(leg.option_type, '看涨')}"
                strike = _cell(_mr(f"leg_{i}_strike") if _has(info["lift"], f"leg_{i}_strike") else _t("—"))
                premium = _cell(_mr(f"leg_{i}_premium") if _has(info["lift"], f"leg_{i}_premium") else _t("—"))
                settle = _cell(_t(
                    "按观察条件与到期条款现金结算" if leg.barrier else "按到期条款现金结算"
                ))
            else:
                label = f"{leg.period_label}期货"
                strike = _cell(_mr(f"leg_{i}_strike") if _has(info["lift"], f"leg_{i}_strike") else _t("—"))
                premium = _cell(_t("—"))
                settle = _cell(_t("逐日盯市结算"))
            rows.append(Row(row_id=f"R{i}", cells={
                "leg": _cell(_t(label)),
                "strike": strike,
                "premium": premium,
                "qty": _cell(_mr(f"leg_{i}_qty") if _has(info["lift"], f"leg_{i}_qty") else _t("—")),
                "settle": settle,
            }))
    if not rows:
        rows.append(Row(row_id="R1", cells={
            "leg": _cell(_t("无新增合约")), "strike": _cell(_t("—")), "premium": _cell(_t("—")),
            "qty": _cell(_t("—")), "settle": _cell(_t("不适用")),
        }))
    return _table(block_id, "S06", "lite_tab_s06_quote", owner,
                  "逐腿报价明细（权利金付为正、收为负）",
                  [Column(key="leg", label="合约腿", width="1.8fr"),
                   Column(key="strike", label="执行价", align="right", width="1.5fr"),
                   Column(key="premium", label="单位权利金", align="right", width="1.5fr"),
                   Column(key="qty", label="数量", align="right", width="0.9fr"),
                   Column(key="settle", label="结算方式", width="2.2fr")],
                  rows)


def _role_table(view, block_id, owner, info) -> Block:
    facts = info["facts"]
    rows: list[Row] = []
    role_names = {
        "BUY_CALL": "采购成本上行保护",
        "BUY_PUT": "销售回款下行保护",
        "SELL_CALL": "价格上涨端卖出义务",
        "SELL_PUT": "价格下跌端卖出义务",
        "FUTURE": "线性价格锁定",
    }
    if facts.is_baseline or not facts.legs:
        rows = [Row(row_id="R1", cells={
            "role": _cell(_t("不新增套保")),
            "tool": _cell(_t("无新增合约腿")),
            "trigger": _cell(_t("不产生权利金与买卖义务，价格风险按实际合同承担")),
        })]
    else:
        for i, leg in enumerate(facts.legs, start=1):
            if leg.is_option:
                tool = f"{leg.period_label}·{leg.product}（{'买入' if leg.side == 'BUY' else '卖出'}{'看涨' if leg.option_type == 'CALL' else '看跌'}）"
                if leg.barrier:
                    trigger = "按障碍条款与观察条件判断是否触发，触发后按到期条款结算"
                elif "亚式" in (leg.product + leg.name):
                    trigger = "按观察期均价与到期条款结算"
                elif leg.role_key == "BUY_CALL":
                    trigger = "到期价高于执行价时按差额补偿采购成本"
                elif leg.role_key == "BUY_PUT":
                    trigger = "到期价低于执行价时按差额补偿销售回款"
                elif leg.role_key == "SELL_PUT":
                    trigger = "到期价低于执行价时按差额承担采购义务"
                else:
                    trigger = "到期价高于执行价时按差额承担销售义务"
                if "美式" in (leg.product + leg.name):
                    trigger += "，含美式行权条款"
            else:
                tool = f"{leg.period_label}·期货"
                trigger = "按期货开仓价逐日盯市，不支付期权权利金"
            rows.append(Row(row_id=f"R{i}", cells={
                "role": _cell(_t(f"{role_names.get(leg.role_key, '合约腿')}（{leg.period_label}）")),
                "tool": _cell(_t(tool)),
                "trigger": _cell(_t(trigger)),
            }))
    return _table(block_id, "S06", "lite_tab_s06_role", owner, "风险角色与条款对应",
                  [Column(key="role", label="风险角色", width="1.8fr"),
                   Column(key="tool", label="对应期权或工具", width="2.2fr"),
                   Column(key="trigger", label="触发条件", width="3.0fr")],
                  rows)


def _scenario_table(view, block_id, owner, info) -> Block:
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    cols = [Column(key="struct", label="结构", width="1.5fr")]
    for i in range(1, GRID_SIZE + 1):
        cols.append(Column(key=f"p{i}", label=("低位", "中低位", "中枢", "中高位", "高位")[i - 1],
                           align="right", width="1fr"))
    rows = [
        Row(row_id="R1", cells={"struct": _cell(_t("无对冲")),
                                **{f"p{i}": _cell(_mr(f"unit_cost_unhedged_{i}")) for i in range(1, GRID_SIZE + 1)}}),
        Row(row_id="R2", cells={"struct": _cell(_t("主推方案")),
                                **{f"p{i}": _cell(_mr(f"unit_cost_plan_{i}")) for i in range(1, GRID_SIZE + 1)}}),
        Row(row_id="R3", cells={"struct": _cell(_t("期货锁定（对照）")),
                                **{f"p{i}": _cell(_mr(f"unit_cost_futures_{i}")) for i in range(1, GRID_SIZE + 1)}}),
    ]
    caption = "单位有效采购成本情景对比（元/吨）" if input_cost else "单位有效销售回款情景对比（元/吨）"
    return _table(block_id, "S07", "lite_tab_s07_scenario", owner, caption, cols, rows)


def _alt_table(view, block_id, owner, info) -> Block:
    multi = info["multi"]
    run_id = view.pricing_result.run_id
    nf = info["nf"]
    rows: list[Row] = []
    if multi:
        alt_pre = info["alt"].get("prefix") or ""
        compare_role = "对照方案" if info.get("selection_kind") in ("manual", "model_alternative") or info.get("alt_source") == "模型首选" else "备选方案"
        if not alt_pre:
            limits = []
            if _has(info["lift"], "premium_budget"):
                limits.append("权利金上限")
            if _has(info["lift"], "liquidity_budget"):
                limits.append("资金上限")
            if _has(info["lift"], "max_coverage"):
                limits.append("覆盖比例上限")
            limit_text = "、".join(limits) if limits else "预算与覆盖约束"
            rows = [
                Row(row_id="R1", cells={
                    "dim": _cell(_t("备选方案")),
                    "main": _cell(_t("本轮仅不新增套保（基准）可行")),
                    "alt": _cell(_t("无其他可行备选")),
                    "winner": _cell(_t("—")),
                }),
                Row(row_id="R2", cells={
                    "dim": _cell(_t("限制原因")),
                    "main": _cell(_t(limit_text)),
                    "alt": _cell(_t("其他模式未通过约束筛选")),
                    "winner": _cell(_t("待人工评估")),
                }),
                Row(row_id="R3", cells={
                    "dim": _cell(_t("结论留白")),
                    "main": _cell(_t("是否维持基准由企业决策")),
                    "alt": _cell(_t("约束放宽后需重新测算")),
                    "winner": _cell(_t("待人工评估")),
                }),
            ]
        else:
            ac = info.get("alt_compare") or {}
            winner_map = {
                "focus": info["subject"],
                "alt": compare_role,
                "tie": "持平",
                "different": "覆盖窗口不同",
            }

            def _winner(key: str) -> str:
                return winner_map.get(ac.get(key, "tie"), "持平")

            rows = [
                Row(row_id="R1", cells={
                    "dim": _cell(_t("最差经营贡献")),
                    "main": _cell(_mr("worst_contribution")),
                    "alt": _cell(mr_ref(f"{run_id}.{alt_pre}worst")),
                    "winner": _cell(_t(_winner("worst"))),
                }),
                Row(row_id="R2", cells={
                    "dim": _cell(_t("权利金占用")),
                    "main": _cell(_mr("net_premium")),
                    "alt": _cell(mr_ref(f"{run_id}.{alt_pre}premium")),
                    "winner": _cell(_t(_winner("premium"))),
                }),
                Row(row_id="R3", cells={
                    "dim": _cell(_t("资金峰值")),
                    "main": _cell(_mr("liquidity_peak")),
                    "alt": _cell(mr_ref(f"{run_id}.{alt_pre}peak")),
                    "winner": _cell(_t(_winner("peak"))),
                }),
                Row(row_id="R4", cells={
                    "dim": _cell(_t("期间覆盖")),
                    "main": _cell(_t(ac.get("focus_period_text") or "、".join(f"{p.period_label}{p.name}" for p in info["facts"].parts) or "不新增合约")),
                    "alt": _cell(_t(ac.get("alt_period_text") or "—")),
                    "winner": _cell(_t(_winner("coverage"))),
                }),
                Row(row_id="R5", cells={
                    "dim": _cell(_t("结构复杂度")),
                    "main": _cell(_t(f"{info['subject']}为{info['facts'].structure}，共{len(info['facts'].legs)}条合约腿")),
                    "alt": _cell(_t(f"{compare_role}为{info['alt_label']}")),
                    "winner": _cell(_t("待人工评估")),
                }),
                Row(row_id="R6", cells={
                    "dim": _cell(_t("结论留白")),
                    "main": _cell(_t("是否实施、规模与时点由企业决策")),
                    "alt": _cell(_t(f"对照对象来源：{info.get('alt_source') or '按最差经营贡献选取'}")),
                    "winner": _cell(_t("待人工评估")),
                }),
            ]
    else:
        fields = info["lift"]
        hs = fields.get("pessimistic_hedged")
        us = fields.get("pessimistic_unhedged")
        if hs is not None and us is not None:
            # 情景现金流为成本口径：数值越低越优
            winner_cash = "主推方案" if hs.value <= us.value else "备选方案"
        else:
            winner_cash = "待人工评估"
        rows = [
            Row(row_id="R1", cells={
                "dim": _cell(_t("悲观情景现金流")),
                "main": _cell(_mr("pessimistic_hedged") if hs is not None else _t("—")),
                "alt": _cell(_mr("pessimistic_unhedged") if us is not None else _t("—")),
                "winner": _cell(_t(winner_cash)),
            }),
            Row(row_id="R2", cells={
                "dim": _cell(_t("权利金占用")),
                "main": _cell(_t("无（期货不支付权利金）") if info["facts"].is_futures_only else _mr("net_premium")),
                "alt": _cell(_t("无（不新增套保）")),
                "winner": _cell(_t("待人工评估") if info["facts"].is_futures_only else _t("备选方案")),
            }),
            Row(row_id="R3", cells={
                "dim": _cell(_t("成本边界")),
                "main": _cell(*_band("effective_cost_lower", "effective_cost_upper")),
                "alt": _cell(_t("随行就市，不设边界")),
                "winner": _cell(_t("主推方案")),
            }),
            Row(row_id="R4", cells={
                "dim": _cell(_t("操作复杂度")),
                "main": _cell(_t("需缴纳保证金并逐日盯市") if info["facts"].is_futures_only else _t("需开立期权或授信并持续监控")),
                "alt": _cell(_t("无额外操作与保证金安排")),
                "winner": _cell(_t("备选方案")),
            }),
            Row(row_id="R5", cells={
                "dim": _cell(_t("结论留白")),
                "main": _cell(_t("是否实施由企业结合预算自行决策")),
                "alt": _cell(_t("上游未提供其他备选量化结果")),
                "winner": _cell(_t("待人工评估")),
            }),
        ]
    alt_col = "备选方案"
    if multi:
        alt_col = "对照方案" if info.get("selection_kind") in ("manual", "model_alternative") or info.get("alt_source") == "模型首选" else "备选方案"
    return _table(block_id, "S08", "lite_tab_s08_alt", owner, "方案利弊对比",
                  [Column(key="dim", label="对比维度", width="1.4fr"),
                   Column(key="main", label=info["subject"], width="2.5fr"),
                   Column(key="alt", label=alt_col, width="2.5fr"),
                   Column(key="winner", label="占优方", width="1.1fr")],
                  rows)


# ---------------------------------------------------------------------------
# 三幅图（CHART-04 / CHART-01 / CHART-03）
# ---------------------------------------------------------------------------


_INK = "#16324F"
_PRIMARY = "#1B5E9E"
_PRIMARY_DEEP = "#123A63"
_PRIMARY_MID = "#3E86C9"
_MUTED = "#6B7C8F"
_BODYINK = "#243A52"
_CORAL = "#C25A52"
_TEAL = "#2C8C76"


def _clean_axes(ax, grid_axis: str = "y") -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#CFDCE8")
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=_MUTED, labelsize=8.5, length=3, width=0.7)
    ax.grid(axis=grid_axis, color="#E6EEF6", linewidth=0.8, linestyle="-", alpha=0.9)
    ax.set_axisbelow(True)


def lite_price_history(view: LogicalView) -> str:
    """CHART-04：历史价格走势（标注区间高低点与当前现货/期货锚点）。"""
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    pts = view.market_snapshot.price_series
    if not pts:
        return ""
    dates = [p.as_of for p in pts]
    closes = [float(p.value) for p in pts]
    x = list(range(len(closes)))
    fig, ax = plt.subplots(figsize=(8.6, 3.25))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ax.fill_between(x, min(closes) * 0.985, closes, color=_PRIMARY_MID, alpha=0.08, linewidth=0)
    ax.plot(x, closes, color=_PRIMARY, linewidth=2.0, zorder=3, label="历史收盘价")

    imax, imin = closes.index(max(closes)), closes.index(min(closes))
    hi, lo = closes[imax], closes[imin]
    ax.scatter([imax], [hi], s=26, color=_CORAL, zorder=5, edgecolor="white", linewidth=1.2)
    ax.scatter([imin], [lo], s=26, color=_TEAL, zorder=5, edgecolor="white", linewidth=1.2)
    ax.annotate(f"区间高点 {hi:,.2f}", xy=(imax, hi), xytext=(0, 24), textcoords="offset points",
                ha="center", fontsize=8.3, color=_CORAL, weight="bold",
                bbox=dict(boxstyle="round,pad=0.32", fc="white", ec="#F0D6D3", lw=0.7),
                arrowprops=dict(arrowstyle="-", color=_CORAL, lw=0.8, alpha=0.75))
    ax.annotate(f"区间低点 {lo:,.2f}", xy=(imin, lo), xytext=(0, -30), textcoords="offset points",
                ha="center", fontsize=8.3, color=_TEAL, weight="bold",
                bbox=dict(boxstyle="round,pad=0.32", fc="white", ec="#CFE5DE", lw=0.7),
                arrowprops=dict(arrowstyle="-", color=_TEAL, lw=0.8, alpha=0.75))

    snap = view.market_snapshot
    if snap.spot_price is not None:
        ax.axhline(float(snap.spot_price.value), color=_PRIMARY_MID, linestyle="--", linewidth=1.05,
                   alpha=0.9, label=f"现货价 {float(snap.spot_price.value):,.0f}")
    if snap.futures_price is not None:
        ax.axhline(float(snap.futures_price.value), color="#8FA3B8", linestyle=":", linewidth=1.1,
                   alpha=1, label=f"期货价 {float(snap.futures_price.value):,.0f}")

    ax.set_xlabel("日期", fontsize=8.8, color=_MUTED, labelpad=6)
    ax.set_ylabel("价格（元/吨）", fontsize=8.8, color=_MUTED, labelpad=6)
    ax.margins(y=0.2)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    step = max(1, len(x) // 7)
    ax.set_xticks(x[::step])
    labels = [dates[i] for i in x[::step]]
    if isinstance(labels[0], str) and len(labels[0]) >= 10:
        labels = [s[5:10] for s in labels]  # MM-DD，保持横轴轻盈
    ax.set_xticklabels(labels)
    _clean_axes(ax, "y")
    ax.legend(fontsize=8.2, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.17),
              ncol=3, handlelength=2.2, columnspacing=1.8)
    fig.tight_layout()
    return _to_data_uri(fig)


def lite_payoff(view: LogicalView) -> str:
    """CHART-01：结构损益图（有效成本带上下沿、无对冲对照）。"""
    from decimal import Decimal

    from matplotlib.ticker import FuncFormatter, MaxNLocator

    fields = build_lite_numeric(view)
    if not fields:
        return ""
    info = _info(view)
    direction = info["direction"]
    input_cost = direction == DirectionCode.INPUT_COST
    legs = _procurement_legs(view)
    unit_net = fields["unit_net_cost"].value if "unit_net_cost" in fields else 0
    low = float(fields["price_level_1"].value)
    high = float(fields[f"price_level_{GRID_SIZE}"].value)
    if high <= low:
        return ""
    pad = (high - low) * 0.15
    xs = np.linspace(low - pad, high + pad, 180)
    unhedged = xs.copy()
    net_dec = Decimal(str(unit_net))
    if legs:
        plan = np.array([float(_structure_unit_cost(legs, Decimal(str(v)), net_dec, direction)) for v in xs])
    else:
        fixed = float(fields["futures_price"].value) if "futures_price" in fields else None
        plan = np.full_like(xs, fixed) if fixed is not None else xs.copy()

    lo = float(fields["effective_cost_lower"].value)
    hi = float(fields["effective_cost_upper"].value)

    fig, ax = plt.subplots(figsize=(8.6, 3.35))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.fill_between(xs, min(lo, hi), max(lo, hi), color=_PRIMARY_MID, alpha=0.09, linewidth=0,
                    label="有效成本带")
    ax.plot(xs, unhedged, color="#98A8B8", linestyle=(0, (5, 3)), linewidth=1.5, label="无对冲")
    ax.plot(xs, plan, color=_PRIMARY, linewidth=2.5, label=f"{info['subject']}（{info['structure']}）", zorder=4)
    ax.axhline(hi, color=_CORAL, linestyle=(0, (4, 3)), linewidth=1.05, label=f"上沿 {hi:,.2f}")
    ax.axhline(lo, color=_TEAL, linestyle=(0, (4, 3)), linewidth=1.05, label=f"下沿 {lo:,.2f}")

    ax.annotate(f"上沿 {hi:,.2f}", xy=(xs[-1], hi), xytext=(-6, 6), textcoords="offset points",
                ha="right", va="bottom", fontsize=8.1, color=_CORAL, weight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#F0D6D3", lw=0.6, alpha=0.95))
    ax.annotate(f"下沿 {lo:,.2f}", xy=(xs[-1], lo), xytext=(-6, -7), textcoords="offset points",
                ha="right", va="top", fontsize=8.1, color=_TEAL, weight="bold",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#CFE5DE", lw=0.6, alpha=0.95))

    ax.set_xlabel("标的价格（元/吨）", fontsize=8.8, color=_MUTED, labelpad=6)
    ax.set_ylabel("单位有效销售回款（元/吨）" if not input_cost else "单位有效采购成本（元/吨）",
                  fontsize=8.8, color=_MUTED, labelpad=6)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    _clean_axes(ax, "both")
    ax.grid(axis="both", color="#EBF1F7", linewidth=0.7)
    ax.legend(fontsize=7.9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.19),
              ncol=3, handlelength=2.1, columnspacing=1.5)
    fig.tight_layout()
    return _to_data_uri(fig)


def lite_heatmap(view: LogicalView) -> str:
    """CHART-03：情景热力图（价格档位 × 结构）。"""
    from matplotlib.colors import LinearSegmentedColormap

    fields = build_lite_numeric(view)
    if not fields:
        return ""
    info = _info(view)
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    modes = ["无对冲", "期货锁定", "主推方案"]
    matrix = np.zeros((len(modes), GRID_SIZE))
    for i in range(1, GRID_SIZE + 1):
        matrix[0, i - 1] = float(fields[f"unit_cost_unhedged_{i}"].value)
        matrix[1, i - 1] = float(fields[f"unit_cost_futures_{i}"].value)
        matrix[2, i - 1] = float(fields[f"unit_cost_plan_{i}"].value)
    price_labels = [f"{float(fields[f'price_level_{i}'].value):,.0f}" for i in range(1, GRID_SIZE + 1)]

    cmap = LinearSegmentedColormap.from_list(
        "derivblue", ["#F1F7FD", "#D8E9F8", "#AACDEB", "#6FA6D9", "#3377B5", "#154B80"]
    )
    if not input_cost:
        cmap = cmap.reversed()

    fig, ax = plt.subplots(figsize=(8.6, 2.85))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    im = ax.imshow(matrix, aspect="auto", cmap=cmap)
    ax.set_xticks(range(GRID_SIZE))
    ax.set_xticklabels(price_labels, fontsize=9.4, color=_BODYINK)
    ax.set_yticks(range(len(modes)))
    ax.set_yticklabels(modes, fontsize=9.4, color=_BODYINK)
    for idx, lab in enumerate(ax.get_yticklabels()):
        if idx == 2:
            lab.set_color(_PRIMARY_DEEP)
            lab.set_weight("bold")
        elif idx == 1:
            lab.set_color(_MUTED)
    ax.set_xlabel("价格档位（元/吨）", fontsize=8.8, color=_MUTED, labelpad=6)

    vmin, vmax = float(matrix.min()), float(matrix.max())
    span = max(vmax - vmin, 1e-9)
    for r in range(matrix.shape[0]):
        for c in range(matrix.shape[1]):
            v = matrix[r, c]
            norm = (v - vmin) / span
            color = "white" if norm > 0.62 else _INK
            ax.text(c, r, f"{v:,.0f}", ha="center", va="center", fontsize=8.9,
                    color=color, weight="bold" if r == 2 else "normal", zorder=5)

    ax.set_xticks(np.arange(-0.5, GRID_SIZE, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(modes), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=2.2)
    ax.tick_params(which="both", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)

    cbar = fig.colorbar(im, ax=ax, fraction=0.032, pad=0.025)
    cbar.outline.set_visible(False)
    cbar.ax.tick_params(labelsize=7.8, colors=_MUTED, length=2)
    cbar.set_label("元/吨", fontsize=8, color=_MUTED, labelpad=8)
    fig.tight_layout()
    return _to_data_uri(fig)


#: 章节 → (图函数, chart_id, 文件名, 图注工厂)
LITE_FIGURES = {
    "S02": (lite_price_history, "chart04_history", "lite_chart04.svg", "历史价格走势与区间高低点"),
    "S05": (lite_payoff, "chart01_payoff", "lite_chart01.svg", "结构损益与有效成本带"),
    "S07": (lite_heatmap, "chart03_heatmap", "lite_chart03.svg", "价格 × 结构单位有效成本热力图"),
}


def write_lite_assets(view: LogicalView, assets_dir: Path) -> dict[str, str]:
    """生成精炼版三幅 SVG 到 assets 目录，返回 {chapter_id: 相对路径}。"""
    assets_dir = Path(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    for ch, (fn, _chart_id, filename, _caption) in LITE_FIGURES.items():
        uri = fn(view)
        if not uri:
            raise ValueError("精炼版图表生成失败 " + ch)
        svg = base64.b64decode(uri.split(",", 1)[1])
        (assets_dir / filename).write_bytes(svg)
        mapping[ch] = "assets/" + filename
    return mapping


# ---------------------------------------------------------------------------
# 文档装配
# ---------------------------------------------------------------------------


def build_doc_model(
    view: LogicalView,
    claims: list[dict],
    *,
    task_id: str,
    report_date: str,
    report_type: str = "HEDGE_STRATEGY_EVAL",
) -> DocModel:
    info = _info(view)
    fields = build_lite_numeric(view)
    info["lift"] = fields
    input_cost = info["direction"] == DirectionCode.INPUT_COST
    underlying = info["underlying"]
    company = view.company_profile.company_name
    multi = info["multi"]

    blocks: list[Block] = []
    seq = 0

    def next_id(prefix: str) -> str:
        nonlocal seq
        seq += 1
        return f"{prefix}{seq:04d}"

    grouped: dict[str, list[dict]] = {}
    for claim in claims:
        grouped.setdefault(claim.get("section_id", "S01"), []).append(claim)

    chapter_sections = {
        ch.chapter_id: [f"{ch.chapter_id}.{s.key.split('.')[-1]}" for s in ch.sections]
        for ch in LITE_SPEC
    }

    for chapter in LITE_SPEC:
        cid = chapter.chapter_id
        ch_claims = grouped.get(cid, [])
        blocks.append(Block(block_id=next_id("B"), type="chapter", chapter_id=cid,
                            segments=[_t(LITE_CHAPTER_TITLES[cid])]))
        section_ids = chapter_sections[cid]
        index_of = {sid: i for i, sid in enumerate(section_ids)}
        ordered: list[tuple[int, int, dict, str | None]] = []
        for pos, claim in enumerate(ch_claims):
            sid = claim.get("section")
            if sid not in index_of:
                sid = section_ids[0] if section_ids else None
            ordered.append((index_of.get(sid, 999), pos, claim, sid))
        ordered.sort(key=lambda item: (item[0], item[1]))
        for _order, _pos, claim, sid in ordered:
            segments = [Segment(**seg) for seg in parse_segments(claim.get("claim_text", ""))]
            is_disclaimer = claim.get("claim_type") == "DISCLAIMER"
            blocks.append(Block(
                block_id=next_id("B"),
                type="paragraph",
                chapter_id=cid,
                claim_id=claim.get("claim_id"),
                owner_claim_id=claim.get("claim_id"),
                role="lead" if claim.get("role") == "lead" else ("quote" if is_disclaimer else "body"),
                section_id=sid,
                segments=segments,
                origin="system" if claim.get("research_ai") else "ai",
            ))
        owner = next((c.get("claim_id") for c in ch_claims if c.get("claim_type") != "DISCLAIMER"),
                     ch_claims[0].get("claim_id") if ch_claims else None)
        if cid == "S01" and owner:
            blocks.append(_kpi_table(view, next_id("B"), owner, info))
        elif cid == "S02" and owner:
            blocks.append(_risk_table(view, next_id("B"), owner, info))
            if view.market_snapshot.price_series:
                blocks.append(_figure(next_id("B"), cid, "chart04_history",
                                      "assets/lite_chart04.svg", "历史价格走势与区间高低点"))
        elif cid == "S03" and owner:
            blocks.append(_tools_table(view, next_id("B"), owner, info))
        elif cid == "S04" and owner:
            blocks.append(_modes_table(view, next_id("B"), owner, info))
        elif cid == "S05" and owner:
            blocks.append(_structure_cost_table(view, next_id("B"), owner, info))
            saving = _savings_table(view, next_id("B"), owner, info)
            if saving is not None:
                blocks.append(saving)
            blocks.append(_figure(next_id("B"), cid, "chart01_payoff",
                                  "assets/lite_chart01.svg", "结构损益与有效成本带"))
        elif cid == "S06" and owner:
            blocks.append(_quote_table(view, next_id("B"), owner, info))
            blocks.append(_role_table(view, next_id("B"), owner, info))
        elif cid == "S07" and owner:
            blocks.append(_scenario_table(view, next_id("B"), owner, info))
            blocks.append(_figure(next_id("B"), cid, "chart03_heatmap",
                                  "assets/lite_chart03.svg",
                                  "价格 × 结构单位有效成本热力图" if input_cost else "价格 × 结构单位有效回款热力图"))
        elif cid == "S08" and owner:
            blocks.append(_alt_table(view, next_id("B"), owner, info))

    numbering = assign_numbers(blocks)

    # 封面方案要素卡
    cover_items = [
        CoverItem(label=info["subject"], segments=[_t(info["structure"])]),
        CoverItem(label="月采购敞口", segments=[_mr("monthly_exposure")]),
        CoverItem(label="标的与期初价", segments=[_t(underlying + "｜现货 "), _mr("spot_price"),
                                               _t("｜期货 "), _mr("futures_price")]),
        CoverItem(label="有效成本带" if input_cost else "有效回款带",
                  segments=[_mr("effective_cost_lower"), _t("～"), _mr("effective_cost_upper")]),
        CoverItem(label="方案日期", segments=[_t(report_date)]),
        CoverItem(label="出品方", segments=[_t("DerivReport · 风险管理报告模块")]),
        CoverItem(label="数据口径", segments=[_t("合成数据演练" if info["multi"] else "模型测算与情景推演")]),
    ]

    return DocModel(
        task_id=task_id,
        report_date=report_date,
        report_type=report_type,
        report_edition="lite",
        company=company,
        underlying=view.contract_terms.underlying or "LC",
        subtitle=f"{company_short(view) or company} · {underlying}价格风险管理方案（精炼版）",
        blocks=blocks,
        cover_items=cover_items,
        numbering=numbering.as_dict(),
        notes=numbering.notes,
    )
