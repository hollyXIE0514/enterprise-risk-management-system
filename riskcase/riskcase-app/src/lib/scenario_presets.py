# -*- coding: utf-8 -*-
"""经营情景预设与参数包机制（负责人 2026-12-26 确认架构）。

三层：
- 系统预设（SYSTEM_PRESETS）：悲观/正常/乐观三套，全部参数标注
  EXPERT_PLACEHOLDER——标准由企业专家确定，现阶段系统给占位预设
- 企业自定义包（data/scenario_presets.json 的 custom 键）：大型企业专家
  自行设定参数（"创设一种他们的预设"），仅覆盖框架参数，注册后供选择
- 可覆盖边界：线值/权重/锚点等**参数**可覆盖；可审计红线流程
  （LLM 不算分、缺口不编造、确定性计算）**不可覆盖**——本模块只产出
  参数字典，流程纪律在引擎层硬编码

每次分析输出记录所用参数包 ID（preset_used），报告与 JSON 可追溯。

系统建议（suggest_scenario）：按填报毛利率确定性推导建议情景（<5% 悲观 /
>15% 乐观 / 其间正常），输出为建议、以用户选择为准。
"""
from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
CUSTOM_FILE = DATA_DIR / "scenario_presets.json"

PRESET_VERSION = "system_v1"
EXPERT_PLACEHOLDER = "占位预设（待企业专家校准）"

# 三套系统预设：red_lines 为红线四线值（结构同 similarity.RED_LINES）；
# emphasis 用于参照文案的情景化叙述。
SYSTEM_PRESETS: dict[str, dict] = {
    "pessimistic": {
        "preset_id": "system_v1_pessimistic",
        "name": "经营悲观（下行期）",
        "rationale": "下行期利润缓冲薄，同等价格波动杀伤力放大数倍——套保是生存工具，"
                     "覆盖不足是最危险的失败模式（反面教材密集于下行期）；同时现金流紧张，"
                     "需配合分批滚动与保证金预案",
        "red_lines": {"c1_low": 0.05, "c2_low": 0.10, "c1_high": 0.20, "c2_high": 0.40},
        "emphasis": "下限评价（最差不能比案例库下行期反面教材更差）",
        "param_status": EXPERT_PLACEHOLDER,
    },
    "normal": {
        "preset_id": "system_v1_normal",
        "name": "正常经营（现行口径）",
        "rationale": "带内覆盖 + IFRS 9 双重测试 + 基差管理——与 v1 登记线值一致",
        "red_lines": {"c1_low": 0.01, "c2_low": 0.02, "c1_high": 0.20, "c2_high": 0.40},
        "emphasis": "带内合规评价",
        "param_status": EXPERT_PLACEHOLDER,
    },
    "optimistic": {
        "preset_id": "system_v1_optimistic",
        "name": "经营乐观（上行期）",
        "rationale": "上行期最危险的两个失败模式是过度自信不套与投机化超配——套保是纪律"
                     "工具，超配线收紧（投机敞口提前预警）",
        "red_lines": {"c1_low": 0.01, "c2_low": 0.02, "c1_high": 0.10, "c2_high": 0.20},
        "emphasis": "纪律评价（不能滑向投机，要比案例库上行期标杆做得更好）",
        "param_status": EXPERT_PLACEHOLDER,
    },
}

SCENARIO_KEYS = ("pessimistic", "normal", "optimistic")
SCENARIO_NAMES = {"pessimistic": "悲观", "normal": "正常", "optimistic": "乐观"}


def load_custom_presets() -> dict:
    """企业自定义参数包：data/scenario_presets.json 的 custom 键（缺失 → {}）。

    结构：{"custom": {"<company_id 或用户自定义 key>": {preset 同构 dict}}}
    自定义包必须带 preset_id / name / red_lines；param_status 由加载器
    覆写为 custom 登记，防止伪装成系统预设。
    """
    if not CUSTOM_FILE.exists():
        return {}
    try:
        data = json.loads(CUSTOM_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for key, preset in (data.get("custom") or {}).items():
        if not isinstance(preset, dict) or "red_lines" not in preset:
            continue
        p = dict(preset)
        p.setdefault("preset_id", f"custom_{key}")
        p.setdefault("name", f"企业自定义（{key}）")
        p["param_status"] = f"CUSTOM（企业专家自定义，key={key}）"
        p["custom_key"] = key
        out[key] = p
    return out


def get_preset(scenario: str, custom_key: str | None = None) -> dict:
    """取参数包：custom_key 优先（企业自定义），否则系统三套之一；未知 → normal。"""
    if custom_key:
        custom = load_custom_presets()
        if custom_key in custom:
            return custom[custom_key]
    if scenario in SCENARIO_KEYS:
        return SYSTEM_PRESETS[scenario]
    return SYSTEM_PRESETS["normal"]


def suggest_scenario(gross_margin: float | None) -> dict:
    """系统建议情景（确定性推导；输出为建议，用户选择优先）。"""
    if gross_margin is None:
        return {"suggested": None, "note": "毛利率未填报，无法推导建议情景"}
    if gross_margin < 0.05:
        s = "pessimistic"
        note = f"填报毛利率 {round(gross_margin * 100, 2):g}% 低于 5%——利润缓冲薄，建议按悲观情景评价"
    elif gross_margin > 0.15:
        s = "optimistic"
        note = f"填报毛利率 {round(gross_margin * 100, 2):g}% 高于 15%——量利齐升期，建议按乐观情景重点评价纪律性"
    else:
        s = "normal"
        note = f"填报毛利率 {round(gross_margin * 100, 2):g}% 处于 5%—15% 带内，建议按正常情景评价"
    return {"suggested": s, "note": note}
