"""精炼版在线研究稿（工作台在线模式）：会话驱动的逐章扩写 + 语义核验 + 反方审核。

与详细版 claims/live.py 产出同构的 online_research：
- additions：{小节编号: [{text, refs, source}]}，只覆盖各章第一个有锚点小节；
- semantic / debate / usage / advice 字段与详细版一致，供 N2/N3/N5/归档核验复用。
"""

from __future__ import annotations

import re

from ..adapters.upstream_v3 import build_logical_view
from ..report_spec import (
    LITE_CHAPTER_QUESTIONS,
    LITE_CHAPTER_TITLES,
    LITE_SECTION_TITLE,
)
from ..verify import semantic
from ..verify.numeric import find_raw_numbers
from ..render.terms import find_english_tokens
from . import debater, lite
from .live import _debate, _verify, check_direction

LITE_STRUCTURE_NOTE = (
    "本报告为精炼版模板（封面方案要素卡＋八章）。八章依次为：结论先行、风险画像与矛盾定位、"
    "工具与基准数据、采购/对冲模式再比较、方案结构与成本优化、报价明细、全价格区间情景模拟、"
    "备选方案对比。结论先行，禁止把主推方案讲三遍；数值一律由系统回填。"
)


def target_sections(base: list[dict]) -> dict[str, dict]:
    """每章第一个有锚点的底稿小节（在线扩写的覆盖面）。"""
    out: dict[str, dict] = {}
    for ch in LITE_CHAPTER_TITLES:
        first = next((sid for sid in LITE_SECTION_TITLE if sid.startswith(ch + ".")), None)
        if not first:
            continue
        rows = [c for c in base if c.get("section") == first and c.get("anchor_refs")
                and c.get("claim_type") != "DISCLAIMER"]
        if rows:
            out[first] = rows[0]
    return out


def combine(base: list[dict], additions: dict) -> list[dict]:
    expected = set(target_sections(base))
    if set(additions) != expected:
        missing = expected - set(additions)
        extra = set(additions) - expected
        raise ValueError("在线研究稿小节不符" + ("；缺少 " + "、".join(sorted(missing)) if missing else "")
                         + ("；多余 " + "、".join(sorted(extra)) if extra else ""))
    result: list[dict] = []
    for sid, title in LITE_SECTION_TITLE.items():
        result.extend(c for c in base if c.get("section") == sid)
        for item in additions.get(sid, []):
            result.append(dict(
                section_id=sid[:3], section=sid, subsection=title,
                claim_text=item["text"], anchor_refs=item["refs"],
                claim_type="MODEL_INTERPRETATION", criticality="BLOCKING",
                research_ai=True,
                **({"evidence_text": item["source"]} if "source" in item else {}),
            ))
    return result


def _write(client, ch: str, base: list[dict], advice: dict, correction):
    from simulation.online import FormatIssue

    targets = target_sections(base)
    titles = {sid: t for sid, t in LITE_SECTION_TITLE.items()
              if sid.startswith(ch + ".") and sid in targets}
    if not titles:
        return {}
    sources = {sid: targets[sid] for sid in titles}
    notes = {sid: [sources[sid]["claim_text"]] for sid in titles}
    analysis = {k: v for k, v in advice.items() if k not in ("usage", "riskcase")}
    inputs = dict(
        chapter=ch,
        title=LITE_CHAPTER_TITLES[ch],
        sections=titles,
        question=LITE_CHAPTER_QUESTIONS[ch],
        structure=LITE_STRUCTURE_NOTE,
        notes=notes,
        analysis=analysis,
        revision=correction,
    )
    instruction = (
        "为经营管理层撰写精炼版研究报告的延伸分析。每个小节的 notes 含一条底稿，"
        "为该底稿写一段延伸分析，不要另写结论段。每段约一百至一百六十个汉字。"
        "只使用对应底稿与给定仿真背景，解释传导机制、成立条件、反例或具体核实方法；"
        "不重复底稿原句，不推断字段大小，不编造企业行为、行情、交易决定或投资建议，"
        "避免无依据比较。注意现金流符号：近端销售怕跌，买入看跌的收益抵销部分收入损失；"
        "远端销售已经锁价，浮动采购涨价会压缩价差。"
        "正文只用中文，禁止抄写任何字段、占位符、编号、英文、数字、标题、列表或公式。"
        "只输出一个 JSON 对象，sections 必须覆盖每个输入小节编号且仅出现一次。"
        '示例 {"sections":{"' + next(iter(titles)) + '":["延伸分析段落"]}}。'
    )

    def validate(data):
        rows = data.get("sections") if isinstance(data, dict) else None
        if not isinstance(rows, dict) or set(rows) != set(titles):
            raise FormatIssue("请逐项填写这些小节编号 " + "、".join(titles))

        def paragraphs(sid, value):
            # 模型常把“机制 / 条件 / 核实方法”拆成多段；兼容字符串、单键对象与多段数组，
            # 避免因表达形式差异丢弃已合格的中文内容。
            if isinstance(value, str):
                value = [value]
            elif isinstance(value, dict):
                for key in ("text", "content", "analysis", "paragraph", "value"):
                    if key in value:
                        return paragraphs(sid, value[key])
                raise FormatIssue(sid + ' 需要中文字符串数组（如 ["延伸分析段落"]），不要返回对象')
            if not isinstance(value, list):
                raise FormatIssue(sid + ' 需要中文字符串数组（如 ["延伸分析段落"]），当前类型不符')
            parts = []
            for item in value:
                if isinstance(item, dict):
                    for key in ("text", "content", "analysis", "paragraph", "value"):
                        if isinstance(item.get(key), str):
                            item = item[key]
                            break
                    else:
                        item = ""
                if isinstance(item, str):
                    text = "".join(item.strip().splitlines())
                    if text:
                        parts.append(text)
            if not parts:
                raise FormatIssue(sid + ' 数组中没有有效的延伸分析段落，请放入一至四段纯中文字符串')
            if len(parts) > 4:
                raise FormatIssue(sid + f" 返回了 {len(parts)} 段，请合并为不超过四段后再输出")
            return parts

        result = {}
        for sid, texts in rows.items():
            result[sid] = []
            src = sources[sid]
            for text in paragraphs(sid, texts):
                if not 60 <= len(text) <= 360:
                    raise FormatIssue(sid + " 段落长度不符，每段写一百至一百六十个汉字")
                if (re.search(r"[A-Za-z0-9<>#{}\[\]【】]", text)
                        or find_raw_numbers(text) or find_english_tokens(text)):
                    raise FormatIssue(sid + " 正文内不可含阿拉伯数字、英文、占位符、方括号或编号")
                check_direction(text)
                result[sid].append(dict(text=text, refs=src["anchor_refs"], source=src["claim_text"]))
        return result

    return client.ask("DerivReport · 精炼版 · " + LITE_CHAPTER_TITLES[ch], instruction, inputs,
                      validate, max_tokens=3000)


