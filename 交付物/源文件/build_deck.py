from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "交付物" / "企业智能风险管理系统_三页图解.pptx"

SW, SH = 13.333, 7.5

# A restrained, bright editorial palette.
BG = "#F7F9FC"
WHITE = "#FFFFFF"
NAVY = "#102A43"
TEXT = "#243B53"
MUTED = "#5E7387"
FAINT = "#8497A9"
LINE = "#D8E2ED"
LINE_SOFT = "#E6EDF5"
BLUE = "#2563EB"
BLUE_DARK = "#1B4CA8"
BLUE_SOFT = "#EAF3FF"
BLUE_LINE = "#C7DCF8"
TEAL = "#0B887C"
TEAL_DARK = "#086C63"
TEAL_SOFT = "#E8F7F3"
TEAL_LINE = "#B7E0D6"
ORANGE = "#B95E0A"
ORANGE_DARK = "#924807"
ORANGE_SOFT = "#FFF5E8"
ORANGE_LINE = "#F1D4AE"
RED = "#B42318"
RED_DARK = "#8F1D14"
RED_SOFT = "#FFF3F0"
RED_LINE = "#F1C7C1"
GREY_SOFT = "#F1F5F9"

CN = "Microsoft YaHei"
NUM = "Bahnschrift"


def rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color.lstrip("#").upper())


def _set_run(run, text: str, size: float, color: str, bold: bool = False,
             font: str = CN, italic: bool = False) -> None:
    run.text = text
    f = run.font
    f.name = font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    latin = rPr.find(qn("a:latin"))
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = etree.SubElement(rPr, qn("a:ea"))
        if latin is not None:
            latin.addnext(ea)
    ea.set("typeface", CN)


def add_text(slide, x: float, y: float, w: float, h: float, paras,
             size: float = 11, color: str = TEXT, bold: bool = False,
             font: str = CN, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             line_spacing: float = 1.0, space_after: float = 0,
             margin: float = 0, wrap: bool = True):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)

    if isinstance(paras, str):
        paras = [paras]
    for i, spec in enumerate(paras):
        if isinstance(spec, str):
            spec = {"text": spec}
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = spec.get("align", align)
        p.line_spacing = spec.get("line_spacing", line_spacing)
        p.space_before = Pt(spec.get("space_before", 0))
        p.space_after = Pt(spec.get("space_after", space_after))
        base_style = {
            "size": spec.get("size", size),
            "color": spec.get("color", color),
            "bold": spec.get("bold", bold),
            "font": spec.get("font", font),
            "italic": spec.get("italic", False),
        }
        if "runs" in spec:
            for run_spec in spec["runs"]:
                if isinstance(run_spec, str):
                    run_spec = {"text": run_spec}
                elif isinstance(run_spec, tuple):
                    run_text, run_opts = run_spec
                    run_spec = {"text": run_text, **run_opts}
                st = dict(base_style)
                st.update({k: run_spec[k] for k in ("size", "color", "bold", "font", "italic") if k in run_spec})
                r = p.add_run()
                _set_run(r, run_spec["text"], st["size"], st["color"], st["bold"], st["font"], st["italic"])
        else:
            r = p.add_run()
            _set_run(r, spec["text"], base_style["size"], base_style["color"], base_style["bold"],
                     base_style["font"], base_style["italic"])
    return tb


def shape(slide, x: float, y: float, w: float, h: float, fill: str | None,
          line: str | None = None, line_w: float = 0.8, radius: float | None = None,
          shape_type=None):
    if shape_type is None:
        shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius is not None else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.shadow.inherit = False
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(line_w)
    if radius is not None and shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = radius
    return shp


def set_bg(slide, color: str = BG):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = rgb(color)


