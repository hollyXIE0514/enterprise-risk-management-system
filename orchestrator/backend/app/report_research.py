"""Map verified portfolio inputs to typed report fields, without pricing again."""
from decimal import Decimal
from math import fsum, isclose
from statistics import fmean


def _pricing_disclosure(review, focus, p, put, primary):
    """One column per held structure. A collar is one net price, never two positions."""
    trials = review["comparisons"]["BASE"]
    book = p["pricing_disclosure"] = dict(version=review["version"], contracts=[], groups=[],
        has_futures=any(q["product_type"] == "FUTURE" for q in focus),
        market_status=review["market_validation"]["status"])
    root = "calculation.json#pricing_assessment/"
    for proposal in focus:
        leg = proposal["structure"]
        key = leg["quote_id"]
        record = review["by_quote"][key]
        if leg["product"] == "FUTURE":
            if record["selected"] != "LINEAR_FUTURE":
                raise ValueError("期货线性估值标识不符")
            continue
        models = record["models"]
        pre = "mark" + str(len(book["contracts"])) + "_"
        source = root + "by_quote/" + key
        item = dict(prefix=pre, quote_id=key, label=proposal["label"], selected=record["selected"],
                    methods={}, excluded=list(record["excluded"]), skipped=list(record.get("out_of_scope",{})),
                    sampling_noise=record.get("within_sampling_noise",False))
        book["contracts"].append(item)
        for model, mark in models.items():
            ref = source+"/models/"+model
            item["methods"][model] = list(dict.fromkeys(x["method"] for x in mark["legs"]))
            put(pre+model,mark["net"],"元/吨",source=ref+"/net")
            put(pre+model+"_se",mark["standard_error"],"元/吨",source=ref+"/standard_error")
        stats = record["dispersion"]
        if len(models) == 1 and stats is None:
            continue
        lo = min(models,key=lambda m:models[m]["net"])
        hi = max(models,key=lambda m:models[m]["net"])
        if (not stats or stats["min"] != models[lo]["net"] or stats["max"] != models[hi]["net"]
                or not isclose(stats["spread"],stats["max"]-stats["min"],abs_tol=1e-8)):
            raise ValueError("合约净价与换模区间不符")
        item.update(low=lo,high=hi)
        for name in ("min","max","spread","std"):
            put(pre+name,stats[name],"元/吨",source=source+"/dispersion/"+name)
        if stats["relative"] is not None:
            put(pre+"relative",stats["relative"],"ratio",2,"%",source+"/dispersion/relative")
        put(pre+"impact",stats["spread"]*leg["quantity_tonnes"],"元",source=source+"/dispersion/spread")

    premiums = [primary["net_paid_premium_budget_cny"]]
    for name, trial in trials.items():
        row = trial["options"][p["focus"]]
        pre = "swap" + str(len(book["groups"])) + "_"
        source = root+"comparisons/BASE/"+name
        book["groups"].append(dict(prefix=pre, name=name, switched=trial["switched"],
            partial=bool(trial["unavailable"]), issues=row["issues"], affected=bool(row["replaced_positions"])))
        for field, n in (("count",len(trial["replaced"])),("allowed",trial["eligible"]),
                         ("added",len(trial["added"])),("removed",len(trial["removed"])),
                         ("relative",trial["relative_changed"]),("positions",row["replaced_positions"])):
            put(pre+field,n,precision=0,source=source)
        for field in ("premium","peak"):
            put(pre+field,row[field],"元",2,"万元",source+"/options/"+p["focus"]+"/"+field)
        if row["replaced_positions"]:
            premiums.append(row["premium"])
    if len(premiums)>1:
        for name, value in (("min",min(premiums)),("max",max(premiums))):
            put("focus_premium_"+name,value,"元",source=root+"comparisons/BASE")
        spread = max(premiums)-min(premiums)
        put("focus_premium_spread",spread,"元",source=root+"comparisons/BASE")
        put("focus_swap_count",len(premiums)-1,precision=0,source=root+"comparisons/BASE")
        if premiums[0]>=0.01:
            put("focus_premium_ratio",spread/premiums[0],"ratio",3,"%",root+"comparisons/BASE")


