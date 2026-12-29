# -*- coding: utf-8 -*-
"""框架 v2 C 维：套保治理披露组（C-G1~G4 + C-G5）。

C-G5 结果代理（本模块）：毛利波动率相对板块水平 → 0-1 得分。
规格见 00_项目文档/RiskCase_相似度框架v2_C维套保治理披露组设计_2026-12-26.md §3：
- 序列：最近 N 年年报毛利率（REAL 数据，N≥3）
- 年际变化绝对值的平均值（MAD 口径，单位百分点）
- 分段线性得分：vol ≤ q25 → 1.0；vol ≥ 8pp → 0.0；中间线性递减
- 8pp 复用效果验证模块登记阈值；q25 板块内生（有效企业 <4 家降级固定 2pp）
- 负毛利加罚（默认关闭，参数留位）

全部确定性计算，零 LLM；仿真序列（DEMO_ASSUMPTION）不参与基准与得分，
在结果中如实登记缺口。
"""
from __future__ import annotations

import json
from pathlib import Path

# ── 登记参数（设计文档 §8）──
CG5_BAD_LINE_PP = 8.0        # 坏线：复用效果验证 VOLATILE 阈值（8pp）
CG5_Q25_FALLBACK = 2.0       # 有效企业 <4 家时的固定 q25 占位
CG5_MIN_YEARS = 3            # 序列最少年数
CG5_NEGATIVE_PENALTY_CAP = 0.6  # 负毛利加罚上限（默认关闭：ENABLE=False）
CG5_NEGATIVE_PENALTY_ENABLE = False

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _series_from_financials(financials: list[dict]) -> dict[str, dict[int, float]]:
    """REAL 毛利率序列：{company_id: {year: gross_margin}}。"""
    out: dict[str, dict[int, float]] = {}
    for r in financials or []:
        if r.get("source_type") == "REAL" and r.get("gross_margin") is not None:
            out.setdefault(r["company_id"], {})[int(r["year"])] = float(r["gross_margin"])
    return out


def cg5_vol_mad(years: dict[int, float]) -> float | None:
    """单企业毛利波动率：年际变化绝对值的平均值（百分点）。

    序列 <3 年 → None（缺口，不硬算）。
    """
    ys = sorted(years)
    if len(ys) < CG5_MIN_YEARS:
        return None
    diffs = [abs(years[ys[i]] - years[ys[i - 1]]) * 100 for i in range(1, len(ys))]
    return sum(diffs) / len(diffs)


def _score_from_vol(vol_pp: float, q25_pp: float) -> float:
    """分段线性映射（设计文档 §3 步骤⑤）。"""
    if vol_pp <= q25_pp:
        return 1.0
    if vol_pp >= CG5_BAD_LINE_PP:
        return 0.0
    return 1.0 - (vol_pp - q25_pp) / (CG5_BAD_LINE_PP - q25_pp)


def compute_cg5_block(financials: list[dict]) -> dict[str, dict]:
    """全库 C-G5：{company_id: 结果 dict}。

    输出字段：available / vol_pp / score / q25_used / n_years / years /
    negative_years / note（缺口企业 available=False + 原因）。
    """
    series = _series_from_financials(financials)
    all_ids = {r.get("company_id") for r in (financials or []) if r.get("company_id")}

    raw: dict[str, dict] = {}
    vols: list[float] = []
    for cid in sorted(all_ids):
        years = series.get(cid, {})
        ys_sorted = sorted(years)
        vol = cg5_vol_mad(years) if years else None
        neg = sum(1 for g in years.values() if g < 0)
        if vol is None:
            raw[cid] = {
                "available": False, "vol_pp": None, "score": None,
                "n_years": len(ys_sorted), "years": ys_sorted,
                "negative_years": neg,
                "note": (f"真实毛利率序列不足 {CG5_MIN_YEARS} 年（现 {len(ys_sorted)} 年），"
                         "C-G5 不可算——如实缺口，不硬算"),
            }
        else:
            vols.append(vol)
            raw[cid] = {"available": True, "vol_pp": round(vol, 2), "score": None,
                        "n_years": len(ys_sorted), "years": ys_sorted,
                        "negative_years": neg, "note": ""}

    # 板块 q25：有效波动率 ≥4 家 → 线性插值 25 分位；否则固定占位
    if len(vols) >= 4:
        vs = sorted(vols)
        pos = 0.25 * (len(vs) - 1)
        lo = int(pos)
        q25 = vs[lo] + (vs[lo + 1] - vs[lo]) * (pos - lo) if lo < len(vs) - 1 else vs[lo]
        q25_src = f"板块 25 分位（{len(vs)} 家有效序列）"
    else:
        q25 = CG5_Q25_FALLBACK
        q25_src = f"有效序列不足 4 家，固定占位 q25={CG5_Q25_FALLBACK:g}pp"

    for cid, r in raw.items():
        if not r["available"]:
            continue
        score = _score_from_vol(r["vol_pp"], q25)
        penalized = False
        if CG5_NEGATIVE_PENALTY_ENABLE and r["negative_years"] > 0:
            score = min(score, CG5_NEGATIVE_PENALTY_CAP)
            penalized = True
        r["score"] = round(score, 4)
        r["q25_used"] = round(q25, 2)
        r["q25_source"] = q25_src
        r["penalized_negative"] = penalized
    return raw


def build_store_snapshot(data_dir: Path = DATA_DIR) -> dict:
    """从 data/financials.json 计算并返回全库 C-G5 快照（含登记参数元信息）。"""
    fin = json.loads((data_dir / "financials.json").read_text(encoding="utf-8"))
    rows = fin.get("financials", fin) if isinstance(fin, dict) else fin
    results = compute_cg5_block(rows)
    return {
        "kind": "CGovernanceCG5",
        "spec": "框架 v2 §3（2026-12-26 设计文档）",
        "params": {"bad_line_pp": CG5_BAD_LINE_PP, "min_years": CG5_MIN_YEARS,
                   "q25_fallback_pp": CG5_Q25_FALLBACK,
                   "negative_penalty_enabled": CG5_NEGATIVE_PENALTY_ENABLE},
        "results": results,
    }


if __name__ == "__main__":  # 脚本模式：打印并写 data/c_governance.json
    snap = build_store_snapshot()
    out = DATA_DIR / "c_governance.json"
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"written: {out}")
    for cid, r in snap["results"].items():
        if r["available"]:
            print(f"{cid}: vol={r['vol_pp']}pp score={r['score']} "
                  f"neg_years={r['negative_years']} years={r['years']}")
        else:
            print(f"{cid}: GAP ({r['n_years']}y) — {r['note'][:40]}")
