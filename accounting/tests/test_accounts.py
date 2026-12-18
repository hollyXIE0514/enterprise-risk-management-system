"""科目映射测试：默认值、自定义编码、配置加载与回退。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import AccountMap, DEFAULT_ACCOUNTS, build, measure  # noqa: E402
from engine.models import Case, JournalLine  # noqa: E402
from server.accounts import load_accounts  # noqa: E402

CASES = ROOT / "cases"


def load_case(name: str) -> Case:
    raw = json.loads((CASES / name).read_text(encoding="utf-8"), parse_float=Decimal, parse_int=Decimal)
    return Case.from_dict(raw)


class MappingTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(DEFAULT_ACCOUNTS.name("derivative"), "衍生金融工具")
        self.assertEqual(DEFAULT_ACCOUNTS.code("derivative"), "")

    def test_custom_mapping_changes_entries(self):
        case = load_case("case_cf_export.json")
        m = measure(case.relation, case.valuation)
        accounts = AccountMap.from_dict({
            "derivative": {"code": "1101.01", "name": "衍生金融资产"},
            "oci_cash_flow": {"code": "4001.02", "name": "其他综合收益—现金流量套期"},
            "pl_ineffective": {"code": "6111.03", "name": "投资收益—套期损益"},
        })
        entries = build(case.relation, m, case.valuation.as_of, accounts=accounts)
        lines = entries[0].lines
        self.assertTrue(any(line.code == "1101.01" and line.account == "衍生金融资产" for line in lines))
        self.assertTrue(any(line.code == "4001.02" for line in lines))
        self.assertTrue(entries[0].balanced)

    def test_string_value_supported(self):
        accounts = AccountMap.from_dict({"inventory": "原材料"})
        self.assertEqual(accounts.name("inventory"), "原材料")
        self.assertEqual(accounts.code("inventory"), "")

    def test_unknown_role_ignored(self):
        accounts = AccountMap.from_dict({"nope": {"code": "9", "name": "X"}})
        self.assertEqual(accounts.name("derivative"), "衍生金融工具")

    def test_loader_reads_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump({"derivative": {"code": "1101", "name": "衍生工具"}}, fh)
            path = fh.name
        try:
            accounts = load_accounts(path)
            self.assertEqual(accounts.code("derivative"), "1101")
            self.assertEqual(accounts.name("derivative"), "衍生工具")
        finally:
            Path(path).unlink()

    def test_loader_falls_back(self):
        accounts = load_accounts("/nonexistent/account_mapping.json")
        self.assertEqual(accounts.name("derivative"), "衍生金融工具")


if __name__ == "__main__":
    unittest.main()
