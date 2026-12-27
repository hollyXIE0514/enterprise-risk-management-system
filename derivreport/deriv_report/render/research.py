"""Portfolio exhibits shared by the editable document, HTML and print."""
from ..claims.comparison import NAMES
from ..claims.research import PRICE_NAMES
from ..contracts.doc_model import Block, Column, Row
from .doc_builder import mr_ref, text_segment, _comparison_table

CAPTIONS = {
    "S02":"业务链与两次定价窗口",
    "S03":"现货基差与价格顺序对经营结果的影响",
    "S04":"展示方案的预算占用和可用上限",
    "S05":"仿真案例相似度（仅作筛查）",
    "S06":"两期名义覆盖与未覆盖量",
    "S07":"参考远期价、执行或入场价与障碍水平",
    "S08":"估值日以前的碳酸锂期货主连行情",
    "S09":"七条固定路径下的经营贡献",
    "S10":"同路径下相对原有保护的贡献变化",
    "S11":"各压力情景的资金峰值与预算上限",
}
USE = {"REFERENCEABLE":"方法可借鉴","NOT_REFERENCEABLE":"警示对照","BACKGROUND":"背景参考"}
MODELS = {"BLACK76":"Black 期货期权解析式","CONDITIONAL_PATH_MONTE_CARLO":"条件路径模拟",
          "AMERICAN_FUTURES_TREE_300_STEPS":"美式期货树模型","LINEAR_FUTURE":"期货线性估值"}


def caption(view,ch):
    if ch=="S07" and not view.pricing_result.parameters["contracts"]:
        return "保留基准时的分期剩余敏感量"
    return CAPTIONS[ch]


def pricing_layout(paragraphs, exhibits):
    """Anchor exhibits to section and data references even with extra editorial paragraphs."""
    split = next(i for i,b in enumerate(paragraphs) if b.section_id=="S08.2")
    marks = [i for i,b in enumerate(paragraphs)
             if any((s.field or "").startswith("mark") for s in b.segments)]
    positions = {"tab_S08":split, "tab_S08_marks":min(marks,default=split),
                 "tab_S08_trials":max(marks,default=split)+1}
    ordered = paragraphs.copy()
    def location(exhibit):
        return 1 if exhibit.type=="figure" else positions[exhibit.table_id]
    for exhibit in sorted(exhibits,key=location,reverse=True):
        ordered.insert(location(exhibit),exhibit)
    return ordered


