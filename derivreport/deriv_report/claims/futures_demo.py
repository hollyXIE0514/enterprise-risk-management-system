"""Offline purchase-futures exercise. Only used for the explicitly scoped simulation."""
import re

from ..contracts.result import CHAPTER_TITLES


def titles():
    return {**CHAPTER_TITLES, "S07": "期货合约与盯市口径", "S08": "历史行情与情景设置",
            "S09": "采购现金流与套期效果", "S10": "剩余敞口和价格敏感性"}


def purchase_claims(view):
    run = view.pricing_result.run_id
    cov = view.coverage_check.run_id
    if view.contract_terms.instrument_type != "FUTURE" or not run or not cov:
        raise ValueError("采购期货仿真缺合约、盯市或覆盖率核验记录")
    texts = [
        "本报告用合成采购台账演练碳酸锂涨价对采购支出的影响。新增多头期货对应【notional_quantity】，"
        "占可指定数量的【eligible_ratio】。按合成结算价计算，期货端盈利【instrument_fv】，仍有【residual】承担价格波动。",
        "湖南裕能生产磷酸铁锂正极材料，碳酸锂是主要原料。仿真台账列示采购量【gross】，其中【locked】已经锁价。"
        "未锁价的【opened】中已有【existing】受到保护，余下【eligible】可供本次指定。上述数量仅用于演练。",
        "在销售价格不能同步调整的条件下，原料涨价会增加未锁价采购的支出，挤压加工毛利。"
        "已锁价部分不随本轮假设价格变化，已有保护也不重复计算。本次测算关注【eligible】的成本变化，未推算整家公司的利润。",
        "采购部门需要控制原料上涨造成的额外支出，财务部门还需留出追加保证金的资金。"
        "以采购总量为分母，新增合约覆盖【coverage_ratio】。会计测算仅以可指定量为分母，对应【eligible_ratio】，两者用途不同。",
        "比较其他企业的套保做法时，应先确认企业承担的是原料涨价风险还是产品跌价风险。"
        "即使同为采购方，合同定价周期和已有保护也会改变可覆盖数量。案例库没有给出可直接迁移到这笔采购的损失幅度，故不据此调整【notional_quantity】的演练规模。",
        "采购成本随原料价格上升，多头期货在结算价上涨时产生正向盯市变动。"
        "本次从【eligible】可指定量中选取【notional_quantity】演练，未对所有采购锁价。其余候选缺少适用性证据或行情，保持停估，不参与会计指定。",
        "以【entry_mark】作为起始结算价，以【end_mark】作为期末结算价。"
        "两者之差乘以合约数量【notional_quantity】，得到【instrument_fv】的盯市变动。"
        "同一金额只记一次，不能把期货盯市和工具价值变动相加。",
        "图中为估值日及以前的碳酸锂主力连续合约收盘价，仅用来观察历史波动。"
        "演练另用合成价格，以【entry_mark】为中心，以两次合成结算价之差为上下变动幅度。该情景不代表行情预测。",
        "表内只计算可指定量【eligible】的采购支出。假设采购价与期货价同幅变动，套期后支出等于原采购支出减去期货盈亏。"
        "价格下跌时，多头亏损会抵消部分采购节约。负的成本节约表示相对未对冲多付的金额。",
        "同幅变动假设下，新增合约把净价格敏感数量从【eligible】降至【residual】。"
        "若采购现货涨幅超过期货涨幅，实际成本增加额会高于表中同幅情景的估计。基差和期限错配需要另行监测。",
        "仿真指定部分的工具变动为【instrument_fv】，被套期项目对应变动为【hedged_pv】。两项只反映匹配部分。"
        "复核时需核对采购数量、交割月份与保证金资金安排。若采购计划缩减，应重新测算套期比率和剩余敞口。",
        "企业名称和业务背景用于识别案例。采购数量、合同和结算价均为仿真假设。"
        "情景计算忽略手续费、资金成本和基差变化，未覆盖真实持仓、成交条件或企业整体套保成效。"
        "报告中的【instrument_fv】仅用于本地会计流程验证。",
    ]
    result = []
    for index, text in enumerate(texts, 1):
        refs = []
        def replace(match):
            key = match[1]
            ref = (cov if key == "coverage_ratio" else run) + "." + key
            refs.append(ref)
            return "{{mr:" + ref + "}}"
        result.append(dict(section_id=f"S{index:02d}", claim_text=re.sub("【(.*?)】", replace, text),
                           anchor_refs=refs, claim_type="MODEL_RESULT", criticality="BLOCKING"))
    return result
