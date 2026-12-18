"""规则引擎包：导入即注册所有规则（表驱动）。"""

from . import n0_rules, v01_v30, verify_rules  # noqa: F401
from .engine import RULES_VERSION, RuleResult, blocking, register, run_rules

__all__ = ["RULES_VERSION", "RuleResult", "blocking", "register", "run_rules"]
