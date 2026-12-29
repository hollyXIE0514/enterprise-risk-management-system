"""render/placeholders.py：六命名空间占位符解析（v4.0 §2.5）。

{{mr:REF_ID.field}}  模型运行数值（CALC-/SCN-/CHK-）
{{case:CASE_ID.field}} 案例字段
{{snap:SNAP_ID.field}} 市场快照字段
{{fact:FACT_ID}}     企业事实（数值 + 期间）
{{static:CONSTANT}}  静态常量
{{ctx:EV-xxx.field}} 证据元数据（白名单，禁数值）

fail-closed：路径未命中 / 越权 → 抛异常，不静默跳过。
"""

from __future__ import annotations

import re
from typing import Any

from ..contracts.logical import LogicalView, ValueWithMeta
from .formatter import format_numeric

_PLACEHOLDER = re.compile(r"\{\{(mr|case|snap|fact|static|ctx):([^}]+)\}\}")

# 宽松匹配：容忍 LLM 的单花括号 / 点分隔等写法，统一规范化
_PLACEHOLDER_LOOSE = re.compile(r"\{+(mr|case|snap|fact|static|ctx)[.:]([^{}]+)\}+")


def normalize_placeholders(text: str) -> str:
    """把 LLM 松散占位符统一为 {{ns:ref}}：{mr.X.Y} / {mr:X:Y} → {{mr:X.Y}}。"""

    def _repl(m):
        ref = m.group(2).replace(":", ".")  # ref 内部的冒号/点统一为点
        return f"{{{{{m.group(1)}:{ref}}}}}"

    return _PLACEHOLDER_LOOSE.sub(_repl, text)

# {{ctx:}} 元数据白名单（v4.0 §2.5，禁止任何数值字段）
_CTX_WHITELIST = {"title", "publisher", "published_at", "excerpt"}


class PlaceholderError(ValueError):
    """占位符路径未命中 / 越权。"""


class PlaceholderResolver:
    """从 LogicalView 构建各命名空间查找表并解析。"""

    def __init__(self, view: LogicalView, constants: dict[str, Any] | None = None):
        self.view = view
        self.constants = constants or {}

        # mr: run_id → {field: ValueWithMeta}
        self.mr: dict[str, dict[str, ValueWithMeta]] = {}
        pr = view.pricing_result
        if pr.run_id:
            self.mr[pr.run_id] = pr.numeric_fields
        for sc in view.scenarios:
            self.mr[sc.run_id] = sc.numeric_fields
        if view.coverage_check.run_id:
            self.mr[view.coverage_check.run_id] = {
                k: v
                for k, v in {
                    "coverage_ratio": view.coverage_check.coverage_ratio,
                    "uncovered_quantity": view.coverage_check.uncovered_quantity,
                }.items()
                if v is not None
            }
        # 精炼版模板原指标（月采购敞口 / 净权利金 / 月度管理成本 / 有效成本带等）
        # 由确定性派生层统一注入；详细版不引用该命名空间，行为不变。
        from ..lite_metrics import LITE_RUN_ID, build_lite_numeric

        lite_fields = build_lite_numeric(view)
        if lite_fields:
            self.mr[LITE_RUN_ID] = lite_fields

        # case: case_id → CaseRecord
        self.cases = {c.case_id: c for c in view.case_records}

        # snap: snapshot_id → MarketSnapshot
        self.snap = {view.market_snapshot.snapshot_id: view.market_snapshot}

        # fact: fact_id → CompanyFact
        self.facts = {f.fact_id: f for f in view.company_facts if f.fact_id}

        # ctx: evidence_id → EvidenceItem（合并宏观/产业与企业）
        self.ctx = {e.ref_id: e for e in view.evidence_index.company_refs + view.evidence_index.context_refs}

    def resolve(self, text: str) -> str:
        text = normalize_placeholders(text)
        return _PLACEHOLDER.sub(self._repl, text)

    def _repl(self, m: re.Match) -> str:
        ns, ref = m.group(1), m.group(2)
        if ns == "mr":
            return self._resolve_mr(ref)
        if ns == "case":
            return self._resolve_case(ref)
        if ns == "snap":
            return self._resolve_snap(ref)
        if ns == "fact":
            return self._resolve_fact(ref)
        if ns == "static":
            if ref not in self.constants:
                raise PlaceholderError(f"static 常量未定义: {ref}")
            return str(self.constants[ref])
        if ns == "ctx":
            return self._resolve_ctx(ref)
        raise PlaceholderError(f"未知命名空间: {ns}")

    def _resolve_mr(self, ref: str) -> str:
        run_id, _, field = ref.partition(".")
        fields = self.mr.get(run_id)
        if not fields or field not in fields:
            raise PlaceholderError(f"mr 路径未命中: {ref}")
        return format_numeric(fields[field])

    def _resolve_case(self, ref: str) -> str:
        case_id, _, field = ref.partition(".")
        record = self.cases.get(case_id)
        if record is None:
            raise PlaceholderError(f"case 未命中: {case_id}")
        if not field:
            # 无字段时返回案例名称
            return record.event_name or case_id
        val = getattr(record, field, None)
        if isinstance(val, ValueWithMeta):
            return format_numeric(val)
        if val is None:
            raise PlaceholderError(f"case 字段未命中: {ref}")
        return str(val)

    def _resolve_snap(self, ref: str) -> str:
        snap_id, _, field = ref.partition(".")
        snap = self.snap.get(snap_id)
        if snap is None:
            raise PlaceholderError(f"snap 未命中: {snap_id}")
        val = getattr(snap, field, None)
        if isinstance(val, ValueWithMeta):
            return format_numeric(val)
        if val is None:
            raise PlaceholderError(f"snap 字段未命中: {ref}")
        return str(val)

    def _resolve_fact(self, ref: str) -> str:
        fact = self.facts.get(ref)
        if fact is None:
            raise PlaceholderError(f"fact 未命中: {ref}")
        return format_numeric(fact.value)

    def _resolve_ctx(self, ref: str) -> str:
        ev_id, _, field = ref.partition(".")
        if not field:
            field = "title"  # 无字段时默认标题
        if field not in _CTX_WHITELIST:
            raise PlaceholderError(f"ctx 越权（禁数值字段）: {ref}")
        item = self.ctx.get(ev_id)
        if item is None:
            raise PlaceholderError(f"ctx 未命中: {ev_id}")
        val = getattr(item, field, None)
        if val is None:
            raise PlaceholderError(f"ctx 字段未命中: {ref}")
        return str(val)
