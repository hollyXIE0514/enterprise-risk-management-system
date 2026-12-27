"""Generate, verify and freeze research before the local publication graph runs."""
import re

from ..adapters.upstream_v3 import build_logical_view
from ..report_spec import SECTION_TITLE
from ..verify import semantic
from ..verify.numeric import find_raw_numbers
from ..render.terms import find_english_tokens
from . import comparison, debater
from .research_ai import adapt_guide
from .research import TITLES


def check_direction(text):
    """Reject explicit reversals of the two cash-flow signs in this synthetic case."""
    from simulation.online import FormatIssue
    for sentence in re.split(r"[。！？；]", text):
        if (re.search(r"销售(?:价格)?(?:先|已)(?:定价|锁定|锁价).{0,12}采购(?:价格)?(?:后|尚未|未)(?:定价|锁定|锁价)",sentence)
                and re.search(r"(?:原料|采购|价格|锂价)(?:价格)?(?:下跌|下降|回落).{0,8}(?:压缩利润|挤压毛利|抬高采购成本)",sentence)):
            raise FormatIssue("本案例销售已锁价、采购仍浮动时，原料上涨才挤压价差。请核对收支方向")
        if (re.search(r"(?:买入|多头)看跌",sentence)
                and re.search(r"(?:价值上升|盈利|正收益).{0,10}与销售端损失同向",sentence)):
            raise FormatIssue("买入看跌的正收益与销售收入下降的损益方向相反，可抵销部分损失")


def combine(base, additions):
    if set(additions) != set(SECTION_TITLE):
        raise ValueError("在线研究稿缺少小节")
    result = []
    for sid,title in SECTION_TITLE.items():
        result.extend(c for c in base if c["section"]==sid)
        for item in additions[sid]:
            result.append(dict(section_id=sid[:3],section=sid,subsection=title,
                               claim_text=item["text"],anchor_refs=item["refs"],
                               claim_type="MODEL_INTERPRETATION",criticality="BLOCKING",research_ai=True,
                               **({"evidence_text":item["source"]} if "source" in item else {})))
    return result


def _write(client, ch, guide, base, advice, correction):
    titles = {sid:title for sid,title in SECTION_TITLE.items() if sid.startswith(ch+".")}
    # Bind the two analyses to distinct, already verified source paragraphs.
    # The model never needs to transcribe a numeric placeholder or a source ID.
    risk = advice.get("riskcase")
    analysis = {k:v for k,v in advice.items() if k != "riskcase"}
    fields = {"S02": ("transmission",), "S03": ("transmission","gap"),
              "S04": ("requirement","labels","gap"), "S05": ("lesson","warning","gap")}
    if risk and ch in fields:
        analysis["风险研判"] = {k:risk[k] for k in fields[ch]}
    sources = {}
    for sid in titles:
        rows = [c for c in base if c["section"]==sid and c["anchor_refs"]]
        if len(rows)<2:
            raise ValueError("小节缺少配对底稿 "+sid)
        if risk and sid == "S05.1":
            sources[sid] = []
            for key in ("reference","caution"):
                anchor = "case:" + risk[key]["case_id"]
                matches = [c for c in rows if anchor in c["anchor_refs"]]
                if len(matches) != 1:
                    raise ValueError("案例与报告底稿不匹配")
                sources[sid].append(matches[0])
        else:
            sources[sid] = [rows[0],rows[-1]]
    notes = {sid:[c["claim_text"] for c in rows] for sid,rows in sources.items()}
    inputs = dict(chapter=ch, title=TITLES[ch], sections=titles, question=guide["chapter_guide"][ch]["question"],
                  structure=guide["structure_note"], notes=notes, analysis=analysis, revision=correction)
    instruction = (
        '为经营管理层撰写中文研究报告。每个小节的 notes 含两条底稿，按原顺序为每条底稿各写一段延伸分析。'
        '风险研判仅作写作线索，不能作为独立证据。案例对照按先借鉴、后警示的顺序写，不能推断实际业绩。'
        '每段只使用对应底稿与给定仿真背景，解释传导机制、成立条件、反例或具体核实方法。'
        '每段约一百二十至一百八十字。清晰简洁，避免复述原稿，区分假设和已知事实。'
        '不能推断字段大小、编造企业行为、行情、交易决定或投资建议。禁止无依据比较。'
        '注意现金流符号。近端销售怕跌，买入看跌的收益抵销部分收入损失。远端销售已经锁价，浮动采购涨价会压缩价差。'
        '正文只用中文，禁止抄写任何字段、占位符、编号、英文、数字、标题、列表或公式。'
        '底稿数值与引用由程序在原文保留。只输出一个 JSON 对象，sections 必须覆盖每个输入小节编号且仅出现一次。'
        '示例 {"sections":{"'+next(iter(titles))+'":["第一条底稿的延伸分析","第二条底稿的延伸分析"]}}。')

    def validate(data):
        from simulation.online import FormatIssue
        rows = data["sections"]
        if set(rows)!=set(titles):
            raise FormatIssue("请逐项填写这些小节编号 "+", ".join(titles))
        result = {}
        for sid, texts in rows.items():
            if not isinstance(texts,list) or len(texts)!=2 or len(set(texts))!=2:
                raise FormatIssue(sid+" 需要两个不同的段落，放入同一个数组")
            result[sid] = []
            for text, source in zip(texts,sources[sid]):
                text = "".join(text.strip().splitlines())
                if not 60 <= len(text) <= 360:
                    raise FormatIssue(sid+" 段落长度不符，每段写一百至一百八十个汉字")
                if (re.search(r"[A-Za-z0-9<>#{}\[\]【】]",text)
                        or find_raw_numbers(text) or find_english_tokens(text)):
                    raise FormatIssue(sid+" 正文内不可含阿拉伯数字、英文、占位符、方括号或编号")
                check_direction(text)
                result[sid].append(dict(text=text,refs=source["anchor_refs"],source=source["claim_text"]))
        return result

    return client.ask("DerivReport · "+TITLES[ch], instruction, inputs, validate, max_tokens=7000)