def prepare(client, a, b, advice, *, revision=None):
    from ..graph.nodes.n2_build_claims import _renumber

    view = build_logical_view(a, b)
    base = lite.claims(view, report_type="SYNTHETIC_MULTIBATCH")
    targets = target_sections(base)
    note = {k: advice.get(k) for k in ("need", "reason", "review") if k in advice}
    p = view.pricing_result.parameters
    proposal = next(r for r in p["rows"] if r["id"] == advice.get("candidate", p.get("focus")))
    note["模型候选"] = proposal["label"]
    note["是否本次展示"] = proposal["id"] == p.get("focus")
    additions = {sid: [dict(x) for x in items] for sid, items in (revision["previous"] if revision else {}).items()}
    if revision:
        for key, text in revision.get("edits", {}).items():
            sid, position = key.split(":")
            if (not 60 <= len(text) <= 360 or re.search(r"[A-Za-z0-9<>#{}\[\]【】]", text)
                    or find_raw_numbers(text) or find_english_tokens(text)):
                raise ValueError("人工研究段须为六十至三百六十个汉字，不可改写数值或引用")
            check_direction(text)
            additions[sid][int(position)]["text"] = text
    corrections: dict[str, list[str]] = {}
    verified: dict[str, dict] = {}
    audit = None
    for attempt in range(2):
        for ch in LITE_CHAPTER_TITLES:
            if not attempt and revision and ch not in revision["targets"]:
                continue
            if not attempt or ch in corrections:
                feedback = [revision["note"]] if revision and not attempt else []
                additions.update(_write(client, ch, base, note, corrections.get(ch, feedback)))
        pool = [c for c in _renumber(combine(base, additions)) if c.get("research_ai")]
        changed = [c for c in pool if not attempt or c["section_id"] in corrections]
        revised = _verify(client, view, changed, LITE_STRUCTURE_NOTE)
        verified.update({r["claim_id"]: r for r in revised["results"]})
        audit = semantic.aggregate([verified[c["claim_id"]] for c in pool])
        corrections = {}
        index = {c["claim_id"]: c for c in pool}
        for row in audit["results"]:
            if row["verdict"] == "UNSUPPORTED":
                claim = index[row["claim_id"]]
                corrections.setdefault(claim["section_id"], []).append(
                    claim["subsection"] + "请紧扣底稿，明确假设。核验意见：" + row["reason"])
        if not corrections:
            break
        if revision and (revision["edits"] or not set(corrections).issubset(revision["targets"])):
            raise ValueError("语义核验未通过，已保留原稿。请核对章节 " + "、".join(corrections))
    if corrections:
        raise ValueError("语义核验仍有证据不支持的章节 " + "、".join(corrections))
    debate = _debate(client, pool)
    if any(debater.aggregate_verdict(row["turns"]) == "FAIL" for row in debate):
        raise ValueError("反方审核发现证据冲突，停止发布")
    client.progress("DerivReport · 排版与发布核验")
    return dict(additions=additions, debate=debate, semantic=audit, usage=client.report(),
                advice={k: v for k, v in advice.items() if k != "usage"})
