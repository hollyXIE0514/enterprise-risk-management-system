"""情景预设与参数包机制测试（v13）：预设线值 / 系统建议 / 红线参数化 / 锚点。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.lib import scenario_presets as SP  # noqa: E402
from src.lib.similarity import red_line_status  # noqa: E402


def test_three_system_presets_exist():
    assert set(SP.SYSTEM_PRESETS) == {"pessimistic", "normal", "optimistic"}
    for key, p in SP.SYSTEM_PRESETS.items():
        assert p["preset_id"].startswith("system_v1")
        assert set(p["red_lines"]) == {"c1_low", "c2_low", "c1_high", "c2_high"}
        assert "占位预设" in p["param_status"]               # 全部占位待专家校准（v14 中文）


def test_pessimistic_tightens_low_lines():
    """悲观预设低配线收紧（1%→5%）——下行期覆盖不足高危。"""
    p = SP.get_preset("pessimistic")
    assert p["red_lines"]["c1_low"] == 0.05
    assert p["red_lines"]["c1_high"] == 0.20                 # 超配线与默认一致


def test_optimistic_tightens_high_lines():
    """乐观预设超配线收紧（150%→100%）——上行期投机化高危。"""
    p = SP.get_preset("optimistic")
    assert p["red_lines"]["c1_high"] == 0.10
    assert p["red_lines"]["c2_high"] == 0.20
    assert p["red_lines"]["c1_low"] == 0.01                  # 低配线不动


def test_normal_matches_default():
    assert SP.get_preset("normal")["red_lines"] == SP.SYSTEM_PRESETS["normal"]["red_lines"]
    assert SP.SYSTEM_PRESETS["normal"]["red_lines"]["c1_low"] == 0.01


def test_unknown_scenario_falls_back():
    assert SP.get_preset("whatever")["preset_id"] == "system_v1_normal"


def test_custom_preset_roundtrip(tmp_path, monkeypatch):
    """企业自定义参数包：写入 custom 文件 → get_preset 优先取自定义 → 状态标记 CUSTOM。"""
    f = tmp_path / "scenario_presets.json"
    f.write_text(json_custom(), encoding="utf-8")
    monkeypatch.setattr(SP, "CUSTOM_FILE", f)
    p = SP.get_preset("normal", "acme_corp")
    assert p["preset_id"] == "custom_acme_corp"
    assert p["red_lines"]["c1_low"] == 0.03
    assert "CUSTOM" in p["param_status"]
    assert "EXPERT_PLACEHOLDER" not in p["param_status"]
    # 无自定义 key → 系统预设
    assert SP.get_preset("normal", None)["preset_id"] == "system_v1_normal"


def json_custom():
    import json
    return json.dumps({"custom": {"acme_corp": {
        "name": "ACME 集团专家预设",
        "red_lines": {"c1_low": 0.03, "c2_low": 0.05, "c1_high": 1.2, "c2_high": 2.5},
    }}}, ensure_ascii=False)


def test_suggest_scenario_thresholds():
    assert SP.suggest_scenario(0.03)["suggested"] == "pessimistic"
    assert SP.suggest_scenario(0.10)["suggested"] == "normal"
    assert SP.suggest_scenario(0.20)["suggested"] == "optimistic"
    assert SP.suggest_scenario(None)["suggested"] is None


def test_red_line_accepts_preset_lines():
    """红线判定参数化：C1=3% 在默认线 clear、悲观线（5%）hit。"""
    yearly = [{"year": 2025, "c1": 0.03, "c2": 0.3,
               "zero_disclosed": False, "source_type": "USER_PROVIDED"}]
    assert red_line_status(yearly) == "clear"                      # 默认线 1%
    assert red_line_status(yearly, red_lines=SP.get_preset("pessimistic")["red_lines"]) == "hit"


def test_case_side_redline_uses_default():
    """案例方红线保持默认线（客观历史判定），不受目标预设影响。"""
    yearly = [{"year": 2024, "c1": 0.03, "c2": 0.3,
               "zero_disclosed": False, "source_type": "REAL"}]
    assert red_line_status(yearly) == "clear"