def footer(slide, idx: int, section: str):
    shape(slide, 0.72, 7.065, 11.90, 0.009, LINE_SOFT)
    add_text(slide, 0.72, 7.14, 6.2, 0.18,
             [{"runs": [("企业智能风险管理系统", {"bold": True, "color": "#6D8195"}),
                        ("   ｜   " + section, {"color": "#8A9BAD"})]}],
             size=8.3)
    add_text(slide, 11.42, 7.135, 1.20, 0.20,
             [{"runs": [(f"{idx:02d}", {"font": NUM, "size": 10.0, "bold": True, "color": BLUE}),
                        (" / 03", {"font": NUM, "size": 10.0, "color": FAINT})]}],
             align=PP_ALIGN.RIGHT)


def header(slide, idx: str, kicker: str, title_runs, subtitle: str, title_size: float = 31.0):
    # Small section marker, then a strong system-first title.
    shape(slide, 0.72, 0.475, 0.26, 0.055, BLUE, radius=0.5)
    add_text(slide, 1.08, 0.37, 8.2, 0.23,
             [{"runs": [(idx, {"font": NUM, "size": 10.0, "bold": True, "color": BLUE}),
                        ("   " + kicker, {"size": 9.5, "bold": True, "color": MUTED})]}])
    if isinstance(title_runs, str):
        title_runs = [(title_runs, {})]
    title_para = {"runs": [(t, {"size": title_size, "bold": True, "color": NAVY, **kw}) for t, kw in title_runs]}
    add_text(slide, 0.72, 0.64, 11.90, 0.61, [title_para], size=title_size, bold=True,
             line_spacing=0.95)
    add_text(slide, 0.72, 1.34, 11.90, 0.31, subtitle, size=12.8, color=MUTED, line_spacing=1.0)


def arrow_right(slide, x: float, y: float, w: float = 0.26, h: float = 0.23, color: str = "#8FA6BD"):
    return shape(slide, x, y, w, h, color, shape_type=MSO_SHAPE.RIGHT_ARROW)


def arrow_down(slide, x: float, y: float, w: float = 0.20, h: float = 0.36, color: str = ORANGE):
    return shape(slide, x, y, w, h, color, shape_type=MSO_SHAPE.DOWN_ARROW)


def notes(slide, text: str):
    slide.notes_slide.notes_text_frame.text = text


# ---------------------------------------------------------------------------
# Page 1 — system introduction
# ---------------------------------------------------------------------------

