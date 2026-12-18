"""Manually located pilot identity candidates; no live source retrieval."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EntityCandidate:
    company_id: str
    legal_name: str
    aliases: tuple[str, ...]
    source_id: str
    source_url: str
    source_locator: str
    verification_method: str = "MANUALLY_LOCATED"


_PILOT = EntityCandidate(
    company_id="301358.SZ",
    legal_name="湖南裕能新能源电池材料股份有限公司",
    aliases=("湖南裕能",),
    source_id="HYNE-2026-Q3",
    source_url="https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF",
    source_locator="第 1 页：证券代码、证券简称、法定名称",
)


def candidates_for_name(company_name: str) -> tuple[EntityCandidate, ...]:
    name = company_name.strip()
    return (_PILOT,) if name in (_PILOT.legal_name, *_PILOT.aliases) else ()


def candidate_for_confirmation(company_name: str, company_id: str) -> EntityCandidate | None:
    return next((candidate for candidate in candidates_for_name(company_name)
                 if candidate.company_id == company_id), None)
