"""P7-1：章节/小节编号体系（第N章 · N.M · N.M.K）与目录、末页签署行。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.doc_model import DocModel
from deriv_report.report_spec import (
    CHAPTER_SEQ,
    CHAPTER_TITLES,
    REPORT_SPEC,
    chapter_label,
    section_label,
    sub_label,
)
from deriv_report.render import typst as T
from deriv_report.render.doc_builder import build_doc_model

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


# ---------------------------------------------------------------------------
# spec 本身
# ---------------------------------------------------------------------------


def test_spec_has_twelve_chapters():
    assert len(REPORT_SPEC) == 12
    assert [ch.chapter_id for ch in REPORT_SPEC] == [f"S{i:02d}" for i in range(1, 13)]
    assert "S13" not in CHAPTER_TITLES


def test_spec_section_keys_are_hierarchical():
    for chapter in REPORT_SPEC:
        number = CHAPTER_SEQ[chapter.chapter_id]
        for section in chapter.sections:
            assert section.key.split(".")[0] == str(number), (chapter.chapter_id, section.key)
            for sub in section.subs:
                assert sub.key.startswith(section.key + ".")


def test_labels():
    assert chapter_label("S03") == "第3章"
    assert chapter_label("S12") == "第12章"
    assert section_label("S03.2") == "3.2"
    assert sub_label("S03.1.1") == "3.1.1"
    assert section_label("S99.1") == ""


def test_each_chapter_has_sections():
    for chapter in REPORT_SPEC:
        assert chapter.sections, chapter.chapter_id
        assert chapter.question


# ---------------------------------------------------------------------------
# 文档模型与 Typst 源
# ---------------------------------------------------------------------------


def _claims():
    return [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S03",
            "section": "S03.1",
            "sub": "S03.1.1",
            "claim_text": "库存周期放大价格波动。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price"],
        },
        {
            "claim_id": "CLAIM-0002",
            "section_id": "S03",
            "section": "S03.1",
            "sub": "S03.1.2",
            "claim_text": "汇率通过进口成本传导。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price"],
        },
        {
            "claim_id": "CLAIM-0003",
            "section_id": "S03",
            "section": "S03.2",
            "claim_text": "产业供需错配加剧波动。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price"],
        },
    ]


def test_doc_model_carries_section_ids(view):
    doc = build_doc_model(view, _claims(), task_id="T-HEAD", report_date="2026-09-30")
    paragraphs = [b for b in doc.blocks if b.type == "paragraph"]
    assert paragraphs[0].section_id == "S03.1"
    assert paragraphs[0].sub_id == "S03.1.1"
    assert paragraphs[2].section_id == "S03.2"


def test_typst_headings_use_chinese_chapter_labels(view):
    doc = build_doc_model(view, _claims(), task_id="T-HEAD", report_date="2026-09-30")
    data = T.build_data(view, report_date="2026-09-30", task_id="T-HEAD")
    source = T.build_typ_source(view, _claims(), task_id="T-HEAD", report_date="2026-09-30", data=data, doc=doc)

    assert "#heading(level: 1, outlined: true)[第3章　风险因子识别与传导路径]" in source
    assert "#heading(level: 2, outlined: true)[3.1　宏观因素]" in source
    assert "#heading(level: 2, outlined: true)[3.2　产业因素]" in source
    assert "#heading(level: 3, outlined: false)[3.1.1　锂价与库存周期]" in source
    assert "#heading(level: 3, outlined: false)[3.1.2　汇率与进口成本]" in source


def test_toc_includes_two_levels():
    template = (ROOT / "typst/components.typ").read_text(encoding="utf-8")
    assert "depth: 2" in template
    assert "2em" in template


def test_toc_indent_is_zero_based():
    """Typst outline 的 level 从 0 开始：一级 0pt、二级 2em（否则方向会反）。"""
    components = (ROOT / "typst/components.typ").read_text(encoding="utf-8")
    assert "level == 0 { 0pt }" in components


def test_every_paragraph_gets_first_line_indent():
    """所有正文段落（含小节首段/导语）统一首行缩进 2 字符。"""
    components = (ROOT / "typst/components.typ").read_text(encoding="utf-8")
    assert "first-line-indent: (amount: 2em, all: true)" in components
    # 导语不再做成引用块（无左边框、无独立字号）
    assert "#let lead(body) = block(" not in components


def test_footer_sign_line_only_on_last_page():
    template = (ROOT / "typst/template.typ").read_text(encoding="utf-8")
    assert "sign-line" in template
    assert "counter(page).final()" in template
    assert "p == total" in template


def test_front_matter_has_no_page_numbers(view):
    """封面/目录不显示页码；正文从第 1 章重置为第 1 页。"""
    template = (ROOT / "typst/template.typ").read_text(encoding="utf-8")
    assert "body-started" in template
    assert "if body-started.get()" in template

    doc = build_doc_model(view, _claims(), task_id="T-HEAD", report_date="2026-09-30")
    source = T.emit_typst(doc=doc, draft=False)
    assert "#counter(page).update(1)" in source
    assert "#body-started.update(true)" in source
    # 重置发生在第 1 章之前
    assert source.index("#counter(page).update(1)") < source.index("#heading(level: 1, outlined: true)[第1章")


def test_sign_page_removed_from_report():
    """签批页不再进入 PDF：组件不提供 sign-block，签署改为末页页脚一行。"""
    components = (ROOT / "typst/components.typ").read_text(encoding="utf-8")
    assert "sign-block" not in components

    doc = DocModel(
        task_id="T-HEAD",
        report_date="2026-09-30",
        report_type="HEDGE_STRATEGY_EVAL",
        company="测试公司",
        underlying="LC",
        blocks=[],
        numbering={},
    )
    source = T.emit_typst(
        doc=doc,
        draft=False,
        sign={"line": "v1.0.0｜张三｜2026-11-29", "source_hash": "abc"},
    )
    assert 'sign-line: "v1.0.0｜张三｜2026-11-29"' in source
    assert "#sign-block" not in source