def _dynamic_disclosure(result, p, put):
    evidence = result["dynamic_assessment"]
    focus = p["focus"]
    advice = result.get("advice") or {}
    priority = advice.get("dynamic_views",{}).get(focus)
    p["dynamic_hash"] = result["dynamic_hash"]
    periods = p["dynamic_windows"] = []
    for label,(end,w) in zip(("近端","远端"), sorted(evidence["plans"][focus].items())):
        prefix = "dyn_"+str(len(periods))+"_"
        root = "calculation.json#dynamic_assessment/plans/"+focus+"/"+end+"/"
        item = dict(label=label, end=end, prefix=prefix, priority=end==priority,
                    test=bool(advice.get("usage",{}).get("test")), missing=any(w["missing"].values()),
                    reversed=bool(w["reversals"]), amplified=bool(w["amplified"]))
        periods.append(item)
        def number(key, value, field, unit="吨", precision=2):
            if value is not None:
                put(prefix+key,value,unit,precision,source=root+field)
        number("before",w["before"],"before")
        number("current",w["current"]["net"],"current/net")
        number("gamma",w["max_gamma"],"max_gamma",precision=4)
        number("vega",w["max_vega"],"max_vega","元")
        adverse = w["adverse"]
        if adverse:
            number("adverse",adverse["net"],"adverse/net")
            put(prefix+"move",adverse["move"]/100,"ratio",0,"%",root+"adverse/move")
            number("vol",adverse["vol_pp"],"adverse/vol_pp","无量纲",0)
        cp = w["checkpoint"]
        if cp:
            item["checkpoint"] = cp["date"]
            item["growing"] = (cp.get("absolute_change") or 0)>0
            number("later",cp["points"][1]["net"],"checkpoint/points/1/net")


