"""智能体工具契约：固定名称、输入输出、权限和副作用。

工具只返回结构化数据，不生成自然语言；写操作一律先落草稿，需人工复核。
"""

from __future__ import annotations

import sqlite3

from . import documents, service

READ_ROLES = None
WRITE_ROLES = {"accountant", "admin"}
APPROVE_ROLES = {"reviewer", "admin"}


def _alerts(conn, args, user):
    return service.bootstrap(conn)["alerts"]


def _audit_bundle(conn, args, user):
    data = service.bootstrap(conn)
    return {
        "meta": data["meta"],
        "relations": data["relations"],
        "disclosure": data["disclosure"],
        "logs": data["logs"],
    }


TOOLS = {
    "get_relation": {
        "title": "查询套期关系",
        "description": "按关系编号返回档案、估值、测试和凭证",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"id": "关系编号，例如 H-2026-031"},
        "output": "关系对象",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: service.get_relation(conn, args["id"]),
    },
    "generate_memo": {
        "title": "生成指定备忘录",
        "description": "按模板生成备忘录草稿，并校验文档金额与内核一致",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"id": "关系编号"},
        "output": "Markdown、结构化 JSON 与校验结果",
        "idempotent": True,
        "requires_review": True,
        "handler": lambda conn, args, user: documents.build_memo(conn, args["id"]),
    },
    "get_report": {
        "title": "查询计量报告",
        "description": "返回准则校验、有效性、计量、分录和勾稽结果",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"id": "关系编号"},
        "output": "报告对象",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: service.report(conn, args["id"]),
    },
    "diagnose_relation": {
        "title": "诊断套期关系",
        "description": "按规则输出异常原因、证据和建议动作",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"id": "关系编号"},
        "output": "诊断结果",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: service.diagnose_relation(conn, args["id"]),
    },
    "get_relation_memory": {
        "title": "查询关系记忆",
        "description": "返回版本、审批、测试、凭证数量和最近操作",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"id": "关系编号"},
        "output": "记忆对象",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: service.relation_memory(conn, args["id"]),
    },
    "list_alerts": {
        "title": "查询预警",
        "description": "返回当前预警清单",
        "method": "read",
        "roles": READ_ROLES,
        "input": {},
        "output": "预警数组",
        "idempotent": True,
        "requires_review": False,
        "handler": _alerts,
    },
    "get_data_quality": {
        "title": "查询数据质量",
        "description": "返回六项质量指标和异常清单",
        "method": "read",
        "roles": READ_ROLES,
        "input": {},
        "output": "质量报告",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: service.data_quality(conn),
    },
    "export_audit_package": {
        "title": "导出审计包",
        "description": "打包关系、披露和日志，用于审计检查",
        "method": "read",
        "roles": READ_ROLES,
        "input": {},
        "output": "审计包对象",
        "idempotent": True,
        "requires_review": False,
        "handler": _audit_bundle,
    },
    "run_effectiveness_test": {
        "title": "运行有效性测试",
        "description": "按当前估值跑一次有效性测试并落库",
        "method": "write",
        "roles": WRITE_ROLES,
        "input": {"id": "关系编号"},
        "output": "更新后的关系对象",
        "idempotent": False,
        "requires_review": True,
        "handler": lambda conn, args, user: service.run_test(conn, args["id"], actor=user["name"]),
    },
    "generate_entries": {
        "title": "生成会计凭证",
        "description": "按当前估值生成凭证草稿，重算自动升版本",
        "method": "write",
        "roles": WRITE_ROLES,
        "input": {"id": "关系编号"},
        "output": "更新后的关系对象",
        "idempotent": False,
        "requires_review": True,
        "handler": lambda conn, args, user: service.generate_entries(conn, args["id"], user),
    },
    "price_option": {
        "title": "期权估值与 Greeks",
        "description": "按 Black-Scholes 计算欧式期权价格、内在价值、时间价值和 Greeks",
        "method": "read",
        "roles": READ_ROLES,
        "input": {"option_type": "call/put", "spot": "标的现价", "strike": "执行价",
                  "years": "剩余年限", "rate": "无风险利率", "volatility": "波动率"},
        "output": "期权价格、内在价值、时间价值、Delta/Gamma/Vega/Theta/Rho",
        "idempotent": True,
        "requires_review": False,
        "handler": lambda conn, args, user: __import__("engine.options", fromlist=["price_option"]).price_option(
            args.get("option_type", "call"), float(args["spot"]), float(args["strike"]),
            float(args["years"]), float(args["rate"]), float(args["volatility"]),
            args.get("position", "long")),
    },
    "revalue": {
        "title": "按市场数据重估",
        "description": "用当前行情重算工具和项目的公允价值变动",
        "method": "write",
        "roles": WRITE_ROLES,
        "input": {"id": "关系编号"},
        "output": "更新后的关系对象",
        "idempotent": False,
        "requires_review": True,
        "handler": lambda conn, args, user: service.revalue(conn, args["id"], user),
    },
}


def list_tools() -> list[dict]:
    return [
        {
            "name": name,
            "title": spec["title"],
            "description": spec["description"],
            "method": spec["method"],
            "roles": sorted(spec["roles"]) if spec["roles"] else ["auditor", "accountant", "reviewer", "admin"],
            "input": spec["input"],
            "output": spec["output"],
            "idempotent": spec["idempotent"],
            "requiresReview": spec["requires_review"],
        }
        for name, spec in TOOLS.items()
    ]


def execute(conn: sqlite3.Connection, name: str, args: dict, user: dict) -> dict:
    spec = TOOLS.get(name)
    if spec is None:
        raise ValueError(f"未知工具：{name}")
    if spec["roles"] and user["role"] not in spec["roles"]:
        raise PermissionError("当前角色无权调用该工具")

    required = [key for key in spec["input"] if key not in (args or {})]
    if required:
        raise ValueError("缺少参数：" + "、".join(required))

    result = spec["handler"](conn, args or {}, user)
    return {
        "tool": name,
        "result": result,
        "reviewRequired": spec["requires_review"],
        "idempotent": spec["idempotent"],
    }
