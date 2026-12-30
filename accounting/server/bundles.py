"""上游数据包接入与会计包输出。

输入：CaseAnalysisBundle + DerivativesBundle（+ 可选 DerivReportResult）。
输出：HedgeAccountingBundle，带链路编号和缺口。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from decimal import Decimal

from engine.models import InstrumentKind, money, ratio

from . import documents, instrument_terms, ratio_policy, service, upstream_store, valuation_models


class BundleError(ValueError):
    """数据包校验失败，调用方应拒收。"""


def _value(field):
    if isinstance(field, dict):
        return field.get("value")
    return field


def _decimal(label: str, value) -> Decimal:
    try:
        result = Decimal(str(value))
    except Exception as exc:
        raise BundleError(f"{label} 不是合法数字：{value}") from exc
    return result


def _day(label: str, value) -> date:
    # 集成说明承诺"时间戳截成日期"：上游可能给带时区的完整 ISO 时间串
    # （如 2030-06-30T16:00:00+08:00），先截取日期部分再解析。
    text = str(value).replace("t", "T").split("T", 1)[0].split(" ", 1)[0]
    try:
        return date.fromisoformat(text)
    except Exception as exc:
        raise BundleError(f"{label} 不是合法日期：{value}") from exc


def validate_case(bundle: dict) -> None:
    if bundle.get("outcome") != "SUCCESS":
        raise BundleError(f"上游结果不是 SUCCESS：{bundle.get('outcome')}")
    if bundle.get("identity_status") != "CONFIRMED":
        raise BundleError("主体未确认，不能建立套期关系")
    if not bundle.get("company_id") or not bundle.get("company_name"):
        raise BundleError("缺少 company_id 或 company_name")
    if not bundle.get("risk_paths"):
        raise BundleError("缺少风险路径")


def validate_derivatives(bundle: dict, case: dict) -> None:
    if bundle.get("case_bundle_id") != case.get("bundle_id"):
        raise BundleError("DerivativesBundle 指向的 case_bundle_id 与 CaseAnalysisBundle 不一致")
    if bundle.get("generation_id") != case.get("generation_id"):
        raise BundleError("两个包的 generation_id 不一致")
    for key, label in (("task_id", "task_id"), ("company_id", "company_id")):
        if bundle.get(key) != case.get(key):
            raise BundleError(f"两个包的 {label} 不一致")
    case_day = str(case.get("as_of") or "")[:10]
    bundle_day = str(bundle.get("as_of") or "")[:10]
    if case_day and bundle_day and case_day != bundle_day:
        raise BundleError(f"两个包的 as_of 不一致：A={case_day}，B={bundle_day}")
    if not bundle.get("exposures"):
        raise BundleError("缺少敞口")
    if not bundle.get("proposals"):
        raise BundleError("缺少产品建议")


def eligible_quantity(exposure: dict) -> Decimal:
    open_value = _value(exposure.get("open_quantity"))
    if open_value is None:
        raise BundleError("缺少未锁价数量 open_quantity")
    open_qty = _decimal("open_quantity", open_value)

    existing = _value(exposure.get("hedge_existing", 0)) or 0
    locked = _value(exposure.get("locked_quantity", 0)) or 0
    total = _value(exposure.get("quantity"))

    if total is not None:
        gap = _decimal("quantity", total) - _decimal("locked_quantity", locked) - open_qty
        if abs(gap) > Decimal("0.0001"):
            raise BundleError(f"锁价与未锁价勾稽不平，差额 {gap}")

    unreconciled = _value(exposure.get("unreconciled_quantity", 0)) or 0
    if abs(_decimal("unreconciled_quantity", unreconciled)) > Decimal("0.0001"):
        raise BundleError("存在未解释的数量差额，暂停量化")

    eligible = open_qty - _decimal("hedge_existing", existing)
    if eligible <= 0:
        raise BundleError("可指定数量必须大于零")

    # 上游可以只指定可指定量的一部分（例如可指定 60、实际指定 40）。
    designated = _value(exposure.get("designated_quantity"))
    if designated is not None:
        designated_qty = _decimal("designated_quantity", designated)
        if designated_qty <= 0:
            raise BundleError("指定数量必须大于零")
        if designated_qty > eligible:
            raise BundleError(f"指定数量 {designated_qty} 超过可指定量 {eligible}")
        return designated_qty
    return eligible


INSTRUMENT_KINDS = {
    "期货": "futures", "futures": "futures",
    "远期": "forward", "forward": "forward",
    "期权": "option", "option": "option",
    "互换": "swap", "swap": "swap",
    "非衍生工具": "non_derivative", "non_derivative": "non_derivative",
}


def _terms(proposal: dict, exposure: dict) -> dict:
    terms = proposal.get("contract_terms") or exposure.get("contract_terms")
    if not terms:
        raise BundleError("缺少合约条款包 contract_terms")
    required = ["contract_id", "notional", "currency", "start", "end", "counterparty", "credit_rating"]
    missing = [key for key in required if terms.get(key) in (None, "")]
    if missing:
        raise BundleError("合约条款缺少：" + "、".join(missing))
    if terms["contract_id"] != proposal.get("contract_id"):
        raise BundleError("合约条款编号与建议不一致")
    return terms


def _proposal_target(case: dict, entity_name: str, risk_type: str,
                     proposal: dict, exposure: dict, model_run: dict | None = None,
                     bundle_as_of: str | None = None) -> dict:
    """把一份上游提案规范化成导入/自动同步都可使用的目标值。"""
    terms = _terms(proposal, exposure)
    eligible = eligible_quantity(exposure)
    kind = INSTRUMENT_KINDS.get(str(terms.get("instrument_kind") or terms.get("product_type") or ""))
    if kind is None:
        kind = INSTRUMENT_KINDS.get(str(proposal.get("product_type")))
    if kind is None:
        text = str(terms.get("instrument_kind") or terms.get("product_type")
                   or proposal.get("product_type") or "").upper()
        for token, mapped in (("FUTURE", "futures"), ("FORWARD", "forward"),
                              ("OPTION", "option"), ("SWAP", "swap")):
            if token in text:
                kind = mapped
                break
    if kind is None:
        raise BundleError("无法识别工具类型")

    start = _day("起始日", terms["start"])
    end = _day("到期日", terms["end"])
    if end <= start:
        raise BundleError("合约到期日必须晚于起始日")

    hedged_cfg = exposure.get("hedged_item") or {}
    maturity = _day("被套期项目到期日", hedged_cfg.get("maturity") or terms["end"])
    hedged_kind = hedged_cfg.get("kind") or "forecast"
    account = hedged_cfg.get("account") or ("存货" if risk_type == "commodity" else "被套期项目")
    hedge_type = hedged_cfg.get("hedge_type") or "cash_flow"
    unit = exposure.get("quantity", {}).get("unit") if isinstance(exposure.get("quantity"), dict) else ""
    instrument_notional = money(terms["notional"])
    if instrument_notional <= 0:
        raise BundleError("工具名义金额必须大于零")
    cover = ratio(instrument_notional / eligible)

    quantity_unit = "吨" if unit == terms.get("notional_unit") == "tonne" else ""
    display_unit = quantity_unit or ("吨" if str(unit).strip().lower() == "tonne" else unit)
    commodity = exposure.get("commodity_role", {}).get("value", "商品")
    description = f"{commodity} {eligible} {display_unit}".strip()
    price_summary = instrument_terms.price_summary(terms)
    relation = {
        "name": f"{case['company_name']} {description} 套期",
        "type": hedge_type,
        "hedged": {
            "ref": exposure["exposure_id"],
            "description": commodity if quantity_unit else description,
            "kind": hedged_kind,
            "notional": float(eligible),
            "currency": terms["currency"],
            "maturity": maturity.isoformat(),
            "risk": hedged_cfg.get("risk") or risk_type,
            "account": account,
            "component": hedged_cfg.get("component") or "整体",
        },
        "instrument": {
            "ref": terms["contract_id"],
            "description": terms.get("description") or (
                f"{commodity}期货" if quantity_unit and kind == "futures" else proposal.get("product_type") or "套期工具"),
            "kind": kind,
            "notional": float(instrument_notional),
            "currency": terms["currency"],
            "start": start.isoformat(),
            "end": end.isoformat(),
            "counterparty": terms["counterparty"],
            "credit_rating": terms["credit_rating"],
            "terms": {
                "direction": terms.get("direction", ""),
                "price": str(terms.get("price", "")),
                "multiplier": str(terms.get("multiplier", "1")),
                "settlement": terms.get("settlement", ""),
                "components": instrument_terms.compact_components(terms),
                "priceSummary": price_summary,
            },
        },
        "ratio": float(cover),
        "designated_on": hedged_cfg.get("designated_on") or start.isoformat(),
    }
    display = {
        "amountLabel": f"{eligible} {display_unit}".strip(),
        "quantityUnit": quantity_unit,
        "notionalLabel": f"{instrument_notional} {quantity_unit or terms['currency']}",
        "rate": price_summary,
        "instrumentKindLabel": InstrumentKind(kind).label,
        "creditRating": terms["credit_rating"],
    }
    instrument_fv = Decimal("0")
    hedged_pv = Decimal("0")
    valuation_source = "待导入"
    valuation_ready = False
    if model_run is not None and model_run.get("validation_status") == "CHECKED":
        results = model_run.get("results") or {}
        if "instrument_fv" in results and "hedged_pv" in results:
            def unwrap(value):
                return value.get("value") if isinstance(value, dict) else value
            try:
                instrument_fv = _decimal("instrument_fv", unwrap(results["instrument_fv"]))
                hedged_pv = _decimal("hedged_pv", unwrap(results["hedged_pv"]))
            except BundleError:
                pass
            else:
                valuation_source = "上游模型"
                valuation_ready = True
    valuation = {
        "as_of": (model_run or {}).get("market_as_of") or bundle_as_of or case.get("as_of") or "",
        "instrument_fv": str(instrument_fv),
        "hedged_pv": str(hedged_pv),
        "source": valuation_source,
        "model": valuation_models.from_terms(terms),
        "ready": valuation_ready,
    }
    return {"terms": terms, "eligible": eligible, "cover": cover, "kind": kind,
            "start": start, "end": end, "maturity": maturity, "hedged_kind": hedged_kind,
            "account": account, "hedge_type": hedge_type, "unit": unit,
            "quantity_unit": quantity_unit, "display_unit": display_unit,
            "commodity": commodity, "description": description,
            "instrument_notional": instrument_notional, "relation": relation,
            "display": display, "valuation": valuation,
            "profile": {"start": start.isoformat(), "end": end.isoformat(),
                        "maturity": maturity.isoformat()}}


def _archive_upstream(conn: sqlite3.Connection, payload: dict) -> None:
    """把本次导入收到的三份原始包存入血缘档案（同 bundle_id 幂等更新）。"""
    for bundle_type in ("case", "derivatives", "report"):
        bundle = payload.get(bundle_type)
        if isinstance(bundle, dict) and bundle.get("bundle_id"):
            upstream_store.record(conn, bundle_type, bundle, status="imported")


def import_package(conn: sqlite3.Connection, payload: dict, user: dict, actor: str | None = None) -> dict:
    from . import mode

    if mode.is_standalone():
        raise ValueError("独立运行模式不接收上游数据包；请到系统设置切换为“联网运行”")

    case = payload.get("case") or {}
    derivatives = payload.get("derivatives") or {}
    report = payload.get("report")

    # 幂等：完全相同的 DerivativesBundle 再次到达时不重建。
    # 同一 task 的新 generation / 内容变化则交给 _sync_existing_task 做版本化同步。
    task_links = conn.execute(
        "SELECT * FROM bundle_link WHERE task_id = ? ORDER BY relation_id",
        (case.get("task_id"),),
    ).fetchall()
    if task_links and _same_raw_import(conn, case.get("task_id"), derivatives):
        _archive_upstream(conn, payload)
        conn.commit()
        relations = []
        for link in task_links:
            row = conn.execute(
                "SELECT id, ratio, status FROM hedge_relation WHERE id = ?", (link["relation_id"],)
            ).fetchone()
            if row is not None:
                relations.append({"relationId": row["id"], "ratio": row["ratio"], "status": row["status"]})
        return {"duplicate": True, "bundleId": f"HEDGE-{case.get('task_id')}-{case.get('generation_id')}",
                "taskId": case.get("task_id"), "companyId": case.get("company_id"),
                "status": "ALREADY_IMPORTED", "relations": relations,
                "gaps": [], "note": "重复导入：返回已有关系，未重复建账"}

    validate_case(case)
    validate_derivatives(derivatives, case)
    if report is not None:
        if report.get("case_bundle_id") != case.get("bundle_id"):
            raise BundleError("报告包指向的 case_bundle_id 不一致")
        if report.get("derivatives_bundle_id") != derivatives.get("bundle_id"):
            raise BundleError("报告包指向的 derivatives_bundle_id 不一致")

    if task_links:
        return _sync_existing_task(conn, payload, user, task_links, actor=actor)

    company_id = case["company_id"]
    entity = conn.execute("SELECT * FROM entity WHERE id = ?", (company_id,)).fetchone()
    if entity is None:
        conn.execute(
            "INSERT INTO entity (id, name, functional_currency) VALUES (?, ?, 'CNY')",
            (company_id, case["company_name"]),
        )
        entity_name = case["company_name"]
    else:
        entity_name = entity["name"]

    exposures = {item["exposure_id"]: item for item in derivatives["exposures"]}
    risk_type = "commodity"
    for path in case.get("risk_paths", []):
        if path.get("direction_code") in ("INPUT_COST", "OUTPUT_REVENUE"):
            risk_type = "commodity"
            break

    from . import batches

    created, gaps = [], []
    created_relations, created_exposures, created_instruments, created_valuations = [], [], [], []
    for proposal in derivatives["proposals"]:
        exposure = exposures.get(proposal.get("exposure_id"))
        if exposure is None:
            gaps.append(f"{proposal.get('proposal_id')}：找不到对应敞口")
            continue
        if proposal.get("branch_status") != "QUANTIFIED":
            gaps.append(f"{proposal.get('proposal_id')}：分支状态 {proposal.get('branch_status')}，未量化")
            continue
        try:
            terms = _terms(proposal, exposure)
            eligible = eligible_quantity(exposure)
        except BundleError as exc:
            gaps.append(f"{proposal.get('proposal_id')}：{exc}")
            continue

        if conn.execute("SELECT 1 FROM instrument WHERE id = ?", (terms["contract_id"],)).fetchone():
            raise BundleError(f"合约已存在：{terms['contract_id']}")
        if conn.execute("SELECT 1 FROM exposure WHERE id = ?", (exposure["exposure_id"],)).fetchone():
            raise BundleError(f"敞口已导入：{exposure['exposure_id']}")

        kind = INSTRUMENT_KINDS.get(str(terms.get("instrument_kind") or terms.get("product_type") or ""))
        if kind is None:
            kind = INSTRUMENT_KINDS.get(str(proposal.get("product_type")))
        if kind is None:
            # v1 冻结产物的工具编码是大写枚举风格（如 COMMODITY_LINEAR__FUTURE），
            # 归一后按关键词映射，避免大小写/前缀差异误拒。
            text = str(terms.get("instrument_kind") or terms.get("product_type")
                       or proposal.get("product_type") or "").upper()
            for token, mapped in (("FUTURE", "futures"), ("FORWARD", "forward"),
                                  ("OPTION", "option"), ("SWAP", "swap")):
                if token in text:
                    kind = mapped
                    break
        if kind is None:
            raise BundleError("无法识别工具类型")

        start = _day("起始日", terms["start"])
        end = _day("到期日", terms["end"])
        if end <= start:
            raise BundleError("合约到期日必须晚于起始日")

        hedged_cfg = exposure.get("hedged_item") or {}
        maturity = _day("被套期项目到期日", hedged_cfg.get("maturity") or terms["end"])
        hedged_kind = hedged_cfg.get("kind") or "forecast"
        account = hedged_cfg.get("account") or ("存货" if risk_type == "commodity" else "被套期项目")
        hedge_type = hedged_cfg.get("hedge_type") or "cash_flow"
        unit = exposure.get("quantity", {}).get("unit") if isinstance(exposure.get("quantity"), dict) else ""

        instrument_notional = money(terms["notional"])
        if instrument_notional <= 0:
            raise BundleError("工具名义金额必须大于零")
        cover = ratio(instrument_notional / eligible)

        relation_id = f"H-{company_id}-{exposure['exposure_id']}"
        suffix = 1
        base_id = relation_id
        while conn.execute("SELECT 1 FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone():
            suffix += 1
            relation_id = f"{base_id}-{suffix}"

        quantity_unit = "吨" if unit == terms.get("notional_unit") == "tonne" else ""
        display_unit = quantity_unit or ("吨" if str(unit).strip().lower() == "tonne" else unit)
        commodity = exposure.get('commodity_role', {}).get('value', '商品')
        description = f"{commodity} {eligible} {display_unit}".strip()
        relation = {
            "id": relation_id,
            "name": f"{case['company_name']} {description} 套期",
            "entity": entity_name,
            "type": hedge_type,
            "hedged": {
                "ref": exposure["exposure_id"],
                "description": commodity if quantity_unit else description,
                "kind": hedged_kind,
                "notional": float(eligible),
                "currency": terms["currency"],
                "maturity": maturity.isoformat(),
                "risk": hedged_cfg.get("risk") or risk_type,
                "account": account,
                "component": hedged_cfg.get("component") or "整体",
            },
            "instrument": {
                "ref": terms["contract_id"],
                "description": terms.get("description") or (
                    f"{commodity}期货" if quantity_unit and kind == "futures" else proposal.get("product_type") or "套期工具"),
                "kind": kind,
                "notional": float(instrument_notional),
                "currency": terms["currency"],
                "start": start.isoformat(),
                "end": end.isoformat(),
                "counterparty": terms["counterparty"],
                "credit_rating": terms["credit_rating"],
                "terms": {
                    "direction": terms.get("direction", ""),
                    "price": str(terms.get("price", "")),
                    "multiplier": str(terms.get("multiplier", "1")),
                    "settlement": terms.get("settlement", ""),
                    "components": instrument_terms.compact_components(terms),
                    "priceSummary": instrument_terms.price_summary(terms),
                },
            },
            "ratio": float(cover),
            # 没有显式指定日时按准则以套期工具开始日作为指定日，不用报告日倒签。
            "designated_on": hedged_cfg.get("designated_on") or start.isoformat(),
            "method": "美元抵销法",
            "correlation": 0.95,
        }
        ratio_policy.snapshot_relation(conn, relation)

        conn.execute(
            """INSERT INTO exposure
               (id, entity_id, ref, description, kind, risk, currency, notional, maturity,
                is_probable, hedged_pct, status, display_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'hedged', ?)""",
            (exposure["exposure_id"], company_id, exposure["exposure_id"], description, hedged_kind,
             relation["hedged"]["risk"], terms["currency"], str(eligible), maturity.isoformat(),
             float(cover), json.dumps({"desc": description, "pair": description,
                                       "amountLabel": f"{eligible} {display_unit}".strip(),
                                       "direction": "付" if exposure.get("direction", {}).get("value") == "INPUT_COST" else "收",
                                       "relationId": relation_id}, ensure_ascii=False)),
        )
        created_exposures.append(exposure["exposure_id"])
        conn.execute(
            """INSERT INTO instrument
               (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                credit_rating, is_derivative, is_written_option, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (terms["contract_id"], terms["contract_id"], kind, str(instrument_notional),
             terms["currency"], start.isoformat(), end.isoformat(), terms["counterparty"],
             terms["credit_rating"], 0 if kind == "non_derivative" else 1,
             relation["instrument"]["description"]),
        )
        created_instruments.append(terms["contract_id"])
        conn.execute(
            """INSERT INTO hedge_relation
               (id, name, entity_id, type, status, instrument_id, ratio, designated_on, method,
                risk, pair, objective, strategy, ineffective_reason, ratio_basis,
                payload_json, display_json, doc_complete, doc_status, version, rule_pack)
               VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, 0, 'pending', 1, 'CAS24-2017')""",
            (relation_id, relation["name"], company_id, hedge_type, terms["contract_id"],
             str(cover), relation["designated_on"], relation["method"], relation["hedged"]["risk"],
             description, "按上游敞口与产品建议指定套期关系。", "以未锁价、未对冲部分为限。",
             f"工具 {instrument_notional} / 可指定 {eligible}", json.dumps(relation, ensure_ascii=False),
             json.dumps({"amountLabel": f"{eligible} {display_unit}".strip(),
                         "quantityUnit": quantity_unit,
                         "notionalLabel": f"{instrument_notional} {quantity_unit or terms['currency']}",
                         "rate": instrument_terms.price_summary(terms), "instrumentKindLabel": InstrumentKind(kind).label,
                         "creditRating": terms["credit_rating"]}, ensure_ascii=False)),
        )
        created_relations.append(relation_id)

        model_run = None
        for run in derivatives.get("model_runs", []):
            if run.get("model_run_id") == proposal.get("model_run_id"):
                model_run = run
                break

        instrument_fv = Decimal("0")
        hedged_pv = Decimal("0")
        valuation_source = "待导入"
        valuation_model = valuation_models.from_terms(terms)
        if model_run is not None and model_run.get("validation_status") == "CHECKED":
            results = model_run.get("results") or {}
            if "instrument_fv" in results and "hedged_pv" in results:
                # v1 冻结格式的 results 值是 {value, unit} 对象（与 ExposureField 同构），
                # 解包 .value 后再取数；纯数字原样通过。
                def _unwrap(v):
                    return v.get("value") if isinstance(v, dict) else v
                instrument_fv = _decimal("instrument_fv", _unwrap(results["instrument_fv"]))
                hedged_pv = _decimal("hedged_pv", _unwrap(results["hedged_pv"]))
                valuation_source = "上游模型"
            else:
                gaps.append(f"{relation_id}：模型结果缺少 instrument_fv 或 hedged_pv，估值待导入")
        else:
            gaps.append(f"{relation_id}：没有通过验证的模型运行，估值待导入")

        conn.execute(
            """INSERT INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, source, is_primary, model)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            (f"V-{relation_id}", relation_id,
             (model_run or {}).get("market_as_of") or derivatives.get("as_of"),
             str(instrument_fv), str(hedged_pv), valuation_source, valuation_model),
        )
        created_valuations.append(f"V-{relation_id}")

        conn.execute(
            """INSERT INTO bundle_link
               (relation_id, task_id, company_id, generation_id, case_bundle_id,
                derivatives_bundle_id, report_bundle_id, rule_pack, gaps_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'CAS24-2017', ?)""",
            (relation_id, derivatives["task_id"], company_id, derivatives["generation_id"],
             case["bundle_id"], derivatives["bundle_id"],
             report.get("bundle_id") if report else None, json.dumps(gaps, ensure_ascii=False)),
        )
        service.add_audit(conn, user["name"], "导入上游数据包", relation_id,
                          f"来源 {case['bundle_id']} / {derivatives['bundle_id']}")
        created.append({
            "relationId": relation_id,
            "exposureId": exposure["exposure_id"],
            "instrumentRef": terms["contract_id"],
            "eligibleQuantity": str(eligible),
            "ratio": str(cover),
        })

    deletes = (
        [{"table": "bundle_link", "key": "relation_id", "id": rid} for rid in created_relations]
        + [{"table": "valuation", "id": vid} for vid in created_valuations]
        + [{"table": "hedge_relation", "id": rid} for rid in created_relations]
        + [{"table": "instrument", "id": iid} for iid in created_instruments]
        + [{"table": "exposure", "id": eid} for eid in created_exposures]
    )
    batch_id = batches.record(conn, "bundle", user,
                              {"relations": len(created_relations), "gaps": len(gaps),
                               **({"actor": actor} if actor else {})},
                              deletes, [])
    _archive_upstream(conn, payload)
    conn.commit()
    return {
        "batchId": batch_id,
        "bundleId": f"HEDGE-{derivatives.get('task_id')}-{derivatives.get('generation_id')}",
        "taskId": derivatives.get("task_id"),
        "companyId": company_id,
        "status": "READY_FOR_REVIEW" if created else "BLOCKED",
        "relations": created,
        "gaps": gaps,
    }


def _same_raw_import(conn: sqlite3.Connection, task_id: str, derivatives: dict) -> bool:
    row = conn.execute(
        "SELECT payload_hash FROM upstream_bundle WHERE task_id = ? AND bundle_type = 'derivatives' "
        "ORDER BY imported_at DESC, rowid DESC LIMIT 1", (task_id,)
    ).fetchone()
    return bool(row and row[0] == upstream_store._hash(derivatives))


def _sync_existing_task(conn: sqlite3.Connection, payload: dict, user: dict,
                        existing_links: list, actor: str | None = None) -> dict:
    """同一 task 的上游新快照 → 更新原关系并送回复核，不新建关系。"""
    case = payload.get("case") or {}
    derivatives = payload.get("derivatives") or {}
    report = payload.get("report")
    validate_case(case)
    validate_derivatives(derivatives, case)
    if report is not None:
        if report.get("case_bundle_id") != case.get("bundle_id"):
            raise BundleError("报告包指向的 case_bundle_id 不一致")
        if report.get("derivatives_bundle_id") != derivatives.get("bundle_id"):
            raise BundleError("报告包指向的 derivatives_bundle_id 不一致")

    company_id = case["company_id"]
    entity = conn.execute("SELECT * FROM entity WHERE id = ?", (company_id,)).fetchone()
    entity_name = entity["name"] if entity else case["company_name"]
    exposures = {item["exposure_id"]: item for item in derivatives["exposures"]}
    risk_type = "commodity"
    for path in case.get("risk_paths", []):
        if path.get("direction_code") in ("INPUT_COST", "OUTPUT_REVENUE"):
            risk_type = "commodity"
            break

    # bundle_link → 当前关系。上游重新计算时沿用原 exposure_id / contract_id。
    by_exposure, by_contract = {}, {}
    for link in existing_links:
        row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (link["relation_id"],)).fetchone()
        if row is None:
            continue
        try:
            body = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            body = {}
        eid = (body.get("hedged") or {}).get("ref")
        if eid:
            by_exposure[eid] = link
        by_contract[row["instrument_id"]] = link

    gaps, plans, seen = [], [], set()
    for proposal in derivatives["proposals"]:
        eid = proposal.get("exposure_id")
        exposure = exposures.get(eid)
        link = by_exposure.get(eid) or by_contract.get(proposal.get("contract_id"))
        if exposure is None:
            gaps.append(f"{proposal.get('proposal_id')}：找不到对应敞口")
            continue
        if link is None:
            gaps.append(f"{proposal.get('proposal_id')}：本次为新增敞口，尚未生成新关系；请按新数据包导入")
            continue
        if proposal.get("branch_status") != "QUANTIFIED":
            gaps.append(f"{proposal.get('proposal_id')}：分支状态 {proposal.get('branch_status')}，未量化")
            continue
        model_run = next((run for run in derivatives.get("model_runs", [])
                          if run.get("model_run_id") == proposal.get("model_run_id")), None)
        try:
            target = _proposal_target(case, entity_name, risk_type, proposal, exposure,
                                      model_run=model_run, bundle_as_of=derivatives.get("as_of"))
        except BundleError as exc:
            gaps.append(f"{proposal.get('proposal_id')}：{exc}")
            continue
        rid = link["relation_id"]
        if rid in seen:
            continue
        seen.add(rid)
        row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (rid,)).fetchone()
        if row is None:
            continue
        if row["status"] == "terminated":
            gaps.append(f"{proposal.get('proposal_id')}：关系已终止，未自动重开")
            continue
        if row["instrument_id"] != target["terms"]["contract_id"]:
            gaps.append(f"{proposal.get('proposal_id')}：合约编号与当前工具不一致，未自动替换")
            continue

        old_body = json.loads(row["payload_json"] or "{}")
        new_body = json.loads(json.dumps(old_body, ensure_ascii=False))
        new_body["name"] = target["relation"]["name"]
        new_body["type"] = target["relation"]["type"]
        new_body["hedged"] = {**(old_body.get("hedged") or {}), **target["relation"]["hedged"]}
        new_body["instrument"] = {**(old_body.get("instrument") or {}), **target["relation"]["instrument"]}
        new_body["ratio"] = target["relation"]["ratio"]
        new_body["designated_on"] = target["relation"]["designated_on"]
        old_display = json.loads(row["display_json"] or "{}")
        new_display = {**old_display, **target["display"]}

        old_val = conn.execute(
            "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
            (rid,),
        ).fetchone()
        old_period = str(old_val["as_of"])[:7] if old_val is not None else ""
        new_period = str(target["valuation"].get("as_of") or old_period)[:7]
        if ((old_period and service._period_closed(conn, old_period)) or
                (new_period and service._period_closed(conn, new_period))):
            raise BundleError(f"{rid}：涉及已关账期间，不能自动同步上游变更")

        changes = []

        def diff(label, before, after):
            if str(before or "") != str(after or ""):
                changes.append({"field": label, "before": str(before or ""), "after": str(after or "")})

        old_hedged = (old_body.get("hedged") or {}).get("notional")
        old_instrument = (old_body.get("instrument") or {}).get("notional")
        diff("被套期项目数量", old_hedged, target["relation"]["hedged"]["notional"])
        diff("套期工具名义数量", old_instrument, target["relation"]["instrument"]["notional"])
        diff("套期比率", row["ratio"], target["cover"])
        diff("被套期项目到期日", (old_body.get("hedged") or {}).get("maturity"),
             target["relation"]["hedged"]["maturity"])
        diff("合约到期日", (old_body.get("instrument") or {}).get("end"),
             target["relation"]["instrument"]["end"])
        diff("工具类型", (old_body.get("instrument") or {}).get("kind"), target["kind"])
        diff("对手方", (old_body.get("instrument") or {}).get("counterparty"),
             target["relation"]["instrument"]["counterparty"])
        diff("信用评级", (old_body.get("instrument") or {}).get("credit_rating"),
             target["relation"]["instrument"]["credit_rating"])
        old_terms = ((old_body.get("instrument") or {}).get("terms") or {})
        diff("价格条款", old_terms.get("priceSummary"), target["display"]["rate"])
        diff("估值模型", old_val["model"] if old_val is not None else "",
             target["valuation"]["model"])
        if target["valuation"]["ready"] and old_val is not None:
            diff("估值基准日", old_val["as_of"], target["valuation"]["as_of"])
            diff("工具公允价值", old_val["instrument_fv"], target["valuation"]["instrument_fv"])
            diff("被套期项目现值", old_val["hedged_pv"], target["valuation"]["hedged_pv"])
        if not changes and new_body == old_body and new_display == old_display:
            # 只为链路版本/原始包可能变化时仍更新 bundle_link，不重开审批。
            now_version = int(row["version"] or 1)
            plans.append({"link": link, "row": row, "target": target, "new_body": new_body,
                          "new_display": new_display, "old_body": old_body, "old_display": old_display,
                          "changes": [], "old_val": old_val, "version": now_version})
            continue
        plans.append({"link": link, "row": row, "target": target, "new_body": new_body,
                      "new_display": new_display, "old_body": old_body, "old_display": old_display,
                      "changes": changes, "old_val": old_val,
                      "version": int(row["version"] or 1) + 1})

    if not plans:
        return {"duplicate": False, "bundleId": f"HEDGE-{derivatives.get('task_id')}-{derivatives.get('generation_id')}",
                "taskId": derivatives.get("task_id"), "companyId": company_id,
                "status": "BLOCKED", "relations": [], "updated": [], "gaps": gaps,
                "note": "没有可自动同步的现有关系"}

    updated = []
    for plan in plans:
        link, row, target = plan["link"], plan["row"], plan["target"]
        rid = row["id"]
        if not plan["changes"]:
            # 语义无变化，但要记录最新 generation/bundle_id
            conn.execute(
                """UPDATE bundle_link SET generation_id = ?, case_bundle_id = ?, derivatives_bundle_id = ?,
                   report_bundle_id = ?, gaps_json = ?, imported_at = datetime('now') WHERE relation_id = ?""",
                (derivatives.get("generation_id"), case.get("bundle_id"), derivatives.get("bundle_id"),
                 report.get("bundle_id") if report else None, json.dumps(gaps, ensure_ascii=False), rid))
            continue
        body = plan["new_body"]
        display = plan["new_display"]
        conn.execute(
            """UPDATE hedge_relation SET name = ?, type = ?, ratio = ?, designated_on = ?, risk = ?,
               pair = ?, ratio_basis = ?, payload_json = ?, display_json = ?, version = ?, status = 'pending',
               doc_complete = 0, doc_status = 'pending', updated_at = datetime('now') WHERE id = ?""",
            (body["name"], body["type"], str(target["cover"]), body.get("designated_on", ""),
             target["relation"]["hedged"]["risk"], target["description"],
             f"工具 {target['instrument_notional']} / 可指定 {target['eligible']}",
             json.dumps(body, ensure_ascii=False), json.dumps(display, ensure_ascii=False),
             plan["version"], rid))
        conn.execute(
            """UPDATE exposure SET description = ?, kind = ?, risk = ?, currency = ?, notional = ?,
               maturity = ?, hedged_pct = ?, display_json = ? WHERE id = ?""",
            (target["description"], target["hedged_kind"], target["relation"]["hedged"]["risk"],
             target["terms"]["currency"], str(target["eligible"]), target["maturity"].isoformat(),
             str(target["cover"]), json.dumps(display, ensure_ascii=False), target["relation"]["hedged"]["ref"]))
        conn.execute(
            """UPDATE instrument SET kind = ?, notional = ?, currency = ?, start_date = ?, end_date = ?,
               counterparty = ?, credit_rating = ?, is_derivative = ?, is_written_option = ?, description = ? WHERE id = ?""",
            (target["kind"], str(target["instrument_notional"]), target["terms"]["currency"],
             target["profile"]["start"], target["profile"]["end"], target["terms"]["counterparty"],
             target["terms"]["credit_rating"], 0 if target["kind"] == "non_derivative" else 1, 0,
             target["relation"]["instrument"]["description"], target["terms"]["contract_id"]))

        valuation = target["valuation"]
        old_val = plan["old_val"]
        if valuation["ready"]:
            # 同估值日就原地纠正；新估值日建立新的主估值并保留旧历史。
            same = (old_val is not None and str(old_val["as_of"]) == str(valuation["as_of"]) and
                    old_val["source"] == valuation["source"])
            if same:
                conn.execute(
                    """UPDATE valuation SET instrument_fv = ?, hedged_pv = ?, model = ?, source = ?,
                       is_primary = 1 WHERE id = ?""",
                    (valuation["instrument_fv"], valuation["hedged_pv"], valuation["model"],
                     valuation["source"], old_val["id"]))
            else:
                existing = conn.execute(
                    "SELECT id FROM valuation WHERE relation_id = ? AND as_of = ? AND source = ?",
                    (rid, valuation["as_of"], valuation["source"]),
                ).fetchone()
                if existing is None:
                    base_id = f"V-{rid}-{valuation['as_of']}"
                    vid, n = base_id, 1
                    while conn.execute("SELECT 1 FROM valuation WHERE id = ?", (vid,)).fetchone():
                        n += 1
                        vid = f"{base_id}-{n}"
                    conn.execute(
                        """INSERT INTO valuation (id, relation_id, as_of, instrument_fv, hedged_pv,
                           source, is_primary, model) VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
                        (vid, rid, valuation["as_of"], valuation["instrument_fv"],
                         valuation["hedged_pv"], valuation["source"], valuation["model"]))
                else:
                    vid = existing["id"]
                conn.execute("UPDATE valuation SET is_primary = 0 WHERE relation_id = ?", (rid,))
                conn.execute(
                    """UPDATE valuation SET instrument_fv = ?, hedged_pv = ?, model = ?, is_primary = 1 WHERE id = ?""",
                    (valuation["instrument_fv"], valuation["hedged_pv"], valuation["model"], vid))
        elif old_val is not None:
            # 上游还没通过验证时，不覆盖老估值金额，只同步模型名称。
            conn.execute("UPDATE valuation SET model = ? WHERE id = ?", (valuation["model"], old_val["id"]))

        conn.execute(
            """UPDATE bundle_link SET generation_id = ?, case_bundle_id = ?, derivatives_bundle_id = ?,
               report_bundle_id = ?, gaps_json = ?, imported_at = datetime('now') WHERE relation_id = ?""",
            (derivatives.get("generation_id"), case.get("bundle_id"), derivatives.get("bundle_id"),
             report.get("bundle_id") if report else None, json.dumps(gaps, ensure_ascii=False), rid))
        labels = "、".join(c["field"] for c in plan["changes"])
        service.add_audit(conn, user["name"], "同步上游变更", rid,
                          f"自动同步 {len(plan['changes'])} 项：{labels}；关系送回复核")
        updated.append({"relationId": rid, "status": "pending", "version": plan["version"],
                        "ratio": str(target["cover"]), "changes": plan["changes"]})

    _archive_upstream(conn, payload)
    conn.commit()
    if not updated:
        relations = []
        for plan in plans:
            row = plan["row"]
            relations.append({"relationId": row["id"], "ratio": row["ratio"], "status": row["status"]})
        return {"duplicate": True, "bundleId": f"HEDGE-{derivatives.get('task_id')}-{derivatives.get('generation_id')}",
                "taskId": derivatives.get("task_id"), "companyId": company_id,
                "status": "ALREADY_IMPORTED", "relations": relations,
                "updated": [], "gaps": gaps, "note": "新数据包未产生实质性变更"}
    return {"duplicate": False, "bundleId": f"HEDGE-{derivatives.get('task_id')}-{derivatives.get('generation_id')}",
            "taskId": derivatives.get("task_id"), "companyId": company_id,
            "status": "UPDATED_FOR_REVIEW",
            "relations": [{"relationId": u["relationId"], "ratio": u["ratio"], "status": u["status"]}
                          for u in updated],
            "updated": updated, "gaps": gaps,
            "note": "上游变更已自动同步，关系需重新复核"}


