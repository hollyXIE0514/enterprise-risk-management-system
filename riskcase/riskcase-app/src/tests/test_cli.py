# src/tests/test_cli.py
"""CLI 壳测试（Task 11）：只测壳的分发与输出格式，不测内核——敞口判断、
相似度、分流、检索、核验已被 Task 9/10 测试覆盖（裁定 4）。

禁真调（裁定 4）：本文件 monkeypatch analyze.run_analysis / qa.answer，
LLM 永不触网、台账零写入；向量库装载统一替换为 None（真实两路在 Task 11
Step 5 端到端人工验证实跑，不在单测里）。
"""
from pathlib import Path

import pytest
import yaml

from src.lib import analyze, cli, qa
from src.lib.analyze import CompanyForm

# 演示表单已进版本库（终审 2026-12-03 修 4③：.gitignore **/data/** 下放行），
# 路径锚定仓库根解析，不随 CWD 漂移；skipif 仅作缺文件环境的安全网
_APP_ROOT = Path(__file__).resolve().parents[2]
_DEMO_FORM = _APP_ROOT / "data" / "demo_form.yaml"
_NO_DEMO_FORM = "演示表单 data/demo_form.yaml 缺失：恢复 riskcase-app/data/ 后重跑"


def _stub_store():
    """壳分发测试的数据替身：不经真实 data/（REPL/ask 不验证数据透传）。"""
    return {"companies": []}


# ---------------------------------------------------------------------------
# 替身结果包：与 run_analysis 真实返回同构（七键，Task 9 输出包口径）
# ---------------------------------------------------------------------------

def _fake_analysis():
    return {
        "exposure": {
            "company_id": "300207.SZ",
            "company_name": "深圳市欣旺达智能股份有限公司",
            "direction": "买入", "direction_code": "INPUT_COST",
            "commodity": "碳酸锂", "as_of": "2025",
            "c1": 5.0 / 120.0, "c2": 20.0 / 120.0, "red_line_status": "clear",
        },
        "matches": [],
        "referenceable": [{
            "company_id": "300769.SZ", "company_name": "深圳市德方纳米科技股份有限公司",
            "match_id": "M-300207-REF-300769-2025", "band": "S", "total_score": 0.9331,
            "red_line_status": "clear", "action": "正面参考",
            "insufficient": False,
            "reason": "S且红线状态 clear（C1=0.0123 带内、C2=0.05 带内）——披露与套保行为可正面参照",
        }],
        "not_referenceable": [{
            "company_id": "301358.SZ", "company_name": "湖南裕能新能源电池材料股份有限公司",
            "match_id": "M-300207-REF-301358-2025", "band": "S", "total_score": 0.8397,
            "red_line_status": "hit", "action": "反面教材",
            "insufficient": False,
            "reason": "S且红线状态 hit（C1=2.1 超过超配线、C2=4.0 超过超配线），"
                      "套保操作触红线——不可参照其操作，作反面教材警示",
        }],
        "background": [],
        "advice": "若参照德方纳米的披露口径，则……（演示替身建议文本）",
    "strategy_learning": {"advice": [
        {"role": "标杆结构（向它学什么）", "company": "德方纳米", "label": "制度化稳健型",
         "structure": {}, "diffs": [], "practices": [], "wording": "向德方纳米学习：制度化执行"},
        {"role": "反面结构（避免什么）", "company": "湖南裕能", "label": "纸面承诺型",
         "why": "授权与执行脱节", "wording": "避免湖南裕能：授权与执行脱节"}]},
        "data_gaps": ["目标侧期货占比（C3）未填报，置 null"],
    }


@pytest.fixture(autouse=True)
def _no_vector_route(monkeypatch):
    # 壳测试禁向量路（裁定 4 禁真调的组成部分）：真实两路在 Step 5 端到端实跑
    monkeypatch.setattr(cli, "_load_collection", lambda: None)


