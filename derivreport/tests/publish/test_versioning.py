"""版本规则与幂等（v8-B）。"""

from __future__ import annotations

from deriv_report.publish.versioning import (
    content_signature,
    next_version,
    parse_version,
    structure_signature,
)


def test_first_publish_is_1_0_0():
    assert next_version([]) == "1.0.0"


def test_content_change_bumps_minor():
    assert next_version(["1.0.0"]) == "1.1.0"
    assert next_version(["1.0.0", "1.1.0"]) == "1.2.0"


def test_structure_change_bumps_major():
    assert next_version(["1.2.0"], structure_changed=True) == "2.0.0"
    assert next_version(["2.0.0"], structure_changed=True) == "3.0.0"


def test_parse_handles_garbage():
    assert parse_version("") == (1, 0, 0)
    assert parse_version("abc") == (1, 0, 0)
    assert parse_version("2.3.4") == (2, 3, 4)


def test_structure_signature_detects_chapter_change():
    doc_a = {
        "blocks": [
            {"type": "chapter", "chapter_id": "S01"},
            {"type": "paragraph", "chapter_id": "S01"},
            {"type": "chapter", "chapter_id": "S02"},
        ]
    }
    doc_b = {
        "blocks": [
            {"type": "chapter", "chapter_id": "S01"},
            {"type": "paragraph", "chapter_id": "S01"},
            {"type": "paragraph", "chapter_id": "S01"},
            {"type": "chapter", "chapter_id": "S02"},
        ]
    }
    assert structure_signature(doc_a) != structure_signature(doc_b)


def test_content_signature_is_stable_and_data_sensitive():
    doc = {"blocks": [{"type": "chapter", "chapter_id": "S01"}]}
    a = content_signature(doc, {"model": {"R": {"price": {"display": "1"}}}})
    b = content_signature(doc, {"model": {"R": {"price": {"display": "1"}}}})
    c = content_signature(doc, {"model": {"R": {"price": {"display": "2"}}}})
    assert a == b
    assert a != c