def slide_1(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide)
    header(
        slide, "01", "系统介绍  /  SYSTEM OVERVIEW",
        "企业智能风险管理系统",
        "把风险发现、方案计算、研究报告与套期会计，连成一条可追溯的工作链。",
        title_size=35.0,
    )
    add_text(slide, 9.38, 0.78, 3.24, 0.28, "4 个专业 Agent  +  1 个编排基座",
             size=10.8, color=BLUE_DARK, bold=True, align=PP_ALIGN.RIGHT)

    # Audience, written as one quiet line instead of a row of chips.
    add_text(slide, 0.72, 1.86, 11.90, 0.28,
             [{"runs": [("服务对象　", {"bold": True, "color": BLUE_DARK, "size": 10.8}),
                        ("企业套保与风控团队   ·   财务与套期会计   ·   复核 / 内审 / 审计   ·   企业管理层",
                         {"color": TEXT, "size": 10.8})]}],
             line_spacing=0.95)

    cards = [
        {
            "tag": "第一棒 ｜ 风险发现", "name": "RiskCase",
            "lead": "找出风险，核验证据",
            "body": "确认主体 · 四环节路径 · 案例匹配",
            "out": "风险证据包  +  缺口清单",
        },
        {
            "tag": "第二棒 ｜ 方案与计量", "name": "Derivative",
            "lead": "算清每一种方案的结果",
            "body": "核定敞口 · 生成候选 · 定价与回放",
            "out": "DerivativesBundle · ModelRun", "out_size": 8.15,
        },
        {
            "tag": "第三棒 ｜ 报告与核验", "name": "DerivReport",
            "lead": "写成报告，再逐项核验",
            "body": "12 章 · 数值回填 · 证据引用",
            "out": "报告  ·  核查单  ·  审计包",
        },
        {
            "tag": "第四棒 ｜ 套期会计", "name": "HedgeAccounting",
            "lead": "把方案转成可复核的账务",
            "body": "关系指定 · 有效性测试 · 计量分录", "body_size": 9.15,
            "out": "凭证  ·  底稿  ·  会计备忘录",
        },
    ]
    y, h, w, gap = 2.35, 2.58, 2.70, 0.367
    xs = [0.72 + i * (w + gap) for i in range(4)]
    for i, c in enumerate(cards):
        x = xs[i]
        shape(slide, x, y, w, h, WHITE, line=LINE, line_w=1.0, radius=0.055)
        shape(slide, x + 0.26, y + 0.235, 0.44, 0.052, BLUE, radius=0.5)
        add_text(slide, x + 0.26, y + 0.335, w - 0.45, 0.20, c["tag"], size=9.3, color=BLUE_DARK, bold=True)
        add_text(slide, x + 0.26, y + 0.575, w - 0.46, 0.40, c["name"], size=21.5 if i < 3 else 19.5,
                 font=NUM, color=NAVY, bold=True)
        lead_size = 14.0 if i < 3 else 13.2
        add_text(slide, x + 0.26, y + 1.02, w - 0.48, 0.48, c["lead"], size=lead_size, color=NAVY, bold=True,
                 line_spacing=1.02)
        add_text(slide, x + 0.26, y + 1.57, w - 0.48, 0.38, c["body"], size=c.get("body_size", 10.2),
                 color=MUTED, line_spacing=1.05)
        shape(slide, x + 0.26, y + 2.005, w - 0.52, 0.008, LINE_SOFT)
        add_text(slide, x + 0.26, y + 2.105, w - 0.47, 0.22,
                 [{"runs": [("交付　", {"color": FAINT, "size": 8.9, "bold": True}),
                            (c["out"], {"color": TEAL_DARK, "size": c.get("out_size", 9.0), "bold": True})]}])
        if i < 3:
            arrow_right(slide, x + w + (gap - 0.215) / 2, y + 1.25, 0.215, 0.21)

    # Orchestrator is a quiet rail, not another competing card.
    shape(slide, 0.72, 5.17, 11.90, 0.55, BLUE_SOFT, line=BLUE_LINE, line_w=0.8, radius=0.12)
    add_text(slide, 0.98, 5.17, 10.9, 0.55,
             [{"runs": [("Orchestrator　编排基座", {"color": BLUE_DARK, "size": 12.0, "bold": True}),
                        ("　　统一入口 · 契约校验与五道门禁 · 跨包桥接 · 代次 / 摘要保护",
                         {"color": TEXT, "size": 10.8})]}],
             anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, 11.15, 5.17, 1.23, 0.55, "贯穿全链", size=10.0, color=BLUE_DARK, bold=True,
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)

    add_text(slide, 0.72, 5.955, 11.90, 0.27,
             [{"runs": [("边界　", {"color": ORANGE_DARK, "size": 10.3, "bold": True}),
                        ("只做研究辅助，不出交易指令   ·   研究估值不等同市场报价   ·   不自动正式入账   ·   合成 / 演示结果不冒充真实结论",
                         {"color": MUTED, "size": 9.9})]}])
    footer(slide, 1, "系统全景")
    notes(slide, (
        "【讲解要点】\n"
        "1. 先明确系统名称与定位：企业智能风险管理系统把风险发现、衍生品方案、研究报告和套期会计连成一条可追溯的工作链。\n"
        "2. 服务对象：企业套保与风控团队、财务与套期会计、复核/内审/审计以及企业管理层。\n"
        "3. 四个专业 Agent 依次交付：RiskCase 风险证据包与缺口清单；Derivative 的 DerivativesBundle / ModelRun；"
        "DerivReport 的 12 章报告、核查单和审计包；HedgeAccounting 的凭证、底稿与会计备忘录。\n"
        "4. Orchestrator 是贯穿全链的控制面，负责统一入口、契约校验与五道门禁、跨包桥接、代次与摘要保护。\n"
        "5. 边界：只做研究辅助，不接交易系统、不下单；研究估值不是市场报价；不自动正式入账；合成/演示结果不得冒充真实企业结论。\n\n"
        "【依据】README-FIRST.md、orchestrator 总体建设方案、各 Agent README、workbench/README.md、simulation/README.md。"
    ))
    return slide


