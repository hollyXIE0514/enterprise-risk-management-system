"""P2：Document Model / 编号系统 / 值引用与锚点账本测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.doc_model import Block, Column, DocModel, Row, Segment
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.render.inline import parse_segments, segments_plain_text
from deriv_report.render.numbering import CHAPTER_SEQ, Numbering, assign_numbers
from deriv_report.render.typst_emit import emit_typst

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture(scope="module")
def claims():
    return [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S01",
            "role": "lead",
            "claim_text": "覆盖率为 {{mr:CHK-002.coverage_ratio}}，未覆盖 {{mr:CHK-002.uncovered_quantity}}。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CHK-002.coverage_ratio", "CHK-002.uncovered_quantity"],
        },
        {
            "claim_id": "CLAIM-0002",
            "section_id": "S02",
            "claim_text": "企业营收 {{fact:FACT-FIN-001}}。",
            "claim_type": "FACT",
            "criticality": "BLOCKING",
            "anchor_refs": ["FACT-FIN-001"],
        },
        {
            "claim_id": "CLAIM-0009",
            "section_id": "S09",
            "claim_text": "三类情景下的对冲效果见下表。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]


@pytest.fixture(scope="module")
def doc(view, claims):
    return build_doc_model(view, claims, task_id="T-P2", report_date="2026-09-30")


# ---------------------------------------------------------------------------
# 片段
# ---------------------------------------------------------------------------


def test_parse_segments_splits_text_and_values():
    segs = parse_segments("价格为 {{mr:CALC-001.price}} 元，另见 {{fact:FACT-FIN-001}}。")
    assert [s["t"] for s in segs] == ["text", "value", "text", "value", "text"]
    assert segs[1]["ref"] == "CALC-001" and segs[1]["field"] == "price"
    assert segs[3]["ns"] == "fact"


def test_segments_roundtrip_to_placeholder_text():
    text = "覆盖 {{mr:CHK-002.coverage_ratio}} 与 {{case:CASE-A01.shock_magnitude}}"
    assert segments_plain_text(parse_segments(text)) == text


def test_value_segment_carries_no_number(doc):
    for block in doc.blocks:
        for seg in block.segments:
            if seg.t == "value":
                assert seg.v is None, "数值片段不得携带字面值"
                assert seg.ref


# ---------------------------------------------------------------------------
# 编号
# ---------------------------------------------------------------------------


def test_chapter_sequence_is_1_based():
    assert CHAPTER_SEQ["S01"] == 1
    assert CHAPTER_SEQ["S12"] == 12


def test_numbering_is_chapter_scoped(doc):
    labels = doc.numbering
    assert labels.get("table:tab_kpi") == "表 1-1"
    assert labels.get("table:tab_scenario") == "表 9-1"
    assert labels.get("figure:fig_s02") == "图 2-1"
    assert labels.get("figure:fig_s09") == "图 9-1"


def _table(block_id: str, table_id: str, chapter: str) -> Block:
    return Block(
        block_id=block_id,
        type="table",
        chapter_id=chapter,
        table_id=table_id,
        owner_claim_id="CLAIM-0001",
        caption="测试表",
        columns=[Column(key="a", label="A")],
        rows=[Row(row_id="R1", cells={"a": [Segment(t="text", v="x")]})],
    )


def test_numbering_reflows_after_deletion():
    """删掉第一张表后，第二张表应顶上来成为 1-1（不留空号）。"""
    blocks = [_table("B1", "t1", "S01"), _table("B2", "t2", "S01"), _table("B3", "t3", "S01")]
    first = assign_numbers(blocks)
    assert first.labels["table:t1"] == "表 1-1"
    assert first.labels["table:t3"] == "表 1-3"

    del blocks[0]
    second = assign_numbers(blocks)
    assert second.labels["table:t2"] == "表 1-1"
    assert second.labels["table:t3"] == "表 1-2"
    assert blocks[0].number == "表 1-1"


def test_numbering_unknown_chapter_is_skipped():
    numbering = assign_numbers([_table("B1", "t1", "S99")])
    assert numbering.labels == {}
    assert numbering.notes


# ---------------------------------------------------------------------------
# 引用
# ---------------------------------------------------------------------------


def test_ref_segment_resolves_to_label(doc):
    doc2 = doc.model_copy(deep=True)
    para = next(b for b in doc2.blocks if b.type == "paragraph")
    para.segments = [
        Segment(t="text", v="见 "),
        Segment(t="ref", kind="figure", target="fig_s02"),
    ]
    source = emit_typst(doc2, draft=True, numbering=Numbering(labels=dict(doc2.numbering)))
    assert "图 2-1" in source


def test_dangling_ref_is_marked(doc):
    doc2 = doc.model_copy(deep=True)
    para = next(b for b in doc2.blocks if b.type == "paragraph")
    para.segments = [Segment(t="ref", kind="figure", target="fig_not_exist")]
    source = emit_typst(doc2, draft=True, numbering=Numbering(labels={}))
    assert "未解析" in source


# ---------------------------------------------------------------------------
# 表格归属与锚点账本（E14 / E10 的地基）
# ---------------------------------------------------------------------------


def test_tables_have_owner_claim(doc):
    tables = doc.tables()
    assert tables, "应至少生成 KPI 表"
    for table in tables:
        assert table.owner_claim_id, f"{table.table_id} 缺少 owner_claim_id（E14）"
        assert not table.writing_only


def test_value_refs_include_owned_table_refs(doc):
    refs = doc.value_refs("CLAIM-0001")
    # 段落里的 CHK 两个 + 该 claim 名下 KPI 表里的引用
    assert "CHK-002" in refs or any(r.startswith("CHK-002") for r in refs)
    assert len(refs) >= 2
    # 去重
    assert len(refs) == len(set(refs))


def test_figures_have_chart_id_and_src(doc):
    for fig in doc.figures():
        assert fig.chart_id and fig.src and fig.number


# ---------------------------------------------------------------------------
# 源码产出
# ---------------------------------------------------------------------------


def test_emit_source_has_no_placeholders(doc):
    source = emit_typst(doc, draft=True, numbering=Numbering(labels=dict(doc.numbering)))
    assert "{{" not in source and "}}" not in source


def test_emit_uses_value_calls_not_literals(doc):
    source = emit_typst(doc, draft=True, numbering=Numbering(labels=dict(doc.numbering)))
    assert "#mr(" in source or "#fact(" in source
    assert "#report-table(" in source
    assert "#report-figure(" in source


def test_emit_table_cells_use_mrnum_for_scenario(doc):
    source = emit_typst(doc, draft=True, numbering=Numbering(labels=dict(doc.numbering)))
    # 情景表数值列要求只出数字（单位在表头）
    assert "#mrnum(" in source


def test_segment_label_roundtrip():
    """v9-P2：数值片段的显示名要能被保存/读回（渲染与守卫不使用它）。"""
    seg = Segment(t="value", ns="mr", ref="CHK-002", field="coverage_ratio", label="覆盖率")
    block = Block(block_id="B1", type="paragraph", chapter_id="S01", segments=[seg])
    dumped = block.model_dump(mode="json")
    again = Block.model_validate(dumped)
    assert again.segments[0].label == "覆盖率"
    assert again.segments[0].ref == "CHK-002"
