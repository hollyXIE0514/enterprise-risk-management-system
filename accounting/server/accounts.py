"""读取科目映射配置。配置缺失或损坏时回退到内置名称。"""

from __future__ import annotations

import json
from pathlib import Path

from engine.accounts import AccountMap, DEFAULT_ACCOUNTS

CONFIG = Path(__file__).resolve().parent / "account_mapping.json"


def load_accounts(path: Path | str | None = None) -> AccountMap:
    target = Path(path) if path else CONFIG
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return DEFAULT_ACCOUNTS
    return AccountMap.from_dict(data)
