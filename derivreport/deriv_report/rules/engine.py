"""rules/engine.py：表驱动规则引擎（v4.0 §7.6）。

每条规则一个纯函数：(ctx) -> RuleResult；注册表声明式；rules_version 进版本四元组。
ctx 约定：{"view": LogicalView, "case_bundle": dict, "derivative_bundle": dict}。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..contracts.logical import Severity

RULES_VERSION = "1.0.0"


@dataclass
class RuleResult:
    rule_id: str
    severity: Severity
    passed: bool
    message: str = ""
    path: str = ""
    expected: Any = None
    actual: Any = None


RuleFn = Callable[[dict], RuleResult]

_REGISTRY: dict[str, RuleFn] = {}


def register(rule_id: str):
    def deco(fn: RuleFn) -> RuleFn:
        _REGISTRY[rule_id] = fn
        return fn

    return deco


def run_rules(ctx: dict, rule_ids: list[str] | None = None) -> list[RuleResult]:
    """按注册表顺序跑规则；rule_ids 为空则跑全部已注册规则。"""
    ids = rule_ids if rule_ids is not None else list(_REGISTRY.keys())
    return [_REGISTRY[rid](ctx) for rid in ids if rid in _REGISTRY]


def blocking(results: list[RuleResult]) -> list[RuleResult]:
    """过滤出 BLOCKING 且未通过的规则。"""
    return [r for r in results if not r.passed and r.severity == Severity.BLOCKING]