def enrich(case, bundle, result, a, b, val):
    calc = b["model_runs"][0]
    p, fields = calc["parameters"], calc["numeric_fields"]
    p.update(narrative_version="research-v3", contracts=[], peers=[], periods=[],
             source_date=case["riskcase_context"]["source_date"])
    def put(key, value, unit="无量纲", precision=2, display=None, source=None):
        if key in fields or value is None:
            raise ValueError("研究字段重复或缺失 " + key)
        vm = val(value, unit, display or unit, precision)
        if source:
            vm["source_ref"] = source
        fields[key] = vm
        return vm

    for key, source in (("spot", "spot_price"), ("future", "futures_price")):
        fields[key] = b["market_snapshot"][source]
    review = result.get("pricing_assessment")
    if review:
        trial = review["comparisons"]["BASE"].get("ALL_OPTIONS")
        p["pricing_hash"] = bundle["pricing_hash"]
        if trial:
            option = trial["options"][p["focus"]]
            p["pricing_check"] = dict(switched=bool(trial["switched"]), partial=bool(trial["unavailable"]),
                                      affected=bool(option["replaced_positions"]), feasible=not option["issues"])
            for name, value in (("common", trial["common"]), ("changed", trial["changed"]),
                                ("added", len(trial["added"])), ("removed", len(trial["removed"]))):
                put("pricing_"+name, value, "无量纲", 0)
            put("pricing_delta", option["theory_change"], "元", 2)
            extra = [t for k,t in review["comparisons"]["BASE"].items() if k not in ("OTC_COLLAR","ALL_OPTIONS")]
            if extra:
                p["pricing_check"]["extended"] = True
                put("pricing_groups", len(extra), "无量纲", 0)
                put("pricing_low", min(t["eligible"] for t in extra), "无量纲", 0)
                put("pricing_high", max(t["eligible"] for t in extra), "无量纲", 0)
                put("pricing_switch", sum(bool(t["switched"]) for t in extra), "无量纲", 0)
            if trial.get("barrier_check"):
                audit = trial["barrier_check"]
                p["pricing_check"]["barrier_integral"] = True
                put("pricing_integral_removed", len(audit["removed"]), "无量纲", 0)
                put("pricing_integral_added", len(audit["added"]), "无量纲", 0)
    # Only records actually admitted by the case bridge can enter the report.
    included = {x["case_id"] for x in a["top_cases"]}
    for record in case["case_records"]:
        cid = record["case_record_id"]
        if cid not in included:
            continue
        prefix = "peer" + str(len(p["peers"])) + "_"
        label = record["summary"].split("（")[0].removeprefix("案例 ").strip()
        p["peers"].append(dict(prefix=prefix, name=label, case_id=cid, use=record["adoption_class"]))
        for name in ("score", "c1", "c2"):
            item = record["indicators"][name]
            if item.get("value") is not None:
                put(prefix+name, item["value"], "ratio", 2, "%", item["provenance"]["reference_id"])
    if {x["case_id"] for x in p["peers"]} != included:
        raise ValueError("案例来源不完整")

    for fact in a["facts"]:
        fact["period"] = str(case["riskcase_context"]["year"])
    focus = [q for q in bundle["proposals"] if q["candidate_id"] == p["focus"]]
    if bool(focus) != (p["focus"] != "BASELINE"):
        raise ValueError("展示方案条款与编号不符")
    if review:
        _pricing_disclosure(review,focus,p,put,result["profiles"]["BASE"]["candidates"][p["focus"]])
    profile = result["profiles"]["BASE"]
    if result.get("dynamic_assessment"):
        _dynamic_disclosure(result,p,put)
    if profile.get("recommendation_id"):
        advice = result["advice"]
        if not (profile["recommendation_id"]==advice["candidate"] and
                profile["backup_id"]==advice["backup"] and
                p["focus"]==(p["selected"] or advice["candidate"])):
            raise ValueError("展示方案与推荐、人工指定不一致")
        main = advice["audit"][advice["candidate"]]
        if advice["version"] in ("CONSTRAINED_PORTFOLIO_V3","CONSTRAINED_PORTFOLIO_V4","CONSTRAINED_PORTFOLIO_V5"):
            option_ids = {k for k in profile["comparison_ids"] if any(
                leg["product"]!="FUTURE" for leg in profile["candidates"][k]["legs"])}
            if set(advice["pricing_views"])!=option_ids:
                raise ValueError("定价研判与展示方案不匹配")
            if p["focus"] in option_ids:
                p["pricing_disclosure"]["assessment"] = advice["pricing_views"][p["focus"]]
                p["pricing_disclosure"]["test"] = bool(advice["usage"].get("test"))
        p["recommendation"] = dict(primary=advice["candidate"],backup=advice["backup"],
            reference=profile["reference_id"],priority=advice["priority"],source=main["source"],
            dominated=bool(main["dominated_by"]),breached=bool(main["metrics"]["breaches"]),
            revised=bool(advice["previous"]))
        for key,value in (("structures",len(advice["designs"])), ("passes",advice["coverage"]["designed"]),
                          ("extras",advice["coverage"]["extra"]),("stronger",len(main["dominated_by"])),
                          ("rank",main["rank"])):
            put("ai_"+key,value,precision=0,source="calculation.json#advice")
    mapping = []
    for index, exposure in enumerate(bundle["exposures"]):
        period = exposure["maturity"]
        proposals = [q for q in focus if q["exposure_id"] == exposure["exposure_id"]]
        size = abs(Decimal(str(exposure["net_sensitive_tonnes"])))
        # A collar is one business position, even when it has two option legs.
        covered = sum(Decimal(str(q["structure"]["quantity_tonnes"])) for q in proposals)
        if not 0 <= covered <= size:
            raise ValueError("分期覆盖超过可指定量")
        key = ("near", "far")[index]
        p["periods"].append(dict(key=key, date=period, names=[q["label"] for q in proposals]))
        put(key+"_added", covered, "吨", 0)
        put(key+"_gap", size-covered, "吨", 0)
        if size:
            put(key+"_ratio", covered/size, "ratio", 2, "%")
        for proposal in proposals:
            if not proposal["components"]:
                raise ValueError("展示合约没有可核验的腿")
            mapping.append(dict(risk_id=exposure["exposure_id"], clause_field=proposal["proposal_id"],
                                rationale=proposal["label"]+"，对应"+period+"定价窗口"))
            for leg in proposal["components"]:
                if leg["expiry"] != period or leg["quantity_tonnes"] != proposal["structure"]["quantity_tonnes"]:
                    raise ValueError("合约期限或名义量与产品不符")
                prefix = "leg" + str(len(p["contracts"])) + "_"
                side = {"LONG":"BUY","SHORT":"SELL"}[leg["side"]]
                right = leg["right"]
                name = ("买入" if side=="BUY" else "卖出") + {"CALL":"看涨","PUT":"看跌","FUTURE":"期货"}[right]
                src = bundle["bundle_id"]+"#"+proposal["proposal_id"]+"/"+prefix
                def metric(key, value, unit="元/吨", precision=2):
                    return put(prefix+key, value, unit, precision, source=src)
                data = dict(prefix=prefix, name=name, product=proposal["label"], period=key,
                            expiry=period, model=leg["model"], settlement=leg["settlement"],
                            observations=leg.get("observation_dates",[]), barrier=leg.get("barrier_type"),
                            statuses={})
                p["contracts"].append(data)
                terms = dict(side=side, option_type=right, exercise_style=leg.get("exercise_style"),
                             settlement_type=leg["settlement"],
                             strike_price=metric("strike", leg.get("strike_cny_per_tonne",leg.get("entry_cny_per_tonne"))),
                             notional_quantity=metric("qty",leg["quantity_tonnes"],"吨",0),
                             premium_per_unit=metric("price",abs(leg["premium_per_tonne"])))
                metric("premium",leg["premium_per_tonne"])
                metric("theory",leg["model_value_per_tonne"])
                metric("forward",leg["valuation_inputs"]["forward"])
                if data["barrier"]:
                    metric("barrier",leg["barrier_cny_per_tonne"])
                    if leg.get("touch_rule")!="AT_OR_BEYOND" or data["barrier"] not in ("DOWN_IN","UP_IN"):
                        raise ValueError("未识别障碍观察方式")
                    data["triggered"] = {}
                    down = data["barrier"]=="DOWN_IN"
                    for scene in ("DOWN","UP","DOWN_THEN_UP","UP_THEN_DOWN"):
                        path = result["stress_paths"][scene][leg["series"]]
                        quotes = [path[result["dates"].index(day)] for day in data["observations"]]
                        extreme = min(quotes) if down else max(quotes)
                        barrier = leg["barrier_cny_per_tonne"]
                        data["triggered"][scene] = extreme<=barrier if down else extreme>=barrier
                        metric(scene+"_extreme",extreme)
                        metric(scene+"_end",path[result["dates"].index(period)])
                if data["observations"]:
                    metric("obs",len(data["observations"]),"无量纲",0)
                for g in ("delta","gamma","vega","theta","rho"):
                    item = leg.get("greeks",{}).get(g) or {}
                    data["statuses"][g] = item.get("status","UNAVAILABLE")
                    if item.get("status") in ("CHECKED","ANALYTIC") and item.get("position") is not None:
                        terms[g] = metric(g,item["position"],"吨" if g in ("delta","gamma") else "元",4)
                b["instrument"]["legs"].append(terms)
    b["design_rationale"]["clause_risk_mapping"] = mapping
    model = result["market_model"]
    if model["status"] == "READY":
        cal = model["calibration"]
        if cal["to"] > case["as_of"]:
            raise ValueError("校准资料越过估值日")
        p["calibration"] = [cal["from"],cal["to"]]
        put("pairs",cal["paired_residual_count"],precision=0)
        put("paths",model["path_counts"]["DECISION"],precision=0)
    for r in p["rows"]:
        pre = r["prefix"]
        for name, cap in (("peak","cap"),("premium","premium_cap")):
            put(pre+name+"_room",Decimal(fields[cap]["value"])-Decimal(fields[pre+name]["value"]),
                "元",2,"万元")

    _diagnostics(result, p, put)


