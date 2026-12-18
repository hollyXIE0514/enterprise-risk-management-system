"""DerivReport 逻辑视图契约（provisional v0.1）。

本文件定义上游 v3.0 物理包经适配器（adapters/upstream_v3.py）转换后的
**内部逻辑视图**。图节点代码只认本视图，不感知上游物理字段链。

口径来源（权威顺序见 v4.0 §2.1）：
  1. D 的 M1 契约（bundle_id/outcome/gap_code/结构化记录/direction_code/market_as_of）
  2. 《DerivReport 上游数据清单 v3.0》
  3. 《风险诊断到敞口分析·职责调整 2026-11-08》

⚠️ provisional 项：本文标记 PROVISIONAL 的枚举/字段，是 D 正式契约到位前的
过渡取值，正式对齐后由 adapter 吸收差异；差异留痕见 result.py 的 contract_ext。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Optional

from pydantic import BaseModel, Field

# ============================================================================
# 一、冻结枚举（跨包/核验/状态机共用）
# ============================================================================


class DirectionCode(StrEnum):
    """敞口方向（v4.0 §2.4）。PROVISIONAL：INVENTORY_DOWN 归类待 D 确认（T2）。"""

    INPUT_COST = "INPUT_COST"          # 来自 COST_UP / COST_DOWN
    OUTPUT_REVENUE = "OUTPUT_REVENUE"  # 来自 REVENUE_UP / REVENUE_DOWN / INVENTORY_DOWN(T2)


class FactorLayer(StrEnum):
    """因子层级，决定能否作为企业主张的唯一锚点（v4.0 §2.4/§8.2）。"""

    MACRO = "MACRO"
    INDUSTRY = "INDUSTRY"
    COMPANY = "COMPANY"


class Outcome(StrEnum):
    """上游/下游 outcome 5 值（v4.0 §2.6，提案 E）。PROVISIONAL：CONTRACT_VIOLATION 待 D 增列(T1)。"""

    SUCCESS = "SUCCESS"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    SOURCE_PERMISSION_UNKNOWN = "SOURCE_PERMISSION_UNKNOWN"
    IDENTITY_AMBIGUOUS = "IDENTITY_AMBIGUOUS"
    CONTRACT_VIOLATION = "CONTRACT_VIOLATION"


class GapCode(StrEnum):
    """受控 gap_code 9 值（v4.0 §2.6）。"""

    DATA_GAP = "DATA_GAP"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    IDENTITY_AMBIGUOUS = "IDENTITY_AMBIGUOUS"
    STALE_GENERATION = "STALE_GENERATION"
    SUBJECT_MISMATCH = "SUBJECT_MISMATCH"
    UNDERLYING_MISMATCH = "UNDERLYING_MISMATCH"
    DIRECTION_CONFLICT = "DIRECTION_CONFLICT"
    SCENARIO_NOT_COMPUTABLE = "SCENARIO_NOT_COMPUTABLE"
    DISCLOSURE_MISSING = "DISCLOSURE_MISSING"


class SourceType(StrEnum):
    """数值来源类型（v3.0 五项治理字段之一，adapter 原样保留）。"""

    PUBLIC_SOURCE = "PUBLIC_SOURCE"        # 公开来源（公告/报道/交易所）
    DEMO_ASSUMPTION = "DEMO_ASSUMPTION"    # 假设口径（必带 assumption_note）
    CALCULATION = "CALCULATION"            # 上游计算派生（CALC-/SCN-/CHK-）


class AnchorType(StrEnum):
    """主张锚点类型，与六命名空间一一对应（v4.0 §8.4）。"""

    FACT = "FACT"
    MODEL_RUN = "MODEL_RUN"
    CASE = "CASE"
    SNAPSHOT = "SNAPSHOT"
    CONTEXT = "CONTEXT"
    STATIC = "STATIC"


class ClaimType(StrEnum):
    """研究主张五类（v4.0 §9.1）。"""

    FACT = "FACT"
    MODEL_RESULT = "MODEL_RESULT"
    MODEL_INTERPRETATION = "MODEL_INTERPRETATION"
    CASE_CONCLUSION = "CASE_CONCLUSION"
    DISCLAIMER = "DISCLAIMER"


class ChapterStatus(StrEnum):
    """章节状态语义（v4.0 §8.1）。"""

    CONTENT = "CONTENT"
    GAP = "GAP"


class Severity(StrEnum):
    """核验失败分级（v4.0 §5.4）。"""

    BLOCKING = "BLOCKING"
    REMOVABLE = "REMOVABLE"
    RETRYABLE = "RETRYABLE"


# ============================================================================
# 二、数值治理核心
# ============================================================================


class ValueWithMeta(BaseModel):
    """NumericValue：v3.0 硬约束 #1/#2 —— 禁裸数字，五项治理字段必填。"""

    value: Decimal
    unit: str
    display_unit: str
    display_precision: int
    source_type: SourceType
    source_ref: str  # REF_ID / 字段路径 / fact_id
    as_of: Optional[str] = None            # 数据时点（V39 行情基准日）
    assumption_note: Optional[str] = None  # DEMO_ASSUMPTION 必带（v3.0 约束 #9）