def _verify(client, view, pool, context):
    results = []
    for i in range(0,len(pool),10):
        group = pool[i:i+10]
        ids = {c["claim_id"] for c in group}

        def parse(data):
            items = semantic.SemanticBatch.model_validate(data).results
            if (len(items)!=len(ids) or {x.claim_id for x in items}!=ids
                    or any("verdict" not in x.model_fields_set or not x.reason.strip() for x in items)):
                raise ValueError("语义核查不完整")
            return [dict(claim_id=x.claim_id,verdict=x.verdict,reason=semantic._clean_reason(x.reason[:240]))
                    for x in items]

        results += client.ask(f"DerivReport · 引用核验 {i//10+1}/{(len(pool)+9)//10}",
            semantic.SYSTEM_PROMPT+' 返回 {"results":[{"claim_id":"原编号","verdict":"SUPPORTED 或 WEAK 或 UNSUPPORTED","reason":"中文原因"}]}。逐项核查，不遗漏。source_paragraph 是对应的上游底稿，连同 evidence 和 context 作为证据。条件性推论与直接矛盾应区分。',
            dict(context=context,claims=[dict(record,source_paragraph=c["evidence_text"])
                for record,c in zip(semantic.build_payload(group,view),group)]),parse,max_tokens=3000)
    return semantic.aggregate(results)