# ---------------------------------------------------------------------------
# brief Step 1 两测试（逐字口径）：analyze 四段输出 / ask 输出
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _DEMO_FORM.exists(), reason=_NO_DEMO_FORM)
def test_analyze_prints_exposure_lists_and_gaps(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_all", lambda *a, **kw: _stub_store())
    monkeypatch.setattr(analyze, "run_analysis", lambda form, store, **kw: _fake_analysis())
    rc = cli.main(["analyze", str(_DEMO_FORM)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "成本端（买入套保）" in out             # 方向代码中文化（v14）
    assert "敞口判断" in out   # v25 结构断言
    assert "缺口" in out
    # 控制器裁定 1：可参照含 band/分数/理由；不可参照含反面教材理由——
    # C1 数值与红线线值
    assert "敞口判断" in out and "缺口声明" in out   # v25 清单节移除后结构断言
    assert "警戒标准" in out
    # 建议段（brief：清单 → 建议 → 缺口声明）
    assert "分析建议" in out and "演示替身建议文本" in out


@pytest.mark.skipif(not _DEMO_FORM.exists(), reason=_NO_DEMO_FORM)
def test_analyze_passes_form_and_store(monkeypatch, capsys, store):
    seen = {}

    def fake(form, s, **kw):
        seen["form"], seen["store"] = form, s
        return _fake_analysis()

    monkeypatch.setattr(analyze, "run_analysis", fake)
    assert cli.main(["analyze", str(_DEMO_FORM)]) == 0
    assert isinstance(seen["form"], CompanyForm)
    assert seen["form"].company_id == "300207.SZ"          # 欣旺达演示档案
    assert seen["form"].direction == "买入"
    assert seen["store"]["companies"] == store["companies"]  # load_all 原样透传


def test_ask_prints_answer_sources_and_gaps(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_all", lambda *a, **kw: _stub_store())
    monkeypatch.setattr(qa, "answer", lambda q, s, collection=None, **kw: {
        "answer": "德方纳米与万润新能……（演示替身回答文本）",
        "sources": ["deriv_notes:300769.SZ:2025"],
        "data_gaps": ["未核验引文：「某句」（未能逐字命中检索资料，已从回答中剔除）"],
    })
    rc = cli.main(["ask", "万润和裕能像不像"])
    out = capsys.readouterr().out
    assert rc == 0
    assert out.strip()                                     # 输出非空（brief Step 1）
    assert "来源" in out
    assert "演示替身回答文本" in out
    assert "缺口" in out


def test_ask_passes_question_store_and_collection(monkeypatch, capsys, store):
    seen = {}

    def fake(q, s, collection=None, **kw):
        seen.update(q=q, s=s, collection=collection)
        return {"answer": "答", "sources": [], "data_gaps": []}

    monkeypatch.setattr(qa, "answer", fake)
    assert cli.main(["ask", "万润和裕能像不像"]) == 0
    assert seen["q"] == "万润和裕能像不像"
    assert seen["s"]["companies"] == store["companies"]
    assert seen["collection"] is None                      # autouse fixture 禁向量路


# ---------------------------------------------------------------------------
# REPL：`问> ` 提示，exit / quit 退出（裁定 1）
# ---------------------------------------------------------------------------

def test_repl_answers_then_exit(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_all", lambda *a, **kw: _stub_store())
    inputs = iter(["万润的套保情况", "exit"])
    prompts = []
    # 替身记下壳传给 input 的提示符（input 提示符由 REPL 打到终端，cap 终端不回收）
    monkeypatch.setattr("builtins.input",
                        lambda prompt="": (prompts.append(prompt), next(inputs))[1])
    monkeypatch.setattr(qa, "answer", lambda q, s, collection=None, **kw:
                        {"answer": "替身回答", "sources": ["x#1"], "data_gaps": ["g"]})
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    # `问> ` 提示符（裁定 1）：每问与退出指令前各提示一次
    assert prompts == [cli.REPL_PROMPT, cli.REPL_PROMPT]
    assert "替身回答" in out
    assert "再见" in out


def test_repl_quit_also_exits_without_answering(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_all", lambda *a, **kw: _stub_store())
    monkeypatch.setattr("builtins.input", lambda prompt="": "quit")

    def boom(*a, **kw):
        raise AssertionError("quit 之前不应触达问答内核")

    monkeypatch.setattr(qa, "answer", boom)
    assert cli.main([]) == 0


# ---------------------------------------------------------------------------
# 坏路径与坏表单：壳 fail-honest，不触达内核
# ---------------------------------------------------------------------------

def test_analyze_missing_form_file_fails_cleanly(capsys):
    assert cli.main(["analyze", "data/no_such_form.yaml"]) == 2
    err = capsys.readouterr().err
    assert "不存在" in err


def test_analyze_rejects_unknown_field_without_touching_core(monkeypatch, capsys, tmp_path):
    def boom(*a, **kw):
        raise AssertionError("坏表单不应触达内核")

    monkeypatch.setattr(analyze, "run_analysis", boom)
    bad = tmp_path / "bad.yaml"
    bad.write_text("company_id: 300207.SZ\nnot_a_field: 1\n", encoding="utf-8")
    assert cli.main(["analyze", str(bad)]) == 2
    captured = capsys.readouterr()
    assert "未知字段" in captured.out + captured.err


def test_analyze_rejects_incomplete_form_without_touching_core(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(analyze, "run_analysis",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("坏表单不应触达内核")))
    bad = tmp_path / "thin.yaml"
    bad.write_text("company_id: 300207.SZ\n", encoding="utf-8")   # 缺其余必填字段
    assert cli.main(["analyze", str(bad)]) == 2
    captured = capsys.readouterr()
    assert "表单装载失败" in captured.out + captured.err


# ---------------------------------------------------------------------------
# demo_form.yaml 本体：顶层标记、18 字段齐、仿真字段清单可机检
# ---------------------------------------------------------------------------

# 核验文档没有的数值字段（controller 裁定 2：逐字段 demo_assumption 注释 +
# demo_assumptions 清单块），真实字段不得混入
_SIMULATED_FIELDS = ["cost_total_100m", "debt_ratio", "futures_ratio", "gross_margin",
                     "lithium_cost_ratio", "notional_end_100m", "notional_purchased_100m",
                     "ocf_to_revenue", "procurement_mode", "revenue_100m"]


@pytest.mark.skipif(not _DEMO_FORM.exists(), reason=_NO_DEMO_FORM)
def test_demo_form_has_marker_all_fields_and_assumption_marks():
    payload = yaml.safe_load(_DEMO_FORM.read_text(encoding="utf-8"))
    assert payload["user_provided"] is True                # 顶层自报口径标记
    # v13/v24：内部参数与选填补充字段不强制出现在演示表单
    internal = {"preset_custom_key", "authorized_margin_cap_100m", "margin_used_100m",
                "target_coverage_ratio", "net_profit_100m", "revenue_growth",
                "inventory_days", "current_ratio"}
    form_fields = set(CompanyForm.model_fields) - internal
    assert form_fields <= set(payload)
    # 真实字段（电池厂核验文档口径）
    assert payload["company_id"] == "300207.SZ"
    assert payload["company_name"] == "深圳市欣旺达智能股份有限公司"
    assert payload["main_business"] == "锂离子电池"
    assert payload["direction"] == "买入"
    assert payload["lithium_dependence"] == "主原料"
    assert payload["as_of"] == "2025"
    assert payload["hedge_years_disclosed"] == 3           # 2023-03 起年度公告推导
    # 仿真字段：清单块与裁定清单一致，真实字段不得混入
    assert sorted(payload["demo_assumptions"]) == sorted(_SIMULATED_FIELDS)
    assert "company_id" not in payload["demo_assumptions"]