# ============================================================================
# 三、逻辑视图子对象（字段级精确清单以数据清单 v3.0 §5/§6 为准）
# ============================================================================


class CompanyProfile(BaseModel):
    """企业画像（上游 profile）。"""

    company_id: str
    company_name: str
    name_short: Optional[str] = None
    industry: Optional[str] = None
    scale_tier: Optional[str] = None
    listing_code: Optional[str] = None
    region: Optional[str] = None
    sub_industry: Optional[str] = None
    chain_position: Optional[str] = None
    main_product: Optional[str] = None
    key_raw_material: Optional[str] = None
    major_customers: Optional[str] = None
    capacity_note: Optional[str] = None
    financial_features: dict[str, ValueWithMeta] = Field(default_factory=dict)
    # 自由文本画像：不可信素材，不入锚点（v4.0 §2.4）
    profile_narrative: Optional[str] = None


class CompanyFact(BaseModel):
    """企业事实（上游 facts[]，metric → field）。"""

    fact_id: str = ""
    field: str
    value: ValueWithMeta
    period: Optional[str] = None


class RiskFactor(BaseModel):
    """风险因子（上游 risk_paths[].factors[]）。"""

    name: str
    layer: FactorLayer
    mechanism: Optional[str] = None  # 仅作定性说明，禁数值
    evidence_ref: Optional[str] = None


class RiskPath(BaseModel):
    """风险传导路径（上游 risk_paths）。"""

    path_id: str
    exposure_direction: DirectionCode
    factors: list[RiskFactor] = Field(default_factory=list)
    # 敞口量 / 采购量（V41 覆盖率分母唯一 = external_purchase_quantity）
    exposure_quantity: Optional[ValueWithMeta] = None
    external_purchase_quantity: Optional[ValueWithMeta] = None
    hedge_quantity: Optional[ValueWithMeta] = None
    hedge_horizon_months: Optional[int] = None
    coverage_period_months: Optional[int] = None
    # 锁价拆分四字段（提案 A，PROVISIONAL：T3 待三方确认，缺失不得默认 0）
    locked_quantity: Optional[ValueWithMeta] = None
    open_quantity: Optional[ValueWithMeta] = None
    hedge_existing: Optional[ValueWithMeta] = None
    inventory_quantity: Optional[ValueWithMeta] = None
    quant_features: dict[str, Any] = Field(default_factory=dict)


class CaseRecord(BaseModel):
    """可比案例（上游 top_cases，28 字段直映）。"""

    case_id: str
    event_name: Optional[str] = None
    industry: Optional[str] = None
    risk_type: Optional[str] = None
    applicable_risk_types: list[str] = Field(default_factory=list)
    shock_magnitude: Optional[ValueWithMeta] = None
    shock_direction: Optional[str] = None
    outcome: Optional[str] = None
    evidence_ref: Optional[str] = None


class Transferability(BaseModel):
    """迁移性（1:1 挂 case_id，v3.0 硬约束 #8）。"""

    case_id: str
    level: Optional[str] = None
    similarities: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    non_transferable: list[str] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    """证据条目（上游 evidence_registry）。"""

    ref_id: str
    title: Optional[str] = None
    publisher: Optional[str] = None
    published_at: Optional[str] = None
    excerpt: Optional[str] = None  # untrusted，只进 user message 数据区


