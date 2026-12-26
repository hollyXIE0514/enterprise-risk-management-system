"""Opt-in research drafting for verified workbench copies. Never checkpoint credentials."""
import os
import re
from collections import defaultdict

from ..config import settings
from ..report_spec import REPORT_SPEC, SECTION_TITLE
from .comparison import NAMES, TYPE
from .research import TITLES, enabled


def key_for_copy(state):
    if not (state.get("local_simulation") and state.get("workspace_copy") and
            state.get("research_ai") and state.get("report_type") == TYPE and
            re.fullmatch(r"REVIEW-\d{8}-\d{6}-\d{6}(?:-[a-z0-9]+)*-ai", state.get("task_id", ""))):
        raise ValueError("仅允许本人确认的独立研究稿使用模型")
    key = os.environ.get("WORKBENCH_RESEARCH_KEY", "")
    if not key:
        raise RuntimeError("模型写作未启用，请检查工作台启动设置")
    return key


def writing_key(state):
    """独立研究稿走工作台专用密钥，主链路写作走已配置的模型密钥，其余返回空串。"""
    if state.get("research_ai"):
        return key_for_copy(state)
    if not (state.get("online_mode") and state.get("model_writing")):
        return ""
    return (settings.DEEPSEEK_API_KEY or os.environ.get("WORKBENCH_MODEL_KEY") or "").strip()


def adapt_guide(guide, view):
    p = view.pricing_result.parameters
    focus = next(r["prefix"] for r in p["rows"] if r["id"]==p["focus"])
    legs = "、".join(x["prefix"] + ("近端" if x["period"]=="near" else "远端")
                    + x["product"] + x["name"] for x in p["contracts"]) or "无新增合约"
    scenarios = "、".join(s.run_id+"为"+NAMES[s.conditional_label] for s in view.scenarios)
    note = ("湖南裕能碳酸锂合成台账。近端销售怕跌，远端采购怕涨。基准保留原有期货。"
            "展示项字段前缀为"+focus+"，组成如下。"+legs+"。"+
            ("仅作比较，尚未选择。" if not p["selected"] else "仅为仿真选择。")+
            "最差经营贡献情景为"+NAMES[p["worst_scene"]]+"。"+scenarios+
            "。before 为原有贡献，after 为展示项贡献，change 为两者之差，funding 为新增资金峰值。"
            "固定压力决定资格与排序。"+("模拟抽样仅作复核。" if p["model"]=="READY" else "本轮没有随机模拟。")+
            "案例仅供筛查。不得假设成交通知、真实公司事件或具体行情。不得推断目录中数值的大小或排序。"
            "基础稿已列测算，补充反例、业务原因和可检验的失效条件。每段仅用本节所需的证据。")
    guide["require_subsections"] = True
    guide["structure_note"] = note
    # Peer numeric indicators have dedicated model fields. Dotted case IDs are not fields.
    guide["field_catalog"] = {"mr":guide["field_catalog"]["mr"],"fact":guide["field_catalog"]["fact"]}
    guide["chapter_guide"] = {
        ch.chapter_id:dict(title=TITLES[ch.chapter_id], sections=[s.title for s in ch.sections],
                           question="。".join(q for s in ch.sections for q in s.must_answer))
        for ch in REPORT_SPEC
    }


def chapter_complete(chapter, claims):
    titles = {title for sid,title in SECTION_TITLE.items() if sid.startswith(chapter+".")}
    covered = set()
    for c in claims:
        if c["section_id"] != chapter:
            return False
        if c.get("role")=="lead" or c["claim_type"]=="DISCLAIMER":
            continue
        section = next((title for title in titles if title in (c.get("subsection") or "")), None)
        if not section:
            return False
        covered.add(section)
    return titles == covered


def enhance(state, view, base, build):
    if not enabled(view):
        raise ValueError("旧版材料缺少研究所需字段")
    key = writing_key(state)
    if not key:
        raise RuntimeError("未配置模型写作密钥，请检查工作台 .env 或启动环境")
    targets = set(state.get("review_targets") or [])
    if targets.difference(TITLES):
        raise ValueError("未知重写章节")
    previous = [c for c in state.get("claims", []) if c.get("research_ai")]
    feedback = re.sub(r"\d+(?:[.,]\d+)*", "〔数值略〕", state.get("review_feedback") or "")
    written = build(state["writing_guide"], feedback=feedback, targets=sorted(targets),
                    previous=previous, task_id=state["task_id"], api_key=key)
    additions = defaultdict(list)
    for claim in written or []:
        ch = claim["section_id"]
        if claim["claim_type"]=="DISCLAIMER" or ch not in TITLES:
            continue
        title = (claim.get("subsection") or "").strip()
        ids = [sid for sid in SECTION_TITLE if sid.startswith(ch+".")]
        section = next((sid for sid in ids if SECTION_TITLE[sid] in title), None)
        if claim.get("role")=="lead":
            section = ids[0]
        if not section:
            raise ValueError("模型未按研究小节输出 "+ch)
        additions[section].append(dict(claim,section=section,subsection=SECTION_TITLE[section],research_ai=True))
    missing = [s for s in SECTION_TITLE if not any(c.get("role")!="lead" for c in additions[s])]
    if missing:
        raise ValueError("模型研究稿缺少小节，请检查模型响应或预算后重试 "+", ".join(missing))
    result = []
    for sid in SECTION_TITLE:
        result.extend(c for c in additions[sid] if c.get("role")=="lead")
        result.extend(c for c in base if c["section"]==sid)
        result.extend(c for c in additions[sid] if c.get("role")!="lead")
    return result