def export_bundle(conn: sqlite3.Connection, relation_ids: list[str] | None = None) -> dict:
    if relation_ids:
        placeholders = ",".join("?" for _ in relation_ids)
        links = conn.execute(
            f"SELECT * FROM bundle_link WHERE relation_id IN ({placeholders})", relation_ids
        ).fetchall()
    else:
        links = conn.execute("SELECT * FROM bundle_link ORDER BY relation_id").fetchall()

    if not links:
        raise BundleError("没有可导出的会计包")

    first = links[0]
    relations, gaps = [], []
    for link in links:
        data = service.get_relation(conn, link["relation_id"])
        gaps.extend(json.loads(link["gaps_json"] or "[]"))
        try:
            memo = documents.build_memo(conn, link["relation_id"])
            document = {"markdown": memo["markdown"], "validation": memo["validation"]}
        except Exception:
            document = None
            gaps.append(f"{link['relation_id']}：备忘录生成失败")

        relations.append({
            "relationId": data["id"],
            "hedgeType": data["type"],
            "designationDate": data["designatedAt"],
            "ratio": data["ratio"],
            "status": data["status"],
            "hedgedItem": data["hedged"],
            "instrument": data["instrument"],
            "effectiveness": data["tests"][0] if data["tests"] else None,
            "measurement": data["valuation"],
            "journals": data["entries"],
            "document": document,
        })

    return {
        "kind": "HedgeAccountingBundle",
        "schema_version": "0.1-draft",
        "bundle_id": f"HEDGE-{first['task_id']}-{first['generation_id']}",
        "task_id": first["task_id"],
        "company_id": first["company_id"],
        "as_of": relations[0]["designationDate"] if relations else None,
        "generation_id": first["generation_id"],
        "producer_node": "hedge_accounting",
        "case_bundle_id": first["case_bundle_id"],
        "derivatives_bundle_id": first["derivatives_bundle_id"],
        "report_bundle_id": first["report_bundle_id"],
        "rule_pack": first["rule_pack"],
        "status": "BLOCKED" if gaps else "READY_FOR_REVIEW",
        "relations": relations,
        "data_gaps": gaps,
    }