# ---------------------------------------------------------------------------
# Page 2 — workflow
# ---------------------------------------------------------------------------

def slide_2(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide)
    header(
        slide, "02", "工作流程  /  WORKFLOW",
        [("一轮任务怎样走：先出报告，再由", {}), ("人决定", {"color": ORANGE_DARK}), ("是否入账", {})],
        "四个专业 Agent 接力完成证据、计算与报告；套期会计单独设置人工闸门，只有显式指定才启动。",
        title_size=29.0,
    )

    y, h = 1.91, 1.80
    widths = [1.46, 2.12, 2.60, 2.28, 1.82]
    gap = (11.90 - sum(widths)) / 4
    xs = [0.72]
    for wd in widths[:-1]:
        xs.append(xs[-1] + wd + gap)

    # Start node
    shape(slide, xs[0], y, widths[0], h, GREY_SOFT, line=LINE, line_w=0.9, radius=0.075)
    add_text(slide, xs[0] + 0.20, y + 0.21, widths[0] - 0.30, 0.20, "起点", size=9.2, color=MUTED, bold=True)
    add_text(slide, xs[0] + 0.20, y + 0.55, widths[0] - 0.27, 0.34, "企业名称", size=17.0, color=NAVY, bold=True)
    add_text(slide, xs[0] + 0.20, y + 0.99, widths[0] - 0.29, 0.20, "唯一必填输入", size=9.8, color=BLUE_DARK, bold=True)
    add_text(slide, xs[0] + 0.20, y + 1.29, widths[0] - 0.28, 0.20, "确认主体与时点", size=9.2, color=MUTED)

    cards = [
        ("01  风险发现", "RiskCase", ["确认主体与四环节风险路径", "核验证据门槛"], "风险证据包 + 缺口"),
        ("02  方案与计量", "Derivative", ["核定敞口 · 生成候选", "定价、现金流与情景回放"], "DerivativesBundle + ModelRun"),
        ("03  报告与核验", "DerivReport", ["12 章论证 · 数值回填", "证据锚定 · 全量核验"], "报告 + 核查单 + 审计包"),
    ]
    for j, (tag, name, body, out) in enumerate(cards, 1):
        x, wd = xs[j], widths[j]
        shape(slide, x, y, wd, h, WHITE, line=LINE, line_w=1.0, radius=0.075)
        shape(slide, x + 0.20, y + 0.19, 0.40, 0.05, BLUE, radius=0.5)
        add_text(slide, x + 0.20, y + 0.285, wd - 0.34, 0.20, tag, size=8.6, color=BLUE_DARK, bold=True)
        add_text(slide, x + 0.20, y + 0.52, wd - 0.32, 0.34, name, size=17.4, font=NUM, color=NAVY, bold=True)
        add_text(slide, x + 0.20, y + 0.92, wd - 0.34, 0.40, body, size=9.2, color=TEXT, line_spacing=1.02)
        add_text(slide, x + 0.20, y + 1.43, wd - 0.32, 0.18,
                 [{"runs": [("产出　", {"color": FAINT, "size": 7.8, "bold": True}),
                            (out, {"color": TEAL_DARK, "size": 7.8, "bold": True})]}])

    # Output node
    ox, ow = xs[4], widths[4]
    shape(slide, ox, y, ow, h, TEAL_SOFT, line=TEAL_LINE, line_w=1.0, radius=0.075)
    add_text(slide, ox + 0.20, y + 0.21, ow - 0.3, 0.20, "交付物", size=9.2, color=TEAL_DARK, bold=True)
    add_text(slide, ox + 0.20, y + 0.57, ow - 0.30, 0.30, "风险管理报告", size=15.2, color=NAVY, bold=True)
    add_text(slide, ox + 0.20, y + 0.99, ow - 0.30, 0.20, "12 章 · 可追溯", size=9.2, color=TEAL_DARK, bold=True)
    add_text(slide, ox + 0.20, y + 1.29, ow - 0.28, 0.20, "PDF · 核查单 · 审计包", size=8.2, color=MUTED)

    for i in range(4):
        arrow_right(slide, xs[i] + widths[i] + (gap - 0.22) / 2, y + 0.82, 0.22, 0.20)

    # Conditions that cause the workflow to stop rather than invent an answer.
    add_text(slide, 0.72, 3.82, 8.9, 0.25,
             [{"runs": [("会停在哪里　", {"size": 9.6, "bold": True, "color": ORANGE_DARK}),
                        ("主体不明 → 确认主体　 ·　 资料不足 → 补证　 ·　 条款 / 行情不全 → 该分支停估　 ·　 核心引用失效 → 阻断发布",
                         {"size": 9.4, "color": MUTED})]}])
    arrow_down(slide, 11.59, 3.74, 0.22, 0.38)

    # Human decision gate
    dy, dh = 4.18, 0.52
    shape(slide, 0.72, dy, 11.90, dh, ORANGE_SOFT, line=ORANGE_LINE, line_w=0.9, radius=0.14)
    add_text(slide, 0.98, dy, 8.85, dh,
             [{"runs": [("人工决策点　", {"size": 11.2, "bold": True, "color": ORANGE_DARK}),
                        ("报告与比较结果就绪，但不自动进入会计：是否显式指定本轮可行方案？",
                         {"size": 10.5, "color": TEXT})]}], anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, 9.55, dy, 2.82, dh, "只有显式指定才建账", size=10.1, bold=True, color=ORANGE_DARK,
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)

    # Branch A
    by, bh = 4.91, 1.25
    shape(slide, 0.72, by, 3.18, bh, GREY_SOFT, line=LINE, line_w=0.9, radius=0.075)
    add_text(slide, 0.95, by + 0.15, 2.75, 0.20, "否 ｜ 不指定 / 保留原有保护", size=8.8, color=MUTED, bold=True)
    add_text(slide, 0.95, by + 0.39, 2.72, 0.28, "停在报告，不建账", size=15.2, color=NAVY, bold=True)
    add_text(slide, 0.95, by + 0.79, 2.72, 0.38, "不新增套期关系，也不新增账簿。", size=9.7, color=MUTED)

    # Branch B
    bx, bw = 4.09, 8.53
    shape(slide, bx, by, bw, bh, BLUE_SOFT, line=BLUE_LINE, line_w=0.9, radius=0.075)
    add_text(slide, bx + 0.25, by + 0.145, bw - 0.50, 0.25,
             [{"runs": [("是 ｜ 人工显式指定　", {"size": 8.8, "bold": True, "color": BLUE_DARK}),
                        ("HedgeAccounting", {"font": NUM, "size": 11.2, "bold": True, "color": BLUE_DARK}),
                        ("　套期会计演练 · 独立账簿", {"size": 10.0, "bold": True, "color": NAVY})]}])
    add_text(slide, bx + 0.25, by + 0.49, bw - 0.50, 0.27,
             "指定本轮可行方案  →  导入 / 审批  →  有效性测试  →  计量 / 分录  →  凭证复核",
             size=11.1, color=BLUE_DARK, bold=True)
    add_text(slide, bx + 0.25, by + 0.91, bw - 0.50, 0.20,
             "样例：50 t 障碍看跌「有效」  ·  22 t 领口「需再平衡」  ·  两笔凭证均完成仿真复核。",
             size=9.1, color=MUTED)

    # One quiet evidence strip.
    ey, eh = 6.34, 0.55
    shape(slide, 0.72, ey, 11.90, eh, TEAL_SOFT, line=TEAL_LINE, line_w=0.8, radius=0.12)
    add_text(slide, 0.95, ey, 1.12, eh, "已跑通样例", size=9.2, color=TEAL_DARK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, 2.10, ey + 0.055, 10.25, 0.21,
             "湖南裕能本机多方案仿真：361 个候选 → 129 个通过约束；12 章报告，298 / 298 个引用锚点有效。",
             size=8.9, color=TEXT)
    add_text(slide, 2.10, ey + 0.28, 10.25, 0.19,
             "分类 SYNTHETIC_TEST_ONLY；业务台账、条款与报价为合成假设，仅验证流程，不作真实企业结论。",
             size=8.0, color=MUTED)
    footer(slide, 2, "工作流程")
    notes(slide, (
        "【讲解要点】\n"
        "1. 起点只有企业名称；系统先确认法律主体和研究时点，再由四个专业 Agent 接力完成。\n"
        "2. RiskCase 核验主体、四环节风险路径与证据门槛；Derivative 核定敞口、生成候选并用确定性代码定价与回放；"
        "DerivReport 形成 12 章报告，做数值回填、引用闭环和全量核验。\n"
        "3. 遇到资料或规则缺口就停住：主体不明先确认，资料不足补证，条款或行情不全则该分支停估，核心引用失效则阻断发布。\n"
        "4. 报告不会自动带来会计关系。人工决策点有两个出口：不指定或保留原有保护，只停在报告；"
        "显式指定本轮展示的可行方案后，才进入独立账簿，走导入/审批、有效性测试、计量/分录、凭证复核。\n"
        "5. 实证数字来自 runtime/simulation/20261217-130800-236408/summary.json：361 个候选、129 个通过约束；"
        "12 章，298/298 引用锚点有效、0 阻断；50 t 障碍看跌结论有效、22 t 领口需再平衡；两笔凭证均为 reviewed。\n"
        "6. 该轮为 SYNTHETIC_TEST_ONLY，仅作本机流程验证。"
    ))
    return slide


