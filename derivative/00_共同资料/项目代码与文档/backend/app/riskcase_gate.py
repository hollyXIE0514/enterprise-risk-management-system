"""Evidence gate before any enterprise-specific RiskCase conclusion."""

from dataclasses import dataclass

from .run_core import RunSnapshot
from .sources import SourceResult


@dataclass(frozen=True)
class RiskCaseGate:
    task_id: str
    generation_id: str
    input_hash: str
    eligible: bool
    assessment_mode: str
    identity_status: str
    commodity_link_status: str
    risk_path_status: str
    gap_codes: tuple[str, ...]
    reference_ids: tuple[str, ...]


@dataclass(frozen=True)
class RiskLink:
    support_type: str
    reference_ids: tuple[str, ...] = ()
    premises: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()


@dataclass(frozen=True)
class RiskEvidencePacket:
    company_name: str
    company_id: str
    identity_confirmed: bool
    commodity: str
    commodity_role: str | None
    links: tuple[RiskLink, ...]


def _valid_link(link: RiskLink) -> bool:
    if link.support_type in {"DIRECT_SOURCE", "USER_PROVIDED"}:
        return bool(link.reference_ids)
    if link.support_type == "CONDITIONAL_INFERENCE":
        return bool(link.premises and link.unknowns)
    return False


def assess_riskcase_gate(run: RunSnapshot, source: SourceResult | None,
                         evidence: RiskEvidencePacket | None = None) -> RiskCaseGate:
    refs = []
    if run.identity_status == "CONFIRMED" and run.identity_source_id:
        refs.append(run.identity_source_id)
    if evidence:
        refs.extend(ref for link in evidence.links for ref in link.reference_ids)
    elif source:
        refs.append(source.quantity.reference_id)
    references = tuple(dict.fromkeys(refs))
    demo = run.run_mode == "demo" or bool(source and source.demo_only)
    if run.identity_status == "CONFIRMED":
        identity_ok = bool(run.company_id and run.identity_source_id and (
            evidence is None or (evidence.identity_confirmed and
                                 evidence.company_id == run.company_id and
                                 evidence.company_name == run.company_name)
        ))
    else:
        identity_ok = False
    link_ok = bool(evidence and evidence.commodity and evidence.commodity_role
                   and len(evidence.links) == 4
                   and evidence.links[0].support_type in {"DIRECT_SOURCE", "USER_PROVIDED"}
                   and evidence.links[0].reference_ids)
    path_ok = bool(link_ok and all(_valid_link(link) for link in evidence.links))
    gaps = []
    if demo:
        gaps.append("DEMO_ASSUMPTION_NOT_EVIDENCE")
    elif source is None and evidence is None:
        gaps.append("NO_AUTHORIZED_SOURCE")
    if not identity_ok:
        gaps.append("ENTITY_NOT_CONFIRMED")
    if not link_ok:
        gaps.append("COMMODITY_LINK_NOT_VERIFIED")
    if not path_ok:
        gaps.append("RISK_PATH_NOT_ASSESSED")
    return RiskCaseGate(
        task_id=run.task_id,
        generation_id=run.generation_id,
        input_hash=run.input_hash,
        eligible=not gaps,
        assessment_mode="DEMO_ONLY" if demo else "EVIDENCE_REVIEW",
        identity_status="CONFIRMED" if identity_ok else "UNCONFIRMED",
        commodity_link_status=("USER_PROVIDED_UNCORROBORATED" if evidence.links[0].support_type == "USER_PROVIDED"
                               else "DIRECT_SOURCE_PRESENT") if link_ok else "UNKNOWN",
        risk_path_status=("CONDITIONAL" if any(link.support_type == "CONDITIONAL_INFERENCE"
                                               for link in evidence.links) else "DIRECT") if path_ok else "NOT_ASSESSED",
        gap_codes=tuple(gaps),
        reference_ids=references,
    )