def _debate(client, pool):
    from ..graph.nodes.n3_debate import select_candidates
    candidates = select_candidates(pool,8)
    records = []
    for i in range(0,len(candidates),4):
        group = candidates[i:i+4]
        allowed = {c["claim_id"]:c["anchor_refs"] for c in group}

        def parse(data):
            rows = debater.DebateBatch.model_validate(data).results
            if len(rows)!=len(group) or {x.claim_id for x in rows}!=set(allowed):
                raise ValueError("反方审核缺失")
            for item in rows:
                if (len(item.turns)!=4 or {(t.round,t.side) for t in item.turns}!=
                        {(r,s) for r in (1,2) for s in ("pro","con")}):
                    raise ValueError("审核轮次缺失")
                for turn in item.turns:
                    if (not turn.anchors or not set(turn.anchors)<=set(allowed[item.claim_id])
                            or not {"verdict","impact"}<=turn.model_fields_set or not turn.point.strip()):
                        raise ValueError("辩论证据不符")
            return [dict(**x.model_dump(),engine="llm") for x in rows]

        records += client.ask("DerivReport · 反方审核 "+str(i//4+1),
            debater.SYSTEM_PROMPT+' anchors 仅用各自的 anchor_refs 原文。返回 {"results":[{"claim_id":"原编号",'
            '"turns":[{"round":1,"side":"pro","point":"论点","anchors":["引用"],"verdict":"SUPPORT",'
            '"impact":"MINOR","reason":"理由"}]}]}，每项四条 turns，round 为 1 和 2，每轮各含 pro 和 con。',
            dict(claims=group),parse,max_tokens=6400)
    return records


def prepare(client, a, b, advice, *, revision=None):
    from ..graph.nodes.n2_build_claims import _renumber
    view = build_logical_view(a,b)
    base = comparison.claims(view)
    guide = {"field_catalog":{"mr":{}, "fact":[]}}
    adapt_guide(guide,view)
    p = view.pricing_result.parameters
    proposal = next(r for r in p["rows"] if r["id"]==advice["candidate"])
    note = {k:advice[k] for k in ("need","reason","review")}
    if "riskcase" in advice:
        risk = advice["riskcase"]
        for key, use in (("reference","REFERENCEABLE"), ("caution","NOT_REFERENCEABLE")):
            if not any(row["case_id"] == risk[key]["case_id"] and row["use"] == use for row in p["peers"]):
                raise ValueError("风险研判选取的案例分类与报告底稿不符")
        note["riskcase"] = risk
    note.update(模型候选=proposal["label"],是否本次展示=proposal["id"]==p["focus"])
    if "recommendation" in p:
        note.update(推荐侧重=advice["priority"],备选=next((r["label"] for r in p["rows"]
                    if r["id"]==advice["backup"]),"无其他可行方案"))
    assessment = p.get("pricing_disclosure",{}).get("assessment")
    if assessment:
        note["本次展示方案定价研判"] = assessment
    additions = dict(revision["previous"]) if revision else {}
    if revision:
        for key, text in revision.get("edits", {}).items():
            sid, position = key.split(":")
            if (not 60 <= len(text) <= 360 or re.search(r"[A-Za-z0-9<>#{}\[\]【】]", text)
                    or find_raw_numbers(text) or find_english_tokens(text)):
                raise ValueError("人工研究段须为六十至三百六十个汉字，不可改写数值或引用")
            check_direction(text)
            additions[sid][int(position)]["text"] = text
    corrections = {}
    verified = {}
    for attempt in range(2):
        for ch in TITLES:
            if not attempt and revision and ch not in revision["targets"]:
                continue
            if not attempt or ch in corrections:
                feedback = [revision["note"]] if revision and not attempt else []
                additions.update(_write(client,ch,guide,base,note,corrections.get(ch,feedback)))
        pool = [c for c in _renumber(combine(base,additions)) if c.get("research_ai")]
        changed = [c for c in pool if not attempt or c["section_id"] in corrections]
        revised = _verify(client,view,changed,guide["structure_note"])
        verified.update({r["claim_id"]:r for r in revised["results"]})
        audit = semantic.aggregate([verified[c["claim_id"]] for c in pool])
        corrections = {}
        index = {c["claim_id"]:c for c in pool}
        for row in audit["results"]:
            if row["verdict"]=="UNSUPPORTED":
                claim = index[row["claim_id"]]
                corrections.setdefault(claim["section_id"],[]).append(claim["subsection"]+"请紧扣底稿，明确假设。核验意见："+row["reason"])
        if not corrections:
            break
        if revision and (revision["edits"] or not set(corrections).issubset(revision["targets"])):
            raise ValueError("语义核验未通过，已保留原稿。请核对章节 "+", ".join(corrections))
    if corrections:
        raise ValueError("语义核验仍有证据不支持的章节 "+", ".join(corrections))
    debate = _debate(client,pool)
    if any(debater.aggregate_verdict(row["turns"])=="FAIL" for row in debate):
        raise ValueError("反方审核发现证据冲突，停止发布")
    client.progress("DerivReport · 排版与发布核验")
    return dict(additions=additions,debate=debate,semantic=audit,usage=client.report(),
                advice={k:v for k,v in advice.items() if k!="usage"})