class EvidenceIndex(BaseModel):
    """证据索引：宏观/产业引用与企证据分列（v4.0 §2.4）。"""

    context_refs: list[EvidenceItem] = Field(default_factory=list)  # 宏观/产业
    company_refs: list[EvidenceItem] = Field(default_factory=list)  # 企业


class DemandNeed(BaseModel):
    """需求条目（上游 demand_profile.needs[]）。"""

    layer: Optional[str] = None  # COST_CONTROL / SUPPLY_SECURITY / STRATEGIC_HEDGE
    need_statement: str = ""
    priority: Optional[int] = None
    linked_risk_ids: list[str] = Field(default_factory=list)


class DemandProfile(BaseModel):
    """需求画像（上游 demand_profile，3 条 needs）。"""

    needs: list[DemandNeed] = Field(default_factory=list)


class ContractLeg(BaseModel):
    """合约腿（上游 instrument.legs[]）。"""

    side: Optional[str] = None  # BUY / SELL
    option_type: Optional[str] = None
    exercise_style: Optional[str] = None
    settlement_type: Optional[str] = None
    strike: Optional[ValueWithMeta] = None
    premium_per_unit: Optional[ValueWithMeta] = None
    notional: Optional[ValueWithMeta] = None
    greeks: dict[str, ValueWithMeta] = Field(default_factory=dict)


class ContractTerms(BaseModel):
    """合约条款（上游 instrument）。"""

    instrument_id: str
    underlying: Optional[str] = None
    instrument_type: Optional[str] = None  # COLLAR / VANILLA_CALL / VANILLA_PUT / SPREAD ...
    exercise_style: Optional[str] = None  # EUROPEAN / AMERICAN
    settlement_type: Optional[str] = None  # CASH / PHYSICAL
    notional_quantity: Optional[ValueWithMeta] = None
    payoff_direction: Optional[str] = None  # PAY_ON_UP / PAY_ON_DOWN（V37）
    expiration_date: Optional[str] = None  # 到期日（V03/V04）
    tenor_years: Optional[ValueWithMeta] = None  # 期限（V03）
    legs: list[ContractLeg] = Field(default_factory=list)


class PricePoint(BaseModel):
    """价格序列点。"""

    as_of: date
    value: Decimal


class MarketSnapshot(BaseModel):
    """市场快照（上游 market_snapshot）。"""

    snapshot_id: str
    as_of: date
    price_series: list[PricePoint] = Field(default_factory=list)  # 21–60 月点
    price_stats: dict[str, ValueWithMeta] = Field(default_factory=dict)
    implied_volatility: Optional[ValueWithMeta] = None  # 过渡期可缺失
    # v3.1 增补：S08 需要现货/期货/HV 三项锚点（旧包缺失时为空，不阻断）
    spot_price: Optional[ValueWithMeta] = None
    futures_price: Optional[ValueWithMeta] = None
    historical_volatility: Optional[ValueWithMeta] = None


class PricingResult(BaseModel):
    """定价结果（上游 model_runs[CALC-]，21 numeric_fields）。"""

    run_id: str
    market_as_of: date  # 必填，与 snapshot.as_of 同值（V39）
    numeric_fields: dict[str, ValueWithMeta] = Field(default_factory=dict)
    parameters: dict[str, Any] = Field(default_factory=dict)  # 模型输入参数（F/K/T/r/sigma，原始值）


class Scenario(BaseModel):
    """情景（上游 model_runs[SCN-]）。"""

    run_id: str
    scenario_status: str  # PROVISIONAL：枚举待 C 确认(T4)；仅 COMPUTABLE 可挂数值(V34)
    scenario_type: Optional[str] = None  # OPTIMISTIC / NEUTRAL / PESSIMISTIC（V07/V08）
    conditional_label: Optional[str] = None  # 条件性情景标注（提案 B）
    numeric_fields: dict[str, ValueWithMeta] = Field(default_factory=dict)


class DirectionCheck(BaseModel):
    """方向校验（上游 model_runs[CHK-]）。"""

    run_id: str
    direction_code: DirectionCode
    payoff_direction: Optional[str] = None
    checks: dict[str, Any] = Field(default_factory=dict)


