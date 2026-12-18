"""A traceable RiskCase candidate, not an approved case or report."""

from .run_core import RunSnapshot


LINK_KINDS = ("COMMODITY_BUSINESS_LINK", "EXPOSURE_DIRECTION", "PRICE_TRANSMISSION",
              "OPERATING_OR_CASHFLOW_IMPACT")


def build_riskcase_candidate(run: RunSnapshot, record: dict) -> dict:
    if run.identity_status != "CONFIRMED" or not run.company_id or not run.identity_source_id:
        raise ValueError("ENTITY_NOT_CONFIRMED")
    if (record.get("task_id") != run.task_id or record.get("generation_id") != run.generation_id or
            record.get("input_hash") != run.input_hash or record.get("company_id") != run.company_id or
            record.get("company_name") != run.company_name or record.get("source_type") != "USER_PROVIDED" or
            record.get("verification_status") != "USER_PROVIDED_UNCORROBORATED"):
        raise ValueError("RISKCASE_INPUT_MISMATCH")
    raw_links = record.get("links")
    if (not isinstance(raw_links, list) or len(raw_links) != 4 or
            not isinstance(record.get("commodity"), str) or not record["commodity"].strip() or
            record.get("commodity_role") not in {"PURCHASE", "USE", "PRODUCE", "SALE"} or
            not isinstance(record.get("period"), str) or not record["period"].strip()):
        raise ValueError("RISKCASE_PATH_INCOMPLETE")
    links = []
    for index, raw in enumerate(raw_links, 1):
        if not isinstance(raw, dict) or raw.get("reference_id") != \
                f"{run.task_id}:{run.generation_id}:user-risk:{index}":
            raise ValueError("RISKCASE_REFERENCE_MISMATCH")
        support = raw.get("support_type")
        premises = raw.get("premises")
        unknowns = raw.get("unknowns")
        if (support not in {"USER_PROVIDED", "CONDITIONAL_INFERENCE"} or
                (index == 1 and support != "USER_PROVIDED") or
                not isinstance(raw.get("statement"), str) or not raw["statement"].strip() or
                not isinstance(premises, list) or not isinstance(unknowns, list) or
                (support == "CONDITIONAL_INFERENCE" and (not premises or not unknowns))):
            raise ValueError("RISKCASE_PATH_INCOMPLETE")
        links.append({"kind": LINK_KINDS[index - 1], "subject_company_id": run.company_id,
                      "period": record["period"], "support_type": support,
                      "statement": raw["statement"], "input_reference_id": raw["reference_id"],
                      "source_type": "USER_PROVIDED",
                      "verification_status": "USER_PROVIDED_UNCORROBORATED",
                      "premises": premises, "unknowns": unknowns,
                      "allowed_claim_scope": "USER_ASSERTION_ONLY" if support == "USER_PROVIDED"
                      else "CONDITIONAL_ONLY"})
    return {"schema_version": "riskcase-candidate.v1", "task_id": run.task_id,
            "generation_id": run.generation_id, "input_version": run.input_version,
            "input_hash": run.input_hash, "company_name": run.company_name,
            "company_id": run.company_id, "identity_source_id": run.identity_source_id,
            "commodity": record["commodity"], "commodity_role": record["commodity_role"],
            "period": record["period"], "links": links,
            "status": "STRUCTURAL_COMPLETE_UNREVIEWED", "verified_fact_cards": [],
            "gap_codes": [], "report_ready": False}
