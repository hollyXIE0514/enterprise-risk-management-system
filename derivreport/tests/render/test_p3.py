"""P3：编辑视图 + 块→页码映射测试。"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.render import typst as T
from deriv_report.render.edit_view import render_edit_html
from deriv_report.render.page_map import build_page_map, missing_blocks, write_page_map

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
            "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}，未覆盖 {{mr:CHK-002.uncovered_quantity}}。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": [],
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
def typst_ready():
    try:
        T.resolve_typst_bin()
    except FileNotFoundError:
        pytest.skip("未安装 typst，跳过编译类测试")


@pytest.fixture(scope="module")
def rendered(view, claims, typst_ready, tmp_path_factory):
    out = tmp_path_factory.mktemp("p3out")
    return T.render_report(
        view, claims, task_id=f"T-P3-{uuid4().hex[:6]}", out_dir=out, draft=True
    )


# ---------------------------------------------------------------------------
# 页码映射
# ---------------------------------------------------------------------------


def test_page_map_covers_every_block(rendered):
    result = build_page_map(rendered.workdir)
    assert result.ok, result.log

    block_ids = [b.block_id for b in rendered.doc.blocks]
    assert block_ids, "文档模型不应为空"
    assert missing_blocks(block_ids, result.pages) == []


def test_page_map_is_monotonic(rendered):
    result = build_page_map(rendered.workdir)
    assert result.ok, result.log
    pages = [result.pages[b.block_id] for b in rendered.doc.blocks if b.block_id in result.pages]
    assert pages == sorted(pages), "块顺序与页码必须同向递增"


def test_page_map_is_fast(rendered):
    result = build_page_map(rendered.workdir)
    assert result.ok
    assert result.elapsed_ms < 5_000, "单次查询应在数秒内"


def test_page_map_written_to_json(rendered, tmp_path):
    result = build_page_map(rendered.workdir)
    path = write_page_map(rendered.workdir, result)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["pages"]


def test_page_map_handles_missing_file(tmp_path):
    result = build_page_map(tmp_path)
    assert result.ok is False
    assert result.log


# ---------------------------------------------------------------------------
# 编辑视图
# ---------------------------------------------------------------------------


def test_edit_view_marks_every_block(rendered):
    html = render_edit_html(rendered.doc, rendered.data, pages={})
    for block in rendered.doc.blocks:
        assert f'data-block-id="{block.block_id}"' in html


def test_edit_view_renders_chips_with_refs(rendered):
    html = render_edit_html(rendered.doc, rendered.data)
    assert 'class="chip"' in html
    assert 'data-ref="mr:' in html
    # chip 带锁标识语义（不可编辑）
    assert "数值受治理" in html


def test_edit_view_has_tables_and_figures(rendered):
    html = render_edit_html(rendered.doc, rendered.data)
    assert '<table class="three-line">' in html
    assert 'class="chapter"' in html
    assert "assets/fig_s02.svg" in html


def test_edit_view_watermark_toggles(rendered):
    draft_html = render_edit_html(rendered.doc, rendered.data, draft=True)
    final_html = render_edit_html(rendered.doc, rendered.data, draft=False)
    assert '<div class="watermark">' in draft_html
    assert '<div class="watermark">' not in final_html


def test_edit_view_uses_page_numbers_when_available(rendered):
    result = build_page_map(rendered.workdir)
    assert result.ok
    html = render_edit_html(rendered.doc, rendered.data, pages=result.pages)
    assert 'data-page="' in html


# ---------------------------------------------------------------------------
# N7a 端到端：三件产物齐备
# ---------------------------------------------------------------------------


def test_n7a_produces_pdf_html_and_page_map(view, claims, typst_ready):
    from deriv_report.graph.nodes.n7a_typeset import n7a_typeset

    task_id = f"T-P3N7A-{uuid4().hex[:6]}"
    patch = n7a_typeset(
        {"task_id": task_id, "logical_view": view.model_dump_json(), "claims": claims}
    )
    artifacts = patch["draft_artifacts"]
    assert Path(artifacts["edit_view"]).exists()
    assert Path(artifacts["page_map"]).exists()
    assert patch["page_map"], "应返回块→页码映射"
    assert "page_map:" in " ".join(patch["compile_log"])
