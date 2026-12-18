"""Read-only answers for the current book. Remote writers receive enums only."""
from decimal import Decimal

from . import service, tools

TOPICS = {
    "test": "解释有效性测试，说明要复核的条件",
    "reserve": "解释储备与无效部分，指出核对顺序",
    "journal": "说明分录复核应检查哪些底稿",
    "alerts": "解释主要诊断信号和核对方法",
    "memo": "起草本期复核备忘录的分析段落",
    "disclosure": "起草供人工复核的披露说明片段",
}
KINDS = {"option":"期权","期权":"期权","futures":"期货","future":"期货","期货":"期货",
         "远期":"远期","forward":"远期","swap":"互换","互换":"互换"}
SIGNALS = {"ratio":"比率偏离","offset":"抵销不足","credit":"信用风险提示","ineffective":"无效部分较大",
           "document":"文件待核对","test":"本期缺测试记录","expired":"已到期","expiry":"临近到期","market":"行情待更新"}
RESULTS = {"terminate":"应终止","rebalance":"需再平衡","effective":"有效","ineffective":"无效"}


def facts(conn,user,relation_id,topic):
    if not isinstance(topic,str) or topic not in TOPICS or not isinstance(relation_id,str):
        raise ValueError("请选择关系和复核主题")
    # Use the same entity scope as bootstrap before calling a relation tool.
    allowed = service._relation_rows(conn,service._scope_for(conn,user))
    if not any(row["id"]==relation_id for row in allowed):
        raise PermissionError("该关系不在当前可见账簿内")
    def read(name):
        if tools.TOOLS[name]["method"] != "read":
            raise PermissionError("助手仅可查询")
        return tools.execute(conn,name,{"id":relation_id},user)["result"]
    rel = read("get_relation")
    report = read("get_report")
    eff,checks = report["effectiveness"],report["checks"]
    causes = rel["diagnosis"]["causes"]
    ended = rel["status"]=="terminated"
    conclusion = "已终止" if ended else eff["conclusion_label"]
    signals = [SIGNALS[x["code"]] for x in causes if x["code"] in SIGNALS]
    context = dict(问题=TOPICS[topic],工具=KINDS.get(rel["instrument"]["kind"],"其他工具"),
                   测试="已终止" if ended else RESULTS.get(eff["conclusion"],"待核对"),
                   诊断=signals)
    if not ended:
        context["测试条件"] = {label:eff[key] is True for label,key in (
            ("经济关系","economic"),("信用风险不占主导","credit_ok"),("比率检查","ratio_ok"))}
    val = rel["valuation"]
    def amount(number):
        return f"{Decimal(str(number)):,.2f} 元"
    entries = rel["entriesMeta"]
    lines = []
    def add(label,value,tab):
        lines.append(dict(label=label,value=value,tab=tab))
    if not ended:
        add("抵销比率",f'{Decimal(str(eff["offset"])):.2%}' if eff["offset"] is not None else "未测算","effectiveness")
        for note in eff["notes"]:
            add("测试说明",note,"effectiveness")
    if topic in ("test","memo","alerts"):
        for cause in (causes if topic=="alerts" else causes[:2]):
            add(cause["label"],cause["detail"],"effectiveness")
        if not causes and topic=="alerts":
            add("规则诊断","当前未发现预警","effectiveness")
    if topic in ("reserve","memo","disclosure","test"):
        if rel["type"] in ("cash_flow","net_investment"):
            add("账簿储备余额",amount(val["reserve"]),"accounting")
        add("有效部分",amount(val["effective"]),"accounting")
        add("无效部分",amount(val["ineffective"]),"accounting")
    if topic in ("journal","memo","disclosure","reserve"):
        add("凭证状态",entries["label"],"accounting")
        if not ended and checks["entry_count"]:
            add("引擎试算借方合计",amount(checks["debit_total"]),"accounting")
            add("引擎试算贷方合计",amount(checks["credit_total"]),"accounting")
            add("试算借贷核对","平衡" if checks["balanced"] else "不平衡","accounting")
        add("指定文件",rel["docStatus"],"docs")
    return (dict(id=relation_id,topic=topic,title=rel["instrument"]["desc"] or rel["name"],
                 conclusion=conclusion,lines=lines,tools=["get_relation","get_report"]),context)


def answer(conn,user,body,writer=None):
    if (not isinstance(body,dict) or set(body)!={"id","topic","online"} or type(body["online"]) is not bool):
        raise ValueError("请求字段不正确")
    result,context=facts(conn,user,body["id"],body["topic"])
    if body["online"]:
        if not writer:
            raise ValueError("本服务未启用在线解读，请使用本机账簿查询")
        result["analysis"]=writer(context)
    return result
