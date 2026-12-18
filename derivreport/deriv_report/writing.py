"""deriv_report/writing.py：报告写作规范（去AI化 + 章节结构）。

章节结构从 `report_spec.py` 派生；本文件只保留「语言规范」与「派生出的写作指南」。
"""

from __future__ import annotations

from .report_spec import REPORT_SPEC

# 去AI化写作规则（prompt 注入，压缩自《去AI化写作 Skill》）
DE_AI_RULES = """写作规范（逐条遵守）：
1. 每小节至少两段，每段至少三句，按中心句、数据展开、收束组织。
2. 少用破折号、双引号、冒号；能用句号断句就不用符号，标题中的必要冒号除外。
   每段冒号不超过 1 个。
3. 数据替代形容词：写具体数字和单位，不写"显著""大幅""充分""有效"。
4. 正面陈述：少用"不是……而是……""并非……而是……"，直接给判断。
5. 结论带条件和边界：写清适用条件、代价和剩余风险，不写绝对判断。
6. 禁用空泛词与黑话：进行、开展、实现、提升、优化、加强、完善、推动、促进、
   构建、打造、形成、赋能、助力、落地、打通、对齐、拉齐、抓手、载体、体系、
   生态、矩阵、链路、维度、层面、视角、逻辑、颗粒度、痛点、场景、组合拳、
   护城河、闭环、值得注意、需要强调、换言之、由此可见、综上所述。
7. 金融数字必须勾稽正确：覆盖率等于名义量除以外部采购量；对冲后现金流
   等于未对冲现金流加权利金减期权赔付；盈亏平衡价等于执行价加净权利金。
8. 术语一律用中文专业名词：现货价、期货价、历史波动率、隐含波动率、德尔塔、
   伽马、维加、西塔、基差、权利金；正文不得出现 spot_price、HV、IV、Delta 等
   英文字段名或缩写，也不得把字段名当作术语直接搬运。"""

# 每章写作指南：核心问题 + 二级小节标题（从 spec 派生）
CHAPTER_GUIDE: dict[str, dict] = {
    chapter.chapter_id: {
        "title": chapter.title,
        "question": chapter.question,
        "sections": [section.title for section in chapter.sections],
    }
    for chapter in REPORT_SPEC
}