def add_exhibits(view, ch, owner, next_id, blocks):
    p = view.pricing_result.parameters
    keys = view.pricing_result.numeric_fields
    pre = next(r["prefix"] for r in p["rows"] if r["id"]==p["focus"])
    legs = p["contracts"]

    def num(key):
        return mr_ref("CALC-MULTI."+key,fmt="num") if key in keys else text_segment("未测")

    def table(title, headers, rows, widths=None, suffix=""):
        cols = [Column(key=f"c{i}", label=h, align="left" if i==0 else "right",
                       width=(widths or ["1fr"]*len(headers))[i]) for i,h in enumerate(headers)]
        body = [Row(row_id=f"R{i}",cells={c.key:[text_segment(x) if isinstance(x,str) else x]
                    for c,x in zip(cols, row, strict=True)}) for i,row in enumerate(rows,1)]
        if body:
            blocks.append(Block(block_id=next_id("B"), type="table", chapter_id=ch, table_id="tab_"+ch+suffix,
                owner_claim_id=owner, origin="system", caption=title, columns=cols, rows=body))

    if ch=="S01":
        table("决策摘要（万元）",["项目","展示方案","参照值","参照口径"],[
            ["最差经营贡献",num(pre+"worst"), num(next(r["prefix"] for r in p["rows"] if r["id"]=="BASELINE")+"worst"),"保留原有保护"],
            ["预付权利金占用",num(pre+"premium"),num("premium_cap"),"权利金上限"],
            ["新增资金峰值",num(pre+"peak"),num("cap"),"固定情景上限"]])
    elif ch=="S03":
        table("分期核对表（吨）",["窗口","不利方向","净敏感量","新增名义量","剩余量"],
              [[w["date"],"销售价跌" if w["key"]=="near" else "采购价涨",num(w["key"]),
                num(w["key"]+"_added"),num(w["key"]+"_gap")] for w in p["periods"]])
    elif ch=="S05":
        table("可比档案的口径与用途（仿真，百分比）",["档案主体","相似度","期末占比","期内占比","参照范围"],
              [[x["name"],*[num(x["prefix"]+k) for k in ("score","c1","c2")],USE[x["use"]]] for x in p["peers"]],
              ["2.3fr","0.9fr","1fr","1fr","1.2fr"])
    elif ch in ("S06","S09"):
        blocks.append(_comparison_table(view,next_id("B"),ch,owner))
    elif ch=="S07":
        table("逐腿条款与带符号单价（吨、元／吨）",["产品与方向","到期日","吨数","执行或入场","模型价值","模拟单价"],
              [[x["product"]+" · "+x["name"], x["expiry"],*[num(x["prefix"]+k) for k in ("qty","strike","theory","premium")]] for x in legs],
              ["1.65fr","1.22fr","0.6fr","1.24fr","1fr","1fr"])
    elif ch=="S08":
        table("模型与观察日历（仿真）",["工具","估值方法","合同观察日或结算安排"],
              [[x["product"]+" · "+x["name"],MODELS[x["model"]],"、".join(x["observations"]) or x["settlement"]] for x in legs],
              ["1.25fr","1fr","2fr"])
        review = p.get("pricing_disclosure", {})
        quotes = review.get("contracts", [])
        if quotes:
            rows = []
            for model,label in PRICE_NAMES.items():
                if not any(model in q["methods"] for q in quotes):
                    continue
                def price(q):
                    if model in q["methods"]:
                        return num(q["prefix"]+model)
                    return "未通过" if model in q["excluded"] else "不适用"
                adopted = all(model==q["selected"] for q in quotes)
                rows.append([label+("（采用）" if adopted else ""),*[price(q) for q in quotes]])
            table("展示方案逐模型理论净价（元／吨，未含点差）",["定价模型",*[q["label"] for q in quotes]],
                  rows,["1.8fr"]+["1fr"]*len(quotes),"_marks")
        trials = review.get("groups", [])
        if trials:
            labels = {**PRICE_NAMES,"ALL_OPTIONS":"正态 · 全部适用期权","OTC_COLLAR":"正态 · 仅场外领口"}
            rows = [["原仿真","—",num("allowed"),"—",num(pre+"premium"),num(pre+"peak"),"基准"]]
            for t in trials:
                k = t["prefix"]
                rows.append([labels[t["name"]],*[num(k+x) for x in ("count","allowed","relative","premium","peak")],
                             "改变" if t["switched"] else "不变"])
            table("全候选换模复核与展示方案资金占用（金额为万元）",
                  ["对照组","档数","可行数","相对名次变化数","权利金","资金峰值","首选"],
                  rows,["2.55fr",".64fr",".77fr","1.02fr",".89fr","1fr",".68fr"],"_trials")
    elif ch=="S10":
        table("逐腿局部敏感度（前两列为吨，后三列为元）",["方向","德尔塔","伽马","维加","西塔","利率敏感度"],
              [[x["product"]+" · "+x["name"],*[num(x["prefix"]+k) for k in ("delta","gamma","vega","theta","rho")]] for x in legs],
              ["1.52fr","1fr","1fr","1.1fr","1.1fr","1.1fr"])
    elif ch=="S11":
        table("复核职责与处置依据",["复核岗位","触发事项","需要留存的材料"],[
              ["业务部门","订单取消、改量或延期","调整前后的定价窗口与净敏感量"],
              ["资金部门","可用额度低于预计支付","到期现金日历、授信确认和替代安排"],
              ["风险岗位","基差异常或触及观察边界","行情来源、条款确认及重新估值记录"],
              ["会计岗位","关系变更或结算","指定文件、有效性测试和凭证依据"]],["1fr","2fr","2.5fr"])
    elif ch=="S12":
        table("资料截止日与使用边界",["材料","期间","用途"],[
            ["企业披露资料",p["source_date"],"企业画像和风险筛查"],
            ["估值与模拟合约",view.market_snapshot.as_of.isoformat(),"比较同一估值时点的方案"],
            *( [["残差校准"," 至 ".join(p["calibration"]),"研究资金分布，不决定方案排序"]] if "calibration" in p else []),
            ["期后回放","估值日后","仅用于隔离回放与会计演练"]],["1.35fr","1.8fr","2fr"])
    if ch in CAPTIONS:
        chart = "fig_"+ch.lower()
        blocks.append(Block(block_id=next_id("B"),type="figure",chapter_id=ch,chart_id=chart,
                            src="assets/"+chart+".svg",figure_caption=caption(view,ch),origin="system"))


