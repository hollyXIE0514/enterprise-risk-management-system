"""report_spec.py：报告结构的**单点定义**（12 章 · 二级/三级小节）。

所有下游（章节标题、Typst 渲染、编辑视图、守卫、编号）都从这里派生，
改章节只改本文件。

设计约束：
- 一级：`第N章 标题`（阿拉伯数字）；
- 二级：`N.M 标题`（每章必有）；
- 三级：`N.M.K 标题`（**按需**，只有内容厚的小节才拆）；
- 图表编号另用 `图 N-M` / `表 N-M`（章-序），与节号区分。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SubSection:
    key: str          # 章内小节键，如 "1.1.1"
    title: str
    must_answer: tuple[str, ...] = ()


@dataclass(frozen=True)
class Section:
    key: str          # 章内节键，如 "1.1"
    title: str
    must_answer: tuple[str, ...] = ()
    subs: tuple[SubSection, ...] = ()


@dataclass(frozen=True)
class Chapter:
    chapter_id: str   # S01..
    title: str
    question: str
    sections: tuple[Section, ...]
    deterministic_blocks: tuple[str, ...] = field(default_factory=tuple)


REPORT_SPEC: tuple[Chapter, ...] = (
    Chapter(
        "S01",
        "执行摘要",
        "企业面临什么风险、方案是什么、效果与成本如何、边界在哪",
        (
            Section("1.1", "风险判断", ("风险来自哪个环节", "量级由什么决定")),
            Section("1.2", "方案选择", ("为什么选这个结构", "与备选方案差在哪")),
            Section("1.3", "效果与成本", ("三种情景下效果如何", "代价是什么")),
            Section("1.4", "主要边界", ("方案在什么条件下失效",)),
        ),
        ("kpi_table",),
    ),
    Chapter(
        "S02",
        "企业画像与风险敞口",
        "企业处于什么行业地位，商业模式如何放大价格风险",
        (
            Section("2.1", "行业地位", ("处在产业链哪个环节", "议价能力如何")),
            Section("2.2", "商业模式与成本结构", ("成本如何构成", "价格如何进入毛利")),
        ),
        ("company_profile_figure",),
    ),
    Chapter(
        "S03",
        "风险因子识别与传导路径",
        "价格风险从何而来，如何传导到采购成本和毛利",
        (
            Section(
                "3.1",
                "宏观因素",
                ("货币与汇率如何影响成本", "库存周期如何放大波动"),
                (
                    SubSection("3.1.1", "锂价与库存周期"),
                    SubSection("3.1.2", "汇率与进口成本"),
                ),
            ),
            Section("3.2", "产业因素", ("供给与需求如何错配",)),
            Section("3.3", "企业因素", ("采购与定价安排如何放大或缓冲",)),
        ),
        ("risk_path_figure",),
    ),
    Chapter(
        "S04",
        "企业风险管理需求分析",
        "企业需要管理哪些具体需求，优先级如何",
        (
            Section("4.1", "需求分层", ("现金流下限与成本上限如何权衡",)),
            Section("4.2", "需求优先级", ("按什么排序",)),
        ),
        ("demand_layer_figure",),
    ),
    Chapter(
        "S05",
        "可比案例复盘与经验借鉴",
        "可比案例提供了什么经验，哪些可迁移到本企业",
        (
            Section("5.1", "案例复盘", ("同类冲击下企业如何应对", "结果如何")),
            Section("5.2", "迁移性与边界", ("哪些做法可迁移", "边界在哪")),
        ),
        ("case_shock_figure",),
    ),
    Chapter(
        "S06",
        "风险—产品匹配性论证",
        "所选产品为何匹配企业风险，匹配依据是什么",
        (
            Section("6.1", "方向匹配", ("敞口方向与赔付方向是否一致", "方向错配会带来什么后果")),
            Section("6.2", "期限与规模匹配", ("覆盖期是否对齐采购窗口", "名义量是否落在可执行区间")),
            Section("6.3", "结构与预算匹配", ("权利金与流动性是否在授权范围内", "失效情形与替代结构是什么")),
        ),
        ("clause_match_figure",),
    ),
    Chapter(
        "S07",
        "期权产品结构设计",
        "产品结构如何设计，执行价如何权衡保护力度与成本",
        (
            Section("7.1", "结构选择", ("为什么是该结构而不是其他结构",)),
            Section("7.2", "执行价设定", ("保护力度与成本如何权衡",)),
        ),
        ("payoff_figure",),
    ),
    Chapter(
        "S08",
        "标的价格建模与校准",
        "定价模型用了什么参数，假设是什么",
        (
            Section("8.1", "参数校准", ("现货价、期货价、波动率与期限如何确定",)),
            Section("8.2", "模型假设", ("假设不成立会怎样",)),
        ),
        ("price_history_figure",),
    ),
    Chapter(
        "S09",
        "期权定价与风险规避效果评估",
        "方案在三种情景下的效果如何，代价和缺口是什么",
        (
            Section("9.1", "上行情景", ("成本上行时赔付与现金流如何",)),
            Section("9.2", "下行情景", ("价格下行时机会成本多大",)),
            Section("9.3", "覆盖缺口", ("还有多少敞口未覆盖",)),
        ),
        ("scenario_table", "scenario_figure"),
    ),
    Chapter(
        "S10",
        "期权风险特征与风险指标敏感性",
        "期权风险指标如何，各参数变化对价值的影响",
        (
            Section("10.1", "风险指标解读", ("德尔塔、伽马、维加、西塔各说明什么",)),
            Section("10.2", "参数敏感性", ("波动率与期限变化如何影响价值",)),
        ),
        ("greeks_table",),
    ),
    Chapter(
        "S11",
        "对冲策略与实施监控",
        "对冲如何落地，如何滚动续作并监控风险",
        (
            Section("11.1", "执行安排", ("一次性还是分批", "什么时候执行")),
            Section("11.2", "滚动续作", ("按什么节奏续作", "成本如何平滑")),
            Section("11.3", "额度与边界", ("名义量与权利金的边界是什么",)),
            Section("11.4", "监控指标", ("盯哪些指标", "预警线怎么定")),
            Section("11.5", "触发与处置", ("触发后做什么", "什么情况下失效")),
            Section("11.6", "组织与权限", ("谁决策、谁执行、谁复核",)),
        ),
        ("roll_schedule_table", "monitor_metrics_table"),
    ),
    Chapter(
        "S12",
        "假设、局限与免责",
        "模型有哪些假设和局限，免责声明如何表述",
        (
            Section("12.1", "假设清单", ("关键假设有哪些",)),
            Section("12.2", "局限与免责", ("局限如何影响结论",)),
        ),
        ("assumption_table", "disclaimer_block"),
    ),
)


# ---------------------------------------------------------------------------
# 报告版本（edition）：详细版（12 章）/ 精炼版（封面方案要素卡 + 8 章）
# ---------------------------------------------------------------------------

REPORT_EDITION_DETAILED = "detailed"
REPORT_EDITION_LITE = "lite"
REPORT_EDITIONS: tuple[str, ...] = (REPORT_EDITION_DETAILED, REPORT_EDITION_LITE)
EDITION_LABELS: dict[str, str] = {
    REPORT_EDITION_DETAILED: "详细版",
    REPORT_EDITION_LITE: "精炼版",
}
#: 精炼版模板的版本与登记路径（模板资产见 derivreport/templates/）
LITE_TEMPLATE_VERSION = "v0.2"
LITE_TEMPLATE_FILE = "report-template-lite.md"


def normalize_edition(value: str | None) -> str:
    """规范化报告版本；缺省为详细版，未知值报错（fail-closed）。"""
    if value in (None, ""):
        return REPORT_EDITION_DETAILED
    text = str(value).strip().lower()
    if text in REPORT_EDITIONS:
        return text
    raise ValueError(f"未知报告版本: {value}")


#: 精炼版规格（report-template-lite.md v0.2）：封面要素卡 + 8 章，无三级小节。
#: 章节编号沿用 S01–S08，便于 HTML/编辑视图/审核链复用；章节序号 1–8 与详细版一致。
LITE_SPEC: tuple[Chapter, ...] = (
    Chapter(
        "S01",
        "结论先行",
        "主推方案是什么、为什么是它、关键指标与成本口径如何",
        (
            Section("1.1", "核心建议与三点理由", ("主推方案是什么", "为什么选它而不是其他方案")),
            Section("1.2", "关键指标与报价口径", ("月采购敞口、净权利金、月度管理成本与有效成本带是多少", "报价口径如何换算")),
        ),
        ("kpi_table",),
    ),
    Chapter(
        "S02",
        "风险画像与矛盾定位",
        "风险的本质是什么、量级由什么决定、管理目标与前提是什么",
        (
            Section("2.1", "风险本质与威胁量化", ("风险从哪里来", "历史波动与极端情景的威胁有多大")),
            Section("2.2", "矛盾锁定、目标与前提", ("锁价与保留有利波动的矛盾在哪里", "管理目标与成立前提是什么")),
        ),
        ("price_history_figure",),
    ),
    Chapter(
        "S03",
        "工具与基准数据",
        "有哪些可用工具、规格与口径差异是什么、基准数据来自哪里",
        (Section("3.1", "工具对照与基准数据", ("期货、期权、领口等工具如何对照", "基准数据的来源与口径是什么")),),
        (),
    ),
    Chapter(
        "S04",
        "采购/对冲模式再比较",
        "不新增套保、期货、单腿期权与组合结构之间如何取舍",
        (Section("4.1", "模式横向比较与初判", ("各模式在下行保护、上行封顶、成本与复杂度上的差异", "初判倾向于哪类模式")),),
        (),
    ),
    Chapter(
        "S05",
        "方案结构与成本优化",
        "结构如何运作、成本如何被压低、结算口径是否对齐",
        (
            Section("5.1", "结构原理与三层节省", ("主推结构的收益与义务如何分布", "相对基准与单腿结构的成本节省来自哪里")),
            Section("5.2", "结算口径对齐", ("合约月份、结算价与业务窗口如何对齐",)),
        ),
        ("payoff_figure",),
    ),
    Chapter(
        "S06",
        "报价明细",
        "逐腿价格、权利金、资金占用与风险角色是什么",
        (
            Section("6.1", "逐腿报价与风险角色", ("每一条腿的方向、执行价、权利金与作用是什么",)),
            Section("6.2", "成本换算与成交口径", ("净权利金与月度管理成本如何换算", "成交与结算口径有哪些前提")),
        ),
        (),
    ),
    Chapter(
        "S07",
        "全价格区间情景模拟",
        "价格落在不同区间时，各结构的单位有效采购成本与经营贡献如何",
        (
            Section("7.1", "价格区间与情景设定", ("价格区间如何选取", "无对冲与主推结构的成本曲线如何")),
            Section("7.2", "跨情景结论与剩余风险", ("哪些价格区间被保护", "还剩哪些风险")),
        ),
        ("scenario_heatmap_figure",),
    ),
    Chapter(
        "S08",
        "备选方案对比",
        "主推方案与备选方案各项利弊如何，结论边界在哪里",
        (
            Section("8.1", "主推与备选逐项对比", ("主推与备选在成本、保护、资金与复杂度上的差异",)),
            Section("8.2", "结论留白", ("结论止于评估，哪些实施事项留待内部决定",)),
        ),
        (),
    ),
)

#: 精炼版章节问题（与模板一致，供写作/在线提示使用）
LITE_CHAPTER_QUESTIONS: dict[str, str] = {
    "S01": "主推方案是什么、优于备选的三点理由、关键指标与报价口径",
    "S02": "风险本质、威胁量化、矛盾锁定、管理目标与前提确认",
    "S03": "工具对照与基准数据",
    "S04": "采购/对冲模式横向比较与初判",
    "S05": "结构原理、三层节省与结算口径对齐",
    "S06": "逐腿报价明细、风险角色对应与成本换算",
    "S07": "全价格区间模拟、跨情景对比结论与剩余风险",
    "S08": "主推与备选逐项对比、结论止于评估",
}


# ---------------------------------------------------------------------------
# 派生索引（下游只读这些，不再各自解析 SPEC）
# ---------------------------------------------------------------------------

CHAPTER_TITLES: dict[str, str] = {ch.chapter_id: ch.title for ch in REPORT_SPEC}
CHAPTER_SEQ: dict[str, int] = {ch.chapter_id: idx + 1 for idx, ch in enumerate(REPORT_SPEC)}
CHAPTER_BY_ID: dict[str, Chapter] = {ch.chapter_id: ch for ch in REPORT_SPEC}

#: "S03.2" → Section；"S03.2.1" → SubSection
SECTION_BY_ID: dict[str, Section] = {}
SUB_BY_ID: dict[str, SubSection] = {}
SECTION_TITLE: dict[str, str] = {}
SUB_TITLE: dict[str, str] = {}
for _chapter in REPORT_SPEC:
    for _section in _chapter.sections:
        _sid = f"{_chapter.chapter_id}.{_section.key.split('.')[-1]}"
        SECTION_BY_ID[_sid] = _section
        SECTION_TITLE[_sid] = _section.title
        for _sub in _section.subs:
            _sub_id = f"{_sid}.{_sub.key.split('.')[-1]}"
            SUB_BY_ID[_sub_id] = _sub
            SUB_TITLE[_sub_id] = _sub.title


def _build_index(spec: tuple[Chapter, ...]):
    chapters = {ch.chapter_id: ch for ch in spec}
    titles = {ch.chapter_id: ch.title for ch in spec}
    seq = {ch.chapter_id: idx + 1 for idx, ch in enumerate(spec)}
    sections: dict[str, Section] = {}
    subs: dict[str, SubSection] = {}
    section_title: dict[str, str] = {}
    sub_title: dict[str, str] = {}
    for chapter in spec:
        for section in chapter.sections:
            sid = f"{chapter.chapter_id}.{section.key.split('.')[-1]}"
            sections[sid] = section
            section_title[sid] = section.title
            for sub in section.subs:
                sub_id = f"{sid}.{sub.key.split('.')[-1]}"
                subs[sub_id] = sub
                sub_title[sub_id] = sub.title
    return chapters, titles, seq, sections, subs, section_title, sub_title


(
    LITE_CHAPTER_BY_ID,
    LITE_CHAPTER_TITLES,
    LITE_CHAPTER_SEQ,
    LITE_SECTION_BY_ID,
    LITE_SUB_BY_ID,
    LITE_SECTION_TITLE,
    LITE_SUB_TITLE,
) = _build_index(LITE_SPEC)

_EDITIONS = {
    REPORT_EDITION_DETAILED: {
        "spec": REPORT_SPEC,
        "chapters": CHAPTER_BY_ID,
        "titles": CHAPTER_TITLES,
        "seq": CHAPTER_SEQ,
        "sections": SECTION_BY_ID,
        "subs": SUB_BY_ID,
        "section_titles": SECTION_TITLE,
        "sub_titles": SUB_TITLE,
    },
    REPORT_EDITION_LITE: {
        "spec": LITE_SPEC,
        "chapters": LITE_CHAPTER_BY_ID,
        "titles": LITE_CHAPTER_TITLES,
        "seq": LITE_CHAPTER_SEQ,
        "sections": LITE_SECTION_BY_ID,
        "subs": LITE_SUB_BY_ID,
        "section_titles": LITE_SECTION_TITLE,
        "sub_titles": LITE_SUB_TITLE,
    },
}


def edition_index(edition: str | None = REPORT_EDITION_DETAILED) -> dict:
    """按版本取规格索引（未知版本 fail-closed）。"""
    return _EDITIONS[normalize_edition(edition)]


def spec_for_edition(edition: str | None = REPORT_EDITION_DETAILED) -> tuple[Chapter, ...]:
    return edition_index(edition)["spec"]


def chapter_titles_for(edition: str | None = REPORT_EDITION_DETAILED) -> dict[str, str]:
    return edition_index(edition)["titles"]


def chapter_seq_for(edition: str | None = REPORT_EDITION_DETAILED) -> dict[str, int]:
    return edition_index(edition)["seq"]


def chapter_by_id_for(edition: str | None = REPORT_EDITION_DETAILED) -> dict[str, Chapter]:
    return edition_index(edition)["chapters"]


def section_titles_for(edition: str | None = REPORT_EDITION_DETAILED) -> dict[str, str]:
    return edition_index(edition)["section_titles"]


def sub_titles_for(edition: str | None = REPORT_EDITION_DETAILED) -> dict[str, str]:
    return edition_index(edition)["sub_titles"]


def chapter_label(chapter_id: str) -> str:
    """S03 → 第3章"""
    return f"第{CHAPTER_SEQ.get(chapter_id, 0)}章"


def section_label(section_id: str | None) -> str:
    """S03.2 → 3.2；未知返回空串。"""
    if not section_id or section_id not in SECTION_BY_ID:
        return ""
    chapter_id, _, seq = section_id.partition(".")
    return f"{CHAPTER_SEQ.get(chapter_id, 0)}.{seq}"


def sub_label(sub_id: str | None) -> str:
    """S03.2.1 → 3.2.1"""
    if not sub_id or sub_id not in SUB_BY_ID:
        return ""
    chapter_id, _, rest = sub_id.partition(".")
    return f"{CHAPTER_SEQ.get(chapter_id, 0)}.{rest}"


def section_label_for(section_id: str | None, edition: str | None = "detailed") -> str:
    index = edition_index(edition)
    if not section_id or section_id not in index["sections"]:
        return ""
    chapter_id, _, seq = section_id.partition(".")
    return f"{index['seq'].get(chapter_id, 0)}.{seq}"


def sub_label_for(sub_id: str | None, edition: str | None = "detailed") -> str:
    index = edition_index(edition)
    if not sub_id or sub_id not in index["subs"]:
        return ""
    chapter_id, _, rest = sub_id.partition(".")
    return f"{index['seq'].get(chapter_id, 0)}.{rest}"


def label_sections_in_order(chapter_id: str, titles: list[str], edition: str | None = "detailed") -> dict[str, tuple[str, str]]:
    """把自由文本小节名按出现顺序映射到 spec 小节：{原文: (编号, 标题)}。

    用于旧数据/HTML 预览的兼容：LLM 的 subsection 是自由文本，
    顺序与 spec 一致时映射准确；超出范围的原样返回（编号为空）。
    """
    index = edition_index(edition)
    chapter = index["chapters"].get(chapter_id)
    if chapter is None:
        return {t: ("", t) for t in titles}

    mapping: dict[str, tuple[str, str]] = {}
    index_i = 0
    for title in titles:
        key = (title or "").strip()
        if key in mapping:
            continue
        if index_i < len(chapter.sections):
            section = chapter.sections[index_i]
            section_id = f"{chapter_id}.{section.key.split('.')[-1]}"
            mapping[key] = (section_label_for(section_id, edition), section.title)
            index_i += 1
        else:
            mapping[key] = ("", key)
    return mapping
