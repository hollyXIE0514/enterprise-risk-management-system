"""P1：Typst 排版后端测试（数据绑定 / 值引用 / 编译 / 可复现 / 缓存）。"""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.render import typst as T

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def view():
    case = json.loads(CASE.read_text(encoding="utf-8"))
    deriv = json.loads(DERIV.read_text(encoding="utf-8"))
    return build_logical_view(case, deriv)


@pytest.fixture(scope="module")
def data(view):
    return T.build_data(view, report_date="2026-09-30")


@pytest.fixture(scope="module")
def claims(data):
    """用数据表里真实存在的字段构造 claims，避免引用不存在的锚点。"""
    run_id = next(iter(data["model"]))
    field = next(iter(data["model"][run_id]))
    fact_id = next(iter(data["facts"]), None)

    ph_mr = "{{mr:" + run_id + "." + field + "}}"
    items = [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S01",
            "role": "lead",
            "claim_text": "本报告评估标的的风险管理方案，关键数值为 " + ph_mr + "。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": [f"{run_id}.{field}"],
        },
        {
            "claim_id": "CLAIM-0002",
            "section_id": "S07",
            "role": "body",
            "subsection": "结构条款",
            "claim_text": "拟议结构在执行价与名义量上保持与上游一致。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]
    if fact_id:
        items.append(
            {
                "claim_id": "CLAIM-0003",
                "section_id": "S02",
                "claim_text": "企业事实参考 {{fact:" + fact_id + "}}。",
                "claim_type": "FACT",
                "criticality": "BLOCKING",
                "anchor_refs": [fact_id],
            }
        )
    return items


@pytest.fixture(scope="module")
def typst_ready():
    try:
        T.resolve_typst_bin()
    except FileNotFoundError:
        pytest.skip("未安装 typst，跳过编译类测试")


# ---------------------------------------------------------------------------
# 数据与引用
# ---------------------------------------------------------------------------


def test_data_namespaces(data):
    for key in ("meta", "model", "case", "snap", "facts", "static", "ctx"):
        assert key in data
    assert data["model"], "model 命名空间不应为空"
    entry = next(iter(next(iter(data["model"].values())).values()))
    for key in ("display", "display_num", "raw", "unit", "precision", "source", "ref"):
        assert key in entry


def test_claim_text_becomes_value_reference(claims):
    text = T.render_claim_text(claims[0]["claim_text"])
    assert "{{" not in text and "}}" not in text
    assert '#mr("' in text


def test_escape_special_markup():
    escaped = T.escape_typst("价格 # 与 * 与 _ 与 1000")
    assert "\\#" in escaped and "\\*" in escaped and "\\_" in escaped
    # 数字不转义（它只是文本；真正的防线是"正文不含数字"由生成器保证）
    assert "1000" in escaped


def test_typ_source_has_no_placeholders(view, data, claims):
    source = T.build_typ_source(
        view, claims, task_id="T-UNIT", report_date="2026-09-30", draft=True, data=data
    )
    assert "{{" not in source
    assert "#import \"template.typ\"" in source
    assert "#toc()" in source
    for label in ("第1章", "第7章", "第12章"):
        assert label in source
    assert "1.1　风险判断" in source


# ---------------------------------------------------------------------------
# 编译
# ---------------------------------------------------------------------------


def test_render_report_end_to_end(view, claims, typst_ready, tmp_path):
    result = T.render_report(
        view, claims, task_id=f"T-UNIT-{uuid4().hex[:6]}", out_dir=tmp_path / "out", draft=True
    )
    assert result.ok, result.log
    assert result.pdf and Path(result.pdf).exists()
    assert Path(result.pdf).stat().st_size > 10_000
    assert (result.workdir / "data.json").exists()
    assert "#show: report.with(" in (result.workdir / "report.typ").read_text(encoding="utf-8")


def test_compilation_is_reproducible(view, claims, typst_ready, tmp_path):
    result = T.render_report(
        view, claims, task_id=f"T-REPRO-{uuid4().hex[:6]}", out_dir=tmp_path / "out", draft=True
    )
    assert result.ok, result.log
    workdir = result.workdir
    again = T.compile_typst(
        workdir,
        workdir / "again.pdf",
        report_date="2026-09-30",
        use_cache=False,
    )
    assert again.ok, again.log
    assert sha256(Path(result.pdf).read_bytes()).hexdigest() == sha256(
        Path(again.pdf).read_bytes()
    ).hexdigest()


def test_cache_hit_returns_without_recompile(view, claims, typst_ready, tmp_path):
    task_id = f"T-CACHE-{uuid4().hex[:6]}"  # 唯一 id：保证首次编译是冷启动
    first = T.render_report(
        view, claims, task_id=task_id, out_dir=tmp_path / "out", draft=True
    )
    assert first.ok and not first.cached
    second = T.render_report(
        view, claims, task_id=task_id, out_dir=tmp_path / "out", draft=True
    )
    assert second.ok and second.cached
    # 不断言 elapsed_ms：时间受机器负载影响，容易偶发失败；缓存命中已由 cached 保证


def test_pdf_a_2b_compiles(view, claims, typst_ready, tmp_path):
    result = T.render_report(
        view,
        claims,
        task_id=f"T-A2B-{uuid4().hex[:6]}",
        out_dir=tmp_path / "out",
        draft=False,
        pdf_standard="a-2b",
    )
    assert result.ok, result.log
    assert Path(result.pdf).name == "report_a2b.pdf"


def test_scenario_table_without_model_uses_dash(view):
    """缺字段时单元格回退为 —，而不是让编译报错。"""
    from deriv_report.render.doc_builder import _scenario_table

    if not view.scenarios:
        pytest.skip("该包无情景数据")
    block = _scenario_table(view, {"model": {}}, block_id="B1", chapter_id="S09", owner="CLAIM-X")
    assert block is not None
    first = block.rows[0].cells["terminal"]
    assert len(first) == 1 and first[0].t == "text" and first[0].v == "—"


def test_escape_string_quotes():
    assert T._escape_string('a"b\\c') == 'a\\"b\\\\c'


# ---------------------------------------------------------------------------
# N7a 节点（不接线，直接调用验证契约）
# ---------------------------------------------------------------------------


def test_n7a_node_returns_draft_pdf(view, claims, typst_ready):
    from deriv_report.graph.nodes.n7a_typeset import n7a_typeset

    state = {
        "task_id": f"T-N7A-{uuid4().hex[:6]}",
        "logical_view": view.model_dump_json(),
        "claims": claims,
    }
    patch = n7a_typeset(state)
    assert patch["draft_pdf"] and Path(patch["draft_pdf"]).exists()
    artifacts = patch["draft_artifacts"]
    assert Path(artifacts["typ"]).exists()
    assert Path(artifacts["data"]).exists()
    assert len(artifacts["sha256"]) == 64
    # 状态里不放全文
    assert "typ_source" not in patch
    assert "data_json" not in patch


def test_n7a_node_respects_html_backend(monkeypatch, view, claims):
    from deriv_report.config import settings
    from deriv_report.graph.nodes.n7a_typeset import n7a_typeset

    monkeypatch.setattr(settings, "RENDER_BACKEND", "html")
    patch = n7a_typeset(
        {"task_id": "T-N7A-HTML", "logical_view": view.model_dump_json(), "claims": claims}
    )
    assert patch["draft_pdf"] is None
    assert "html" in patch["compile_log"][0]