# ---------------------------------------------------------------------------
# Page 3 — AI boundary
# ---------------------------------------------------------------------------

def slide_3(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide)
    header(
        slide, "03", "AI 的参与边界  /  HUMAN × AI × CODE",
        [("AI 的边界：", {}), ("可以提案", {"color": ORANGE_DARK}), ("，不能定数、不能签发", {"color": RED})],
        "AI 是可选增强层，不是计算内核：把概率性的语言能力留在候选与草稿，把数字、判定与责任交给代码和人。",
        title_size=29.8,
    )

    py, ph = 1.83, 3.54
    # Left panel: what AI may contribute
    lx, lw = 0.72, 4.66
    shape(slide, lx, py, lw, ph, "#FFF9EF", line="#F2D9B5", line_w=0.95, radius=0.055)
    add_text(slide, lx + 0.30, py + 0.24, lw - 0.6, 0.26, "AI 可以参与", size=13.2, color=ORANGE_DARK, bold=True)
    add_text(slide, lx + 0.30, py + 0.57, lw - 0.6, 0.22, "只提供候选、草稿或解释，不拥有最终解释权。",
             size=9.4, color="#735B43")
    ai_items = [
        ("01", "提线索", "RiskCase", "从受控资料提取候选事实与风险线索，解释案例匹配。"),
        ("02", "提方案", "Derivative", "提出产品结构、条款草案、模型建议与取舍理由。"),
        ("03", "起草与解释", "DerivReport · 会计助手", "起草报告论述，解释准则，辅写备忘录、披露段落与问答。"),
    ]
    item_y = py + 0.96
    for i, (num, lead, who, body) in enumerate(ai_items):
        yy = item_y + i * 0.785
        add_text(slide, lx + 0.30, yy, 0.30, 0.22, num, size=9.2, font=NUM, bold=True, color=ORANGE_DARK)
        add_text(slide, lx + 0.67, yy - 0.02, 2.28, 0.25, lead, size=12.0, color=NAVY, bold=True)
        add_text(slide, lx + lw - 1.94, yy + 0.01, 1.62, 0.20, who, size=8.1, color="#87745D", bold=True,
                 align=PP_ALIGN.RIGHT)
        add_text(slide, lx + 0.67, yy + 0.275, lw - 0.98, 0.36, body, size=9.9, color="#465767", line_spacing=1.04)
    add_text(slide, lx + 0.30, py + ph - 0.34, lw - 0.60, 0.20, "输出仍是候选或草稿，不自动成为结论。",
             size=9.1, color=ORANGE_DARK, bold=True)

    # Right panel: the hard boundary, with Derivative singled out.
    rx, rw = 5.62, 7.00
    shape(slide, rx, py, rw, ph, "#FFF5F2", line=RED_LINE, line_w=0.95, radius=0.055)
    add_text(slide, rx + 0.30, py + 0.24, rw - 0.6, 0.26, "AI 不能参与", size=13.2, color=RED_DARK, bold=True)
    add_text(slide, rx + 0.30, py + 0.57, rw - 0.6, 0.22, "数字、判定、签发不由 AI 决定；AI 也不能改写这些结果。",
             size=9.4, color="#805C57")

    # Spotlight: Derivative calculations cannot be produced by the model.
    ix, iy, iw, ih = rx + 0.28, py + 0.91, rw - 0.56, 1.48
    shape(slide, ix, iy, iw, ih, WHITE, line="#F0CFC9", line_w=0.8, radius=0.055)
    shape(slide, ix, iy + 0.20, 0.06, 0.34, RED, radius=0.5)
    add_text(slide, ix + 0.22, iy + 0.14, iw - 0.40, 0.22, "Derivative ｜ 计算内核", size=10.8, color=RED_DARK, bold=True)
    add_text(slide, ix + 0.22, iy + 0.43, iw - 0.40, 0.27,
             "AI 可提“做什么、为什么”，不能给出或改写“值多少、亏多少”。", size=11.7, color=NAVY, bold=True)
    add_text(slide, ix + 0.22, iy + 0.79, iw - 0.40, 0.22,
             "价格 · 期权价值 · 现金流 · 损益 · Greeks · 压力指标 · 模型适用性判定", size=9.8, color=RED_DARK, bold=True)
    add_text(slide, ix + 0.22, iy + 1.10, iw - 0.40, 0.22,
             "这些结果只由经过验证的确定性代码计算；模型适用性由代码与独立基准判定。", size=8.9, color=MUTED)

    # The other two hard boundaries.
    r1 = py + 2.55
    add_text(slide, rx + 0.30, r1, 1.72, 0.22, "报告与会计", size=10.3, color=RED_DARK, bold=True)
    add_text(slide, rx + 2.03, r1, rw - 2.33, 0.43,
             ["门槛、数值回填、核验与发布；", "合格性、有效性、计量与分录，由代码和会计引擎产出。"],
             size=9.25, color=TEXT, line_spacing=1.02)
    r2 = py + 3.05
    add_text(slide, rx + 0.30, r2, 1.72, 0.22, "审批与签发", size=10.3, color=RED_DARK, bold=True)
    add_text(slide, rx + 2.03, r2, rw - 2.33, 0.22,
             "方案进入会计须人显式指定；审批、复核、签章由人负责，AI 不签字。",
             size=9.4, color=TEXT)

    # Why: four restrained principles in a single quiet band.
    wy, wh = 5.61, 0.92
    shape(slide, 0.72, wy, 11.90, wh, "#EEF4FA", line=None, radius=0.075)
    add_text(slide, 0.96, wy + 0.20, 1.40, 0.40, "为什么？", size=15.0, color=BLUE_DARK, bold=True)
    reasons = [
        ("可复算", "同输入、同种子，结果可重复。"),
        ("可追溯", "数字能回到来源、条款或模型字段。"),
        ("防自证", "AI 提候选，代码与基准独立验算。"),
        ("责任清楚", "审批、复核、签章始终由人负责。"),
    ]
    rx0, rw0 = 2.53, 2.46
    for i, (lead, body) in enumerate(reasons):
        xx = rx0 + i * rw0
        add_text(slide, xx, wy + 0.16, rw0 - 0.14, 0.24, lead, size=11.0, color=NAVY, bold=True)
        add_text(slide, xx, wy + 0.47, rw0 - 0.16, 0.24, body, size=8.9, color=MUTED)
        if i < 3:
            shape(slide, xx + rw0 - 0.12, wy + 0.19, 0.008, wh - 0.38, "#D2DFEB")

    add_text(slide, 0.72, 6.70, 11.90, 0.23,
             "AI 是可选增强层，不是主链必需：关闭模型仍可完成确定性仿真；AI 研究稿默认关闭、独立编号，不覆盖归档。",
             size=8.9, color=MUTED)
    footer(slide, 3, "AI 的参与边界")
    notes(slide, (
        "【讲解要点】\n"
        "1. 先给结论：AI 可以提案、解释、起草，但不能定数、不能签发。AI 是可选增强层，离线仿真不配模型密钥也能运行；"
        "可选 AI 研究稿默认关闭、独立编号，不覆盖归档。\n"
        "2. AI 可参与：RiskCase 从受控资料提取候选事实、线索并解释案例（相似度/红线由确定性代码算）；"
        "Derivative 提出产品结构、条款草案、模型建议与取舍理由；DerivReport 起草论述；会计助手解释准则、辅写文档与问答。\n"
        "3. Derivative 计算不可交给 AI：AI 可以提“做什么、为什么”，但期权定价、各腿现金流、企业损益、Greeks、"
        "压力指标、模型适用性判定与数值验证，只能由经过验证的确定性代码产生。AI 响应中的数值结果字段会被拒绝。\n"
        "4. 报告与会计：准入门槛、数值回填、核验与发布由代码和规则决定；合格性、有效性、计量与分录由会计引擎产出。"
        "方案是否进入会计必须由人显式指定，审批、复核、签章与正式过账由人负责，AI 不签字。\n"
        "5. 为什么：模型输出具有概率性，核心数值必须可复算、可追溯；让提案者和验算者分开，能防止自证；"
        "把需要专业判断和签字的责任交还给人，责任才清楚。\n\n"
        "【依据】Derivative 商品衍生品设计（2026-11-06）及 LLM-led 仿真设计（2026-11-20）、"
        "RiskCase 应用 CLAUDE.md、workbench/README.md、套期保值会计智能体产品需求文档 F12、orchestrator 总体建设方案。"
    ))
    return slide


def main():
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    slide_1(prs)
    slide_2(prs)
    slide_3(prs)

    cp = prs.core_properties
    cp.title = "企业智能风险管理系统｜三页系统介绍"
    cp.subject = "面向行业专家的系统全景、工作流程与 AI 参与边界"
    cp.author = "企业智能风险管理系统项目"
    cp.keywords = "企业风险管理, 多智能体, RiskCase, Derivative, DerivReport, 套期会计"
    cp.comments = "明亮版，依据项目源码、说明文档与 2026-12-17 最新本机多方案仿真结果整理。"

    prs.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
