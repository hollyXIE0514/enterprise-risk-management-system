# src/tests/test_data_store.py
"""data_store 装载行为（终审收尾修复轮 修 1）：路径锚定与空库 fail-loud。

数据内容的自洽性见 test_data_consistency.py；本文件只钉装载器自身行为。
"""
import pytest

from src.lib.data_store import load_all


def test_relative_data_dir_anchored_to_project_root(store, monkeypatch, tmp_path):
    # 相对 data_dir 锚定 riskcase-app/ 解析：CWD 漂移不再静默读空库（修 1）
    monkeypatch.chdir(tmp_path)
    assert load_all("data")["companies"] == store["companies"]


def test_empty_library_fails_loud(tmp_path):
    # 空库 fail-loud：companies 为空即报错并给可行动信息，
    # 不静默产出"匹配 0 家"报告（修 1）
    with pytest.raises(RuntimeError, match="案例库为空"):
        load_all(str(tmp_path))
