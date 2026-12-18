# src/lib/verify.py
"""引文逐字核验与数字一致性校验（纯函数模块，不依赖 similarity/store/llm）。

可审计红线的执行层（CLAUDE.md 可审计红线 2/3）：
- LLM 回答引用的原句，归一化（删空白与全半角标点差异）后必须在来源资料中命中；
- 回答中出现的数字（带计量单位的），必须能在上下文 allowed 数字集合中找到，
  找不到的进未核验列表，由调用方（Task 9 分析流 / Task 10 问答流）标注"未核验"。

纪律（控制器 2026-12-01 裁定）：归一化只删字符，**不做任何模糊匹配**——
不用 difflib、不用分词，归一化后 `in` 判等是唯一语义。松一寸，幻觉进一尺。
"""

import re

# 归一化删除字符集：所有空白（\s）+ 全半角标点，引号弯直并集全剥（控制器
# 2026-12-01 修复轮裁定：brief span 码点实测为 ASCII 直引号 U+0022/U+0027，
# 编排指南 n04 语义源头用中文弯引号——LLM 输出与 PDF 抽取两种都会出现，
# 单留一种会双向误判并击穿空引文守卫，故并集）。全 17 个标点：
# ，。；：、“”‘’"'()（）:;   （字符串里 " 与 ' 均为字面字符）
_STRIP_RE = re.compile("[\\s，。；：、“”‘’\"'()（）:;]")

# 数字 token 模式（brief 逐字指定）：数字开头（允许千分位逗号与小数点）+
# 可选空白 + 计量单位。裸数字（无单位）不在提取范围，是本模式的既定口径。
NUMBER_PATTERN = re.compile(r"\d[\d,，.]*\s*(?:亿|万|元|吨|％|%|手)")

# token 内的数字部分（NUMBER_PATTERN 匹配的前缀，剥离单位用）
_NUM_RE = re.compile(r"\d[\d,，.]*")


def normalize(text: str) -> str:
    """删除空白与全半角标点（，。；：、“”‘’"'()（）:;，引号弯直并集全剥），
    其余字符原样保留。

    这是核验的唯一宽容度：除删字符外不做任何变换（不转全半角数字、
    不做大小写/同义词/模糊匹配）。归一化后为空串说明引文无实义字符。
    """
    return _STRIP_RE.sub("", text)


def verify_quote(quote: str, sources: list[str]) -> bool:
    """引文逐字核验：quote 归一化后包含于任一 source 归一化结果 → True。

    控制器 2026-12-01 裁定：quote 归一化后为空串 → False（空引文不算
    命中——空串是任何字符串的子串，不显式拦截会让无引用的回答蒙混过关）。
    """
    q = normalize(quote)
    if not q:
        return False
    return any(q in normalize(s) for s in sources)


def _numeric(token: str) -> str:
    """数字 token → 数字部分：剥离单位与千分位逗号，数字串原样保留。

    不转 float、不去尾零——"0.40" 与 "0.4" 是不同 token，模糊数值判等
    会放过精度篡改（纪律：无模糊匹配）。
    """
    m = _NUM_RE.match(token)
    return m.group(0).replace(",", "").replace("，", "") if m else ""


def check_numbers(text: str, allowed: set[str]) -> list[str]:
    """数字一致性校验：返回 text 中未能在 allowed 里核验到的数字列表。

    提取用 NUMBER_PATTERN；比对按数字部分判等（控制器 2026-12-01 裁定）：
    token 与 allowed 条目各取数字部分（见 _numeric，剥离单位与千分位逗号）
    后判等，故 "15亿" 与 "15"、"0.4%" 与 "0.4" 互相核验通过。单位差异
    不单独拦截——allowed 是上下文中出现过的数字字符串集合，条目带不带
    单位不定，数字部分判等是 brief 锚点口径。

    返回未核验 token 的数字部分（剥千分位逗号后的数字串，数字本身不改写、
    不转 float），同数字多次出现去重（未核验列表供标注展示，重复项无信息
    增量），保序。全部核验通过 → 空列表。
    """
    allowed_nums = {_numeric(a) for a in allowed}
    flagged: list[str] = []
    for m in NUMBER_PATTERN.finditer(text):
        num = _numeric(m.group(0))
        if num not in allowed_nums and num not in flagged:
            flagged.append(num)
    return flagged