def figure(view,ch):
    from .charts import plt, _to_data_uri, price_history
    if ch=="S08":
        return price_history(view)
    p = view.pricing_result.parameters
    fields = view.pricing_result.numeric_fields
    pre = next(r["prefix"] for r in p["rows"] if r["id"]==p["focus"])
    def n(key):
        return float(fields[key].value)
    ink,teal,gold = "#294464","#087e79","#b96f2d"
    fig,ax = plt.subplots(figsize=(8.4,3.45))
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0,labelsize=9,colors=ink,pad=6)
    ax.set_axisbelow(True)
    ax.grid(axis="x",color="#e1e9ee")
    if ch=="S02":
        ax.axis("off")
        for i,(title,key,desc) in enumerate([("销售联动","near","售价下跌压低回款"),("原料采购","far","原料上涨增加支出")]):
            y=.74-i*.48
            for x,txt in zip((.15,.5,.85),(title+"\n"+p["periods"][i]["date"],desc+"\n净敏感量 "+f"{n(key):g} 吨",
                                               "新增名义覆盖\n"+f"{n(key+'_added'):g} 吨")):
                ax.text(x,y,txt,ha="center",va="center",fontsize=11,color=ink,linespacing=1.7,
                        bbox=dict(boxstyle="round,pad=0.8",fc="#ecf6f5" if i==0 else "#edf2f9",ec="none"))
            for x in (.28,.64):
                ax.annotate("",xy=(x+.07,y),xytext=(x,y),arrowprops=dict(arrowstyle="->",color=teal,lw=1.6))
        return _to_data_uri(fig)
    def bars(labels,series,unit):
        y=list(range(len(labels)))
        for i,(name,values,color) in enumerate(series):
            height=.7/len(series)
            rects=ax.barh([j+(i-(len(series)-1)/2)*height for j in y],values,height*.86,label=name,color=color)
            if len(series)==1 or len(y)<=3:
                ax.bar_label(rects,fmt="%.2f",padding=4,color=ink,fontsize=9)
        ax.set_yticks(y,labels)
        ax.invert_yaxis()
        ax.axvline(0,color=ink,lw=.65)
        ax.margins(x=.24,y=.11)
        ax.set_xlabel(unit,color=ink,fontsize=9)
    if ch=="S04":
        bars(["权利金","资金峰值"],[(label,[n(k)/10000 for k in ks],c) for label,ks,c in [
            ("占用",[pre+"premium",pre+"peak"],teal),("上限",["premium_cap","cap"],ink)]],"万元")
    elif ch=="S05":
        peers=p["peers"]
        bars([x["name"] for x in peers],[("相似度",[n(x["prefix"]+"score")*100 for x in peers],teal)],"%")
    elif ch=="S06" or (ch=="S07" and not p["contracts"]):
        bars(["销售窗口","采购窗口"],[(name,[n(k+suffix) for k in ("near","far")],c) for name,suffix,c in
              [("已覆盖","_added",teal),("未覆盖","_gap",gold)]],"吨")
    elif ch=="S07":
        for key,name,c,symbol in [("forward","远期参考",ink,"o"),("strike","执行或入场",teal,"x"),("barrier","障碍水平",gold,"D")]:
            pairs=[(i,n(x["prefix"]+key)) for i,x in enumerate(p["contracts"]) if x["prefix"]+key in fields]
            if pairs:
                ax.scatter([price for i,price in pairs],[i for i,price in pairs],label=name,color=c,marker=symbol,s=70)
        ax.set_yticks(range(len(p["contracts"])),[x["product"]+" · "+x["name"] for x in p["contracts"]])
        ax.margins(x=.12,y=.28)
        ax.set_xlabel("元／吨")
        ax.ticklabel_format(axis="x",style="plain",useOffset=False)
    else:
        scenarios = [s for s in view.scenarios if ch!="S03" or s.conditional_label not in ("UP","DOWN","FLAT")]
        groups = {"S03":[("before","原有保护",ink),("after","展示方案",teal)],
                  "S09":[("before","原有保护",ink),("after","展示方案",teal)],
                  "S10":[("change","贡献变化",teal)],"S11":[("funding","资金峰值",teal)]}
        bars([NAMES[s.conditional_label] for s in scenarios],
             [(label,[float(s.numeric_fields[k].value)/10000 for s in scenarios],c) for k,label,c in groups[ch]],"万元")
        if ch=="S11":
            ax.axvline(n("cap")/10000,ls="--",color=gold,label="资金上限")
    ax.legend(frameon=False,loc="lower center",bbox_to_anchor=(.5,1),ncol=3)
    return _to_data_uri(fig)
