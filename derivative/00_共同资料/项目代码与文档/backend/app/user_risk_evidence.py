"""Strict user assertion boundary for a qualitative commodity risk path."""

from .riskcase_gate import RiskEvidencePacket, RiskLink
from .run_core import RunSnapshot


def _nonempty(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 500:
        raise ValueError("INVALID_USER_RISK_EVIDENCE")
    return value.strip()


def _strings(values: object) -> list[str]:
    if not isinstance(values, list) or len(values) > 5:
        raise ValueError("INVALID_USER_RISK_EVIDENCE")
    return [_nonempty(value) for value in values]


def normalize_user_evidence(payload: dict, task_id: str, generation_id: str) -> dict:
    if not isinstance(payload, dict) or set(payload) != {"commodity", "commodity_role", "period", "links"}:
        raise ValueError("INVALID_USER_RISK_EVIDENCE")
    commodity = _nonempty(payload["commodity"])
    period = _nonempty(payload["period"])
    role = payload["commodity_role"]
    if role not in {"PURCHASE", "USE", "PRODUCE", "SALE"}:
        raise ValueError("INVALID_USER_RISK_EVIDENCE")
    links = payload["links"]
    if not isinstance(links, list) or len(links) != 4:
        raise ValueError("INVALID_USER_RISK_EVIDENCE")
    normalized = []
    for index, link in enumerate(links, 1):
        if not isinstance(link, dict) or not {"support_type", "statement"} <= set(link) or \
                set(link) - {"support_type", "statement", "premises", "unknowns"}:
            raise ValueError("INVALID_USER_RISK_EVIDENCE")
        support = link["support_type"]
        if support not in {"USER_PROVIDED", "CONDITIONAL_INFERENCE"} or \
                (index == 1 and support != "USER_PROVIDED"):
            raise ValueError("INVALID_USER_RISK_EVIDENCE")
        premises = _strings(link.get("premises", []))
        unknowns = _strings(link.get("unknowns", []))
        if support == "CONDITIONAL_INFERENCE" and (not premises or not unknowns):
            raise ValueError("INVALID_USER_RISK_EVIDENCE")
        normalized.append({"support_type": support, "statement": _nonempty(link["statement"]),
                           "premises": premises, "unknowns": unknowns,
                           "reference_id": f"{task_id}:{generation_id}:user-risk:{index}"})
    return {"task_id": task_id, "generation_id": generation_id, "commodity": commodity,
            "commodity_role": role, "period": period, "links": normalized,
            "source_type": "USER_PROVIDED", "verification_status": "USER_PROVIDED_UNCORROBORATED"}


def packet_from_user_evidence(run: RunSnapshot, record: dict) -> RiskEvidencePacket:
    if record["task_id"] != run.task_id or record["generation_id"] != run.generation_id:
        raise ValueError("EVIDENCE_GENERATION_MISMATCH")
    return RiskEvidencePacket(
        company_name=run.company_name, company_id=run.company_id or "",
        identity_confirmed=run.identity_status == "CONFIRMED",
        commodity=record["commodity"], commodity_role=record["commodity_role"],
        links=tuple(RiskLink(link["support_type"],
                             (link["reference_id"],) if link["support_type"] == "USER_PROVIDED" else (),
                             tuple(link["premises"]), tuple(link["unknowns"]))
                    for link in record["links"]),
    )
