"""M0 合成 fixture 生成器：2 套基线 + 10 类逆向包。

从 data/bundles/inbox/TASK-0001/ 的 v3.0 样例派生（该样例为完整"真实为主"基线）：

  tests/fixtures/real_based/        真实为主基线（原样复制，真实公告 + 部分假设）
  tests/fixtures/assumption_based/  假设为主基线（source_type 换 DEMO_ASSUMPTION）
  data/reverse/RV-XX_*.json      10 类逆向包（各注入一处缺陷，对应一条 V 规则）

用法：
  .venv/Scripts/python scripts/make_fixtures.py

幂等：重复运行会重建输出目录。
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "bundles" / "inbox" / "TASK-0001"
GOLDEN_REAL = ROOT / "tests" / "fixtures" / "real_based"
GOLDEN_ASSUME = ROOT / "tests" / "fixtures" / "assumption_based"
REVERSE = ROOT / "data" / "reverse"

CASE_FILE = "TASK-0001_case_bundle_v3.0.json"
DERIV_FILE = "TASK-0001_derivative_bundle_v3.0.json"
META_FILE = "TASK-0001_report_meta.json"
MANIFEST_FILE = "TASK-0001_manifest.json"


def load(name: str) -> dict:
    return json.loads((SRC / name).read_text(encoding="utf-8"))


def dump(obj: dict, dest_dir: Path, name: str) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def swap_source_type(obj):
    """递归把 PUBLIC_SOURCE → DEMO_ASSUMPTION（假设为主基线）。"""
    if isinstance(obj, dict):
        if obj.get("source_type") == "PUBLIC_SOURCE":
            obj["source_type"] = "DEMO_ASSUMPTION"
        for v in obj.values():
            swap_source_type(v)
    elif isinstance(obj, list):
        for v in obj:
            swap_source_type(v)
    return obj


# ---------------------------------------------------------------------------
# 逆向包规格：每项 (文件名, 缺陷描述, 对应规则, 变异函数(case, deriv) -> 改动目标)
# ---------------------------------------------------------------------------

REVERSE_SPECS = [
    (
        "RV-01_fake_fact_value",
        "伪造数值：derivative 名义量 12000 ≠ case 套保量 10000",
        "V21",
        lambda c, d: d["instrument"]["notional_quantity"].update({"value": "12000"}),
    ),
    (
        "RV-02_case_transferability_mismatch",
        "错配案例：删除 transferability 条目破坏 1:1",
        "QTY（transferability==cases）",
        lambda c, d: c["transferability"].pop(0),
    ),
    (
        "RV-03_out_of_range_vol",
        "超范围波动率：隐含波动率 500%",
        "V17/V26（波动率合理区间 + 分桶）",
        lambda c, d: d["market_snapshot"]["implied_volatility"].update({"value": "5.0"}),
    ),
    (
        "RV-04_missing_required",
        "缺失必填字段：删除 external_purchase_quantity",
        "V01-V12（N0 结构校验）",
        lambda c, d: c["risk_paths"][0].pop("external_purchase_quantity", None),
    ),
    (
        "RV-05_full_hedge_no_lock",
        "锁价冲突：名义量 30000 吨超过外部采购量 20800 吨",
        "V32",
        lambda c, d: c["risk_paths"][0]["hedge_quantity"].update({"value": "30000"}),
    ),
    (
        "RV-06_direction_conflict",
        "方向冲突：COST_UP 配 PAY_ON_DOWN",
        "V37",
        lambda c, d: d["instrument"].update({"payoff_direction": "PAY_ON_DOWN"}),
    ),
    (
        "RV-07_stale_generation",
        "旧代次：source_case_bundle_id 指向不存在的旧包",
        "V38",
        lambda c, d: d["meta"].update({"source_case_bundle_id": "CASE-STALE-000000"}),
    ),
    (
        "RV-08_schema_version",
        "版本错误：schema_version 2.0（未知版本）",
        "版本协商 → CONTRACT_VIOLATION",
        lambda c, d: c["meta"].update({"schema_version": "2.0"}),
    ),
    (
        "RV-09_scenario_not_computable",
        "情景不可计算：SCN-001 标 INPUT_INCOMPLETE 却仍给数值",
        "V34",
        lambda c, d: d["model_runs"][1].update({"scenario_status": "INPUT_INCOMPLETE"}),
    ),
    (
        "RV-10_outcome_not_success",
        "非成功包：case 包 validation_status=FAILED",
        "V40",
        lambda c, d: c["meta"].update({"validation_status": "FAILED"}),
    ),
]


def make_reverse(case: dict, deriv: dict) -> None:
    if REVERSE.exists():
        shutil.rmtree(REVERSE)  # 幂等：先清空再生成，避免旧包残留
    REVERSE.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 逆向测试包（10 类）",
        "",
        "每类一个 JSON，从 TASK-0001 基线注入一处缺陷；缺陷由 N0/N5 的 V 规则拦截。",
        "",
        "| 文件 | 缺陷 | 对应规则 |",
        "|---|---|---|",
    ]
    for name, desc, rule, mutate in REVERSE_SPECS:
        c = copy.deepcopy(case)
        d = copy.deepcopy(deriv)
        mutate(c, d)
        # 判断缺陷落在 case 还是 deriv：对比是否被改动
        target = d if (json.dumps(d, sort_keys=True) != json.dumps(deriv, sort_keys=True)) else c
        dump(target, REVERSE, f"{name}.json")
        lines.append(f"| `{name}.json` | {desc} | {rule} |")
    (REVERSE / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    case = load(CASE_FILE)
    deriv = load(DERIV_FILE)
    meta = load(META_FILE)
    manifest = load(MANIFEST_FILE)

    # 1) 真实为主基线（原样）
    for name, obj in [
        ("case_bundle_v3.0.json", case),
        ("derivative_bundle_v3.0.json", deriv),
        ("report_meta.json", meta),
        ("manifest.json", manifest),
    ]:
        dump(obj, GOLDEN_REAL, name)

    # 2) 假设为主基线（source_type 换 DEMO_ASSUMPTION + synthetic 标记）
    ac = swap_source_type(copy.deepcopy(case))
    ad = swap_source_type(copy.deepcopy(deriv))
    ac["meta"]["bundle_id"] = "CASE-ASSUME-0001"
    ad["meta"]["bundle_id"] = "DERIV-ASSUME-0001"
    ad["meta"]["source_case_bundle_id"] = "CASE-ASSUME-0001"
    am = copy.deepcopy(meta)
    am["task_id"] = "ASSUME-0001"
    am["request_id"] = "REQ-ASSUME-0001"
    am["report_id"] = "RPT-ASSUME-0001"
    am["company_id"] = "COMP-ASSUME-001"
    am["data_coverage"]["real_ratio"] = 0.0
    am["data_coverage"]["assumption_list"] = ["全部数据为假设口径"]
    am["data_coverage"]["source_mix"] = {"DEMO_ASSUMPTION": 1.0}
    for name, obj in [
        ("case_bundle_v3.0.json", ac),
        ("derivative_bundle_v3.0.json", ad),
        ("report_meta.json", am),
    ]:
        dump(obj, GOLDEN_ASSUME, name)

    # 3) 10 类逆向包
    make_reverse(case, deriv)

    print("fixtures generated:")
    print(f"  golden/real_based: {len(list(GOLDEN_REAL.glob('*.json')))} files")
    print(f"  golden/assumption_based: {len(list(GOLDEN_ASSUME.glob('*.json')))} files")
    print(f"  reverse: {len(list(REVERSE.glob('RV-*.json')))} packages")


if __name__ == "__main__":
    main()