class CoverageCheck(BaseModel):
    """覆盖率/未覆盖量（上游 model_runs[CHK-]，报告侧不自算）。"""

    run_id: str
    coverage_ratio: Optional[ValueWithMeta] = None  # 分母唯一 = external_purchase_quantity(V41)
    uncovered_quantity: Optional[ValueWithMeta] = None


class ClauseRiskMatch(BaseModel):
    """风险-条款匹配（上游 clause_risk_mapping[]）。"""

    risk_id: str = ""
    clause_field: str = ""
    match_strength: Optional[str] = None  # HIGH / MEDIUM / LOW
    rationale: Optional[str] = None


class DesignRationale(BaseModel):
    """设计说明（上游 design_rationale）。"""

    clause_risk_mapping: dict[str, str] = Field(default_factory=dict)  # 兼容 N1
    clause_risk_matches: list[ClauseRiskMatch] = Field(default_factory=list)  # 完整匹配
    failure_modes: list[str] = Field(default_factory=list)
    narrative: Optional[str] = None  # untrusted


class DataGap(BaseModel):
    """数据缺口（上游 data_gaps，缺数走此，禁止“约/左右”糊弄）。"""

    gap_code: GapCode
    severity: Severity
    affected_sections: list[str] = Field(default_factory=list)
    owner: str  # RiskCase / Derivative / DerivReport / 外部许可
    note: Optional[str] = None


# ============================================================================
# 四、包级逻辑视图
# ============================================================================


class BundleMeta(BaseModel):
    """包元信息（代次/主体一致性用）。"""

    schema_version: str = "v1"  # 上游 3.0 → 逻辑视图 v1（版本协商）
    bundle_id: str
    task_id: str
    company_id: str
    supersedes: Optional[str] = None
    is_current: bool = True
    source_case_bundle_id: Optional[str] = None  # 派生包的源 case 包（V38 代次一致）


class LogicalView(BaseModel):
    """两包经适配器合并后的逻辑视图（N0 产出，节点代码唯一入口）。"""

    meta: BundleMeta
    case_bundle_id: str
    derivative_bundle_id: str
    company_profile: CompanyProfile
    company_facts: list[CompanyFact] = Field(default_factory=list)
    risk_paths: list[RiskPath] = Field(default_factory=list)
    case_records: list[CaseRecord] = Field(default_factory=list)
    transferability: list[Transferability] = Field(default_factory=list)
    evidence_index: EvidenceIndex = Field(default_factory=EvidenceIndex)
    demand_profile: DemandProfile = Field(default_factory=DemandProfile)
    contract_terms: ContractTerms
    market_snapshot: MarketSnapshot
    pricing_result: PricingResult
    scenarios: list[Scenario] = Field(default_factory=list)
    direction_check: DirectionCheck
    coverage_check: CoverageCheck
    design_rationale: DesignRationale
    assumptions: list[str] = Field(default_factory=list)
    data_gaps: list[DataGap] = Field(default_factory=list)


# ============================================================================
# 五、PROVISIONAL 决策记录（D 正式契约到位后迁移）
# ============================================================================

PROVISIONAL_DECISIONS: dict[str, str] = {
    "T1": "outcome 增列 CONTRACT_VIOLATION（提案 E，待 D 采纳；过渡期禁记作 SUCCESS）",
    "T2": "direction_code 的 INVENTORY_DOWN 归 OUTPUT_REVENUE（待 D/A 三方确认）",
    "T3": "锁价拆分四字段 locked/open/hedge_existing/inventory 本期 provisional，缺失按 GAP 处理",
    "T4": "scenario_status 枚举取值与命名（待 C 确认后冻结）",
    "T5": "MongoDB 与 RiskCase 共库策略（同实例不同 database，集合名单点配置）",
    "T7": "N3 是否默认 deepseek-reasoner（M3 小样本对比后定）",
    "T8": "正式报告编号规则与归档位置（M4 前定）",
    "T9": "docs/d0 契约文件缺失（期 0 向 D 索取 vendor，本视图为本地 provisional）",
    "T10": "CHART-09 扰动网格敏感性由上游预计算或维持降级",
}
