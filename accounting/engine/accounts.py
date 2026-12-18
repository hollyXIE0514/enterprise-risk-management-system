"""科目映射：把会计分录用到的科目从代码里解耦出来。

键是固定角色，值是可配置的科目编码与名称。编码暂时留空，实施时按客户
会计科目表填入，不影响分录生成。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Account:
    code: str
    name: str


ROLES = (
    "derivative",
    "oci_cash_flow",
    "oci_cost",
    "oci_ni",
    "pl_ineffective",
    "pl_net",
    "pl_fv",
    "inventory",
    "pl_reclass",
)

DEFAULT_NAMES = {
    "derivative": "衍生金融工具",
    "oci_cash_flow": "其他综合收益——现金流量套期储备",
    "oci_cost": "其他综合收益——套期成本",
    "oci_ni": "其他综合收益——外币报表折算差额",
    "pl_ineffective": "投资收益——套期无效部分",
    "pl_net": "套期损益",
    "pl_fv": "公允价值变动损益",
    "inventory": "存货",
    "pl_reclass": "当期损益——套期储备结转",
}


class AccountMap:
    """角色到科目的映射，缺省时回退到内置名称。"""

    def __init__(self, accounts: dict[str, Account] | None = None):
        self._accounts = dict(accounts or {})

    def __getitem__(self, role: str) -> Account:
        if role not in DEFAULT_NAMES:
            raise KeyError(f"未知科目角色: {role}")
        return self._accounts.get(role) or Account("", DEFAULT_NAMES[role])

    def name(self, role: str) -> str:
        return self[role].name

    def code(self, role: str) -> str:
        return self[role].code

    def to_dict(self) -> dict:
        return {role: {"code": self[role].code, "name": self[role].name} for role in ROLES}

    @classmethod
    def from_dict(cls, data: dict | None) -> "AccountMap":
        accounts: dict[str, Account] = {}
        for role, raw in (data or {}).items():
            if role not in DEFAULT_NAMES:
                continue
            if isinstance(raw, str):
                accounts[role] = Account("", raw)
            elif isinstance(raw, dict):
                accounts[role] = Account(str(raw.get("code") or ""), str(raw.get("name") or DEFAULT_NAMES[role]))
        return cls(accounts)


DEFAULT_ACCOUNTS = AccountMap()
