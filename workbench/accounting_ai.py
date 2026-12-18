"""Optional language layer. No DB handle or tool executor is exposed to the model."""
import re

from simulation.online import Session, OnlineError, FormatIssue


def explain(context):
    client=Session()
    def validate(data):
        text=data.get("analysis")
        if (not isinstance(text,str) or not 30<=len(text)<=420
                or not re.fullmatch(r"[\u4e00-\u9fff，。；、：！？（）“”\s]+",text)
                or re.search(r"[零一二三四五六七八九十百千万亿两]+(?:元|吨|笔|手|条|倍|万|亿)|百分之|已(?:审核|过账|复核|批准|入账)|准则第",text)):
            raise FormatIssue("请仅用中文给出定性复核提示，不可生成数值、条款编号或审批结果")
        # The verdict and amounts appear only in the local evidence card.
        if any(term in text for term in ("应终止","需再平衡","测试通过","测试未通过","认定有效","关系有效","认定无效","立刻执行","直接过账")):
            raise FormatIssue("不下结论，不发操作命令。只写核实方法和待核材料")
        return text.strip()
    try:
        analysis=client.ask("套期会计 · 复核助手",
            '你是仿真账簿的只读复核助手。按问题撰写一段中文，围绕已给的测试条件和诊断提示解释原因和需核对的材料。'
            '测试条件为真表示满足。测试结论由本机另行展示，不要复述或推翻。不要由内部监控线直接推断结论。'
            '缺失的信息标为待核，不得假定合同细节、金额、币种、原因、记账或审批事实。'
            '不作交易建议，不代替会计判断，不进行任何操作。仅用中文，不写数字、英文、条款编号、列表或标题。'
            '返回 {"analysis":"约一百五十字的复核说明或所要求的草稿"}。',context,validate,max_tokens=750)
    except OnlineError as exc:
        raise ValueError(str(exc)) from None
    return dict(text=analysis,usage=client.report())
