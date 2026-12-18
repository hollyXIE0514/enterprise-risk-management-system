"""Versioned, read-only official filing leads. No content is fetched or admitted."""

from dataclasses import asdict, dataclass

from .run_core import RunSnapshot
from .source_rights import USES


CATALOG_VERSION = "pilot-manual-leads-2026-11-02"
PILOT_ID = "301358.SZ"
PILOT_NAME = "湖南裕能新能源电池材料股份有限公司"


@dataclass(frozen=True)
class SourceLead:
    source_id: str
    title: str
    url: str
    published_on: str
    coverage_period: str
    locator: str
    company_id: str = PILOT_ID
    company_name: str = PILOT_NAME
    source_category: str = "OFFICIAL_COMPANY_FILING"


_PILOT_LEADS = (
    SourceLead("HYNE-2025-ANNUAL", "湖南裕能 2025 年年度报告",
               "https://static.cninfo.com.cn/finalpage/2026-04-23/1225155057.PDF",
               "2026-04-23", "2025 年度", "第 7 页公司信息；第 11—12 页主要业务与经营模式"),
    SourceLead("HYNE-2026-H1", "湖南裕能 2026 年半年度报告",
               "https://static.cninfo.com.cn/finalpage/2026-08-20/1225483090.PDF",
               "2026-08-20", "2026 年上半年", "第 12—13 页业务与采购模式；第 27—28 页原材料价格风险"),
    SourceLead("HYNE-2026-Q3", "湖南裕能 2026 年第三季度报告",
               "https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF",
               "2026-10-29", "2026 年第三季度", "第 1 页主体信息；第 3 页收入变动说明"),
)


def source_leads_for_run(run: RunSnapshot) -> dict:
    base = {"task_id": run.task_id, "generation_id": run.generation_id,
            "input_hash": run.input_hash, "catalog_version": CATALOG_VERSION,
            "company_id": run.company_id, "sources": []}
    if run.run_mode == "demo":
        return {**base, "status": "DISABLED_FOR_DEMO", "gap_codes": ["DEMO_MODE_SOURCE_LEADS_DISABLED"]}
    if run.identity_status != "CONFIRMED" or not run.company_id or not run.identity_source_id:
        return {**base, "status": "IDENTITY_NOT_CONFIRMED", "gap_codes": ["ENTITY_NOT_CONFIRMED"]}
    if run.company_id != PILOT_ID or run.company_name != PILOT_NAME:
        return {**base, "status": "NO_CURATED_LEADS", "gap_codes": ["NO_CURATED_SOURCE_LEADS"]}
    sources = [{**asdict(lead), "catalog_version": CATALOG_VERSION,
                "record_status": "MANUALLY_LOCATED_NOT_INGESTED", "verification_status": "PENDING",
                "permissions": {use: "UNKNOWN" for use in sorted(USES)},
                "retrieved_at": None, "content_hash": None, "snapshot_ref": None}
               for lead in _PILOT_LEADS]
    return {**base, "status": "MANUAL_LEADS_ONLY", "sources": sources,
            "gap_codes": ["SOURCE_RIGHTS_UNKNOWN", "CONTENT_NOT_INGESTED"]}
