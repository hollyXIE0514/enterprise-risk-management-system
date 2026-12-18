# src/tests/conftest.py
from pathlib import Path

import pytest

from src.lib.data_store import PROJECT_ROOT, load_all

# data/ 六表不进 Git（团队提供，见 CLAUDE.md）：全新 clone 缺数据时 skip
# 而非报错，消息给可行动指引（终审 2026-12-03 修 4）
_DATA_FILE = PROJECT_ROOT / "data" / "companies.json"


@pytest.fixture(scope="session")
def store():
    if not _DATA_FILE.exists():
        pytest.skip("data/ 数据文件缺失（六个数据表 .json 不进 Git，由团队提供）："
                    "恢复 riskcase-app/data/*.json 后重跑（数据规范见 CLAUDE.md）")
    return load_all("data")
