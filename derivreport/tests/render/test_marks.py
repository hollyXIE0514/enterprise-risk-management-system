"""行内样式（加粗/斜体）渲染：Typst / HTML / 编辑视图三处必须一致（v9-P0）。"""

from __future__ import annotations

from deriv_report.contracts.doc_model import Segment
from deriv_report.render.edit_view import _segment_html
from deriv_report.render.html import _segments_html
from deriv_report.render.numbering import Numbering
from deriv_report.render.typst_emit import emit_segment

NUMBERING = Numbering({})


def _seg(text: str, *, bold: bool = False, italic: bool = False) -> Segment:
    marks = [{"bold": bold, "italic": italic}] if (bold or italic) else []
    return Segment(t="text", v=text, marks=marks)


def test_typst_wraps_marks():
    assert "#strong[加粗]" in emit_segment(_seg("加粗", bold=True), NUMBERING)
    assert "#emph[斜体]" in emit_segment(_seg("斜体", italic=True), NUMBERING)
    both = emit_segment(_seg("两者", bold=True, italic=True), NUMBERING)
    assert "#strong[#emph[两者]]" in both


def test_typst_plain_text_untouched():
    out = emit_segment(_seg("普通文本"), NUMBERING)
    assert "#strong" not in out and "#emph" not in out
    assert "普通文本" in out


def test_html_wraps_marks():
    segs = [_seg("加粗", bold=True), _seg("斜体", italic=True)]
    out = _segments_html(segs, {}, NUMBERING)
    assert "<strong>加粗</strong>" in out
    assert "<em>斜体</em>" in out


def test_edit_view_wraps_marks():
    assert "<strong>加粗</strong>" in _segment_html(_seg("加粗", bold=True), {}, NUMBERING)
    assert "<em>斜体</em>" in _segment_html(_seg("斜体", italic=True), {}, NUMBERING)
