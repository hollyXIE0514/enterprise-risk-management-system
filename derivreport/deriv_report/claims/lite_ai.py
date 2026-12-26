"""精炼版在线扩写（主链路模型写作 / 通用类型 LLM 路径）。

在确定性八章底稿之上，为每章第一个有锚点的小节补写一段延伸分析：
- 只写中文、不写数字/占位符/英文/编号；
- 不重复底稿结论，只解释传导机制、成立条件或核实方法；
- 锚点与底稿一致（由代码绑定），供 N5 语义核验。
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from ..config import settings
from ..report_spec import (
    LITE_CHAPTER_QUESTIONS,
    LITE_CHAPTER_TITLES,
    LITE_SECTION_TITLE,
    LITE_SPEC,
)
from ..render.terms import find_english_tokens
from ..verify.numeric import find_raw_numbers

_SYSTEM = (
    "你是中文衍生品与大宗商品风险管理研究编辑，按精炼版模板（八章：结论先行、风险画像与矛盾定位、"
    "工具与基准数据、采购/对冲模式再比较、方案结构与成本优化、报价明细、全价格区间情景模拟、"
    "备选方案对比）为经营管理层补写延伸分析。只写中文，禁止出现阿拉伯数字、英文缩写、占位符、"
    "编号、列表或标题；不编造企业与行情事实，不给出投资建议或交易指令。"
)


class LiteParagraphs(BaseModel):
    paragraphs: dict[str, str] = Field(default_factory=dict)


def writing_key(state: dict) -> str:
    """工作台主链路使用已配置的模型密钥；独立研究稿用专用密钥。"""
    if state.get("research_ai"):
        from .research_ai import key_for_copy

        return key_for_copy(state)
    is_multi = state.get("report_type") == "SYNTHETIC_MULTIBATCH"
    if is_multi and not state.get("model_writing"):
        return ""
    return (settings.DEEPSEEK_API_KEY or os.environ.get("WORKBENCH_MODEL_KEY") or "").strip()


def _sections_for(chapter_id: str) -> list[str]:
    return [f"{chapter_id}.{s.key.split('.')[-1]}" for chapter in LITE_SPEC
            if chapter.chapter_id == chapter_id for s in chapter.sections[:1]]


def _anchored_sections(base: list[dict], chapter_id: str) -> dict[str, list[dict]]:
    """每章取第一个有锚点底稿的小节（在线扩写面）。"""
    out: dict[str, list[dict]] = {}
    for sid in _sections_for(chapter_id):
        rows = [c for c in base if c.get("section") == sid and c.get("anchor_refs")
                and c.get("claim_type") != "DISCLAIMER"]
        if rows:
            out[sid] = rows[:2]
    return out


def _build_prompt(chapter_id: str, notes: dict[str, str], feedback: str, advice: str) -> str:
    sections = "、".join(notes)
    notes_text = "\n".join(f"【{sid}】{text}" for sid, text in notes.items())
    fb = f"\n【上一版被审核驳回，请针对性改进】\n{feedback}\n" if feedback.strip() else ""
    clue = f"\n【方案背景提示（仅作线索，不引用其中数字）】{advice}\n" if advice else ""
    return (
        f"【本章任务】{chapter_id} {LITE_CHAPTER_TITLES.get(chapter_id, '')}\n"
        f"要回答的问题：{LITE_CHAPTER_QUESTIONS.get(chapter_id, '')}\n"
        f"需要补写延伸分析的小节：{sections}\n"
        f"每个小节在对应底稿之后各写一段延伸分析，约一百至一百四十个汉字。\n"
        f"写作要求：承接底稿结论，解释传导机制、成立条件、反例或具体核实方法；"
        f"不重复底稿原句，不推断数值大小，不编造企业行为与行情，不写投资建议。"
        f"正文只用中文，不得出现阿拉伯数字、英文字母、占位符、括号编号或列表。\n"
        f"【底稿】\n{notes_text}{clue}{fb}\n"
        f"【输出契约】只返回 JSON 对象：{{\"paragraphs\": {{小节编号: \"段落\"}}}}，"
        f"键名仅限：{sections}。"
    )


def enhance(state: dict, view, base: list[dict], *, feedback: str = "") -> list[dict]:
    """在底稿上追加模型扩写段落；无密钥或调用失败时原样返回底稿。"""
    key = writing_key(state)
    if not key:
        raise RuntimeError("未配置模型写作密钥，请检查工作台 .env 或启动环境")

    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_deepseek import ChatDeepSeek

    from .live import check_direction

    multi = state.get("report_type") == "SYNTHETIC_MULTIBATCH"
    targets = set(state.get("review_targets") or [])
    if targets and targets.difference(LITE_CHAPTER_TITLES):
        raise ValueError("未知重写章节")

    # 同一小节再次扩写时，先移除旧的模型段，避免重复
    clean_base = [c for c in base if not c.get("research_ai")]
    advice = ""
    live = (view.pricing_result.parameters or {}).get("online_research") or {}
    if live.get("advice"):
        adv = live["advice"]
        advice = "；".join(str(adv.get(k, "")) for k in ("need", "reason", "review") if adv.get(k))
    feedback = re.sub(r"\d+(?:[.,]\d+)*", "〔数值略〕", feedback or "")

    model = ChatDeepSeek(
        model=settings.DEEPSEEK_MODEL,
        base_url=settings.DEEPSEEK_BASE_URL,
        api_key=key,
        timeout=settings.DEEPSEEK_TIMEOUT,
        max_tokens=3000,
    )
    structured = model.with_structured_output(LiteParagraphs, include_raw=True)

    additions: list[dict] = []
    for chapter_id in LITE_CHAPTER_TITLES:
        if targets and chapter_id not in targets:
            continue
        anchors = _anchored_sections(clean_base, chapter_id)
        if not anchors:
            continue
        notes = {sid: rows[0]["claim_text"] for sid, rows in anchors.items()}
        prompt = _build_prompt(chapter_id, notes, feedback, advice)
        parsed = None
        last_error = ""
        for attempt in range(2):
            try:
                started = time.perf_counter()
                result = structured.invoke([SystemMessage(content=_SYSTEM), HumanMessage(content=prompt)])
                body = result.get("parsed") if isinstance(result, dict) else result
                if body is None:
                    raise ValueError("结构化输出为空")
                rows = body.paragraphs if hasattr(body, "paragraphs") else dict(body or {})
                if set(rows) != set(anchors):
                    raise ValueError("小节覆盖不完整")
                for sid, text in rows.items():
                    text = "".join(str(text).strip().splitlines())
                    if not 60 <= len(text) <= 260:
                        raise ValueError(f"{sid} 段落长度不符")
                    if (re.search(r"[A-Za-z0-9<>#{}\[\]【】]", text)
                            or find_raw_numbers(text) or find_english_tokens(text)):
                        raise ValueError(f"{sid} 含数字、英文或符号")
                    if multi:
                        check_direction(text)
                parsed = {sid: "".join(str(v).strip().splitlines()) for sid, v in rows.items()}
                break
            except Exception as exc:  # 含校验失败与网络失败
                last_error = str(exc)
                prompt = prompt + f"\n【上一版不合格】{last_error}，请重写全部小节。"
        if parsed is None:
            # 模型写作失败不阻断出稿：保留确定性底稿（由 N5 规则继续约束）
            continue
        for sid, text in parsed.items():
            source = anchors[sid][0]
            additions.append({
                "section_id": chapter_id,
                "section": sid,
                "subsection": LITE_SECTION_TITLE.get(sid, ""),
                "claim_text": text,
                "anchor_refs": list(source.get("anchor_refs") or []),
                "claim_type": "MODEL_INTERPRETATION",
                "criticality": "BLOCKING",
                "role": "body",
                "research_ai": True,
                "evidence_text": source.get("claim_text", ""),
            })
    return clean_base + additions