def _diagnostics(result, p, put):
    profile = result["profiles"]["BASE"]
    focus = p["focus"]
    row = profile["candidates"][focus]
    indices = {date:i for i,date in enumerate(result["dates"])}

    def money(key, value):
        put(key, value, "元", 2, "万元", "calculation.json#profiles/BASE/"+focus)

    # Reconcile movements by business purpose with the original scenario result.
    legs = profile["business_legs"]
    fixed = fsum(x["fixed_cny"] for x in legs)
    money("fixed_margin",fixed)
    p["business"] = []
    for i, leg in enumerate(legs):
        pre = f"biz{i}_"
        basis = leg["price_basis"]
        p["business"].append(dict(prefix=pre, batch=leg["batch"], kind=leg["kind"], basis=basis))
        money(pre+"fixed", leg["fixed_cny"])
        if basis != "FIXED":
            put(pre+"qty",leg["sensitivity_tonnes"],"吨",2)
            put(pre+"days",len(leg["dates"]),precision=0)
            put(pre+"ref",leg["reference_cny_per_tonne"],"元/吨")
    for scene, path in result["stress_paths"].items():
        movement = dict(sales=0.,cost=0.,existing=0.)
        for leg in legs:
            basis = leg["price_basis"]
            if basis == "FIXED":
                continue
            group = {"浮动销售收入":"sales","浮动采购成本":"cost","已有期货":"existing"}[leg["kind"]]
            price = fmean(path[basis][indices[d]] for d in leg["dates"])
            movement[group] += leg["sensitivity_tonnes"] * (price-leg["reference_cny_per_tonne"])
        if not isclose(fixed+fsum(movement.values()),profile["stress_baseline"][scene],abs_tol=.005,rel_tol=0):
            raise ValueError("情景经营贡献归因不符 "+scene)
        for key, v in movement.items():
            money(scene+"_"+key,v)
    for key in ("worst_target_gap","max_loss","flat_cost"):
        money(key,row[key+"_cny"])
    p["worst_scene"] = row["worst_scenario"]
    p["moves"] = []
    for i, move in enumerate(profile["quantity_sensitivity"].get(focus,[])):
        pre = f"move{i}_"
        period = next(x["expiry"] for x in row["legs"] if x["series"] == move["series"])
        p["moves"].append(dict(prefix=pre,near=period==p["periods"][0]["date"],eligible=not move["issues"]))
        put(pre+"old",move["from_tonnes"],"吨",0)
        put(pre+"new",move["tonnes"],"吨",0)
        money(pre+"worst",move["worst_cny"])
        money(pre+"peak",move["peak_cny"])
        money(pre+"difference",move["worst_cny"]-row["worst_contribution_cny"])
        money(pre+"cash",move["peak_cny"]-row["peak_cny"])
    repeat = profile["holdouts"].get("RESAMPLED_HISTORY",{}).get(focus)
    if repeat:
        for pre, sample in (("main_",row),("repeat_",repeat)):
            for key in ("tail_shortfall","expected_cost","p95_liquidity"):
                money(pre+key,sample[key+"_cny"])
            for key in ("contribution_shortfall_frequency","liquidity_over_budget_frequency"):
                put(pre+key,sample[key],"ratio",2,"%")
