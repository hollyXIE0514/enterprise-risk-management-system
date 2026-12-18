"""P4：上游包哈希绑定（E09）测试。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from deriv_report.rules.bundle import (
    StaleBundleError,
    load_seal_from_task,
    seal_bundle,
    verify_or_raise,
    verify_seal,
)

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


def test_seal_then_verify_passes():
    seal = seal_bundle(CASE, DERIV)
    assert seal.case_sha256 and seal.derivative_sha256
    assert verify_seal(seal.to_dict(), CASE, DERIV) == []


def test_changed_bundle_is_detected(tmp_path):
    seal = seal_bundle(CASE, DERIV).to_dict()
    copied = tmp_path / "case.json"
    shutil.copy2(CASE, copied)
    copied.write_text(copied.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    problems = verify_seal(seal, copied, DERIV)
    assert problems and "case" in problems[0]


def test_missing_seal_is_problem():
    problems = verify_seal(None, CASE, DERIV)
    assert problems and "封存" in problems[0]


def test_verify_or_raise(tmp_path):
    seal = seal_bundle(CASE, DERIV).to_dict()
    verify_or_raise(seal, CASE, DERIV)  # 不抛

    copied = tmp_path / "deriv.json"
    shutil.copy2(DERIV, copied)
    copied.write_text("{}", encoding="utf-8")
    with pytest.raises(StaleBundleError):
        verify_or_raise(seal, CASE, copied)


def test_load_seal_accepts_json_string():
    seal = seal_bundle(CASE, DERIV).to_dict()
    import json

    task_doc = {"bundle_seal": json.dumps(seal)}
    assert load_seal_from_task(task_doc) == seal
    assert load_seal_from_task({"bundle_seal": None}) is None
    assert load_seal_from_task(None) is None
