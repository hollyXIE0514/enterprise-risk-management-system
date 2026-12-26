// lite_theme.typ —— 精炼版报告视觉模板（v0.3 · 嵌入版）
// 保留系统蓝配色；封面、目录、章节标题、导语框、表格与图表卡片统一样式。
// 目录页不显示页眉页脚；页码从第 1 章重新计为第 1 页。

#import "components.typ": mr, mrnum, fact, staticval, snapval, ctxfield, casefield

#let _cfg = json("theme.json")
#let draft-mark = if "draft_mark" in _cfg { _cfg.draft_mark } else { "草稿 · 待审" }

// 封面 + 目录共 2 页，不计入页码体系
#let front-pages = 2

#let ink = rgb("#16324f")
#let primary = rgb("#1b5e9e")
#let primary-deep = rgb("#123a63")
#let primary-mid = rgb("#3e86c9")
#let primary-soft = rgb("#eaf2fa")
#let primary-tint = rgb("#f4f8fc")
#let linec = rgb("#d9e4ef")
#let muted = rgb("#6b7c8f")
#let bodyink = rgb("#243a52")
#let white = rgb("#ffffff")
#let softrow = rgb("#f6f9fd")

#let zh-font = ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC")

#let _page-body(p) = {
  let n = p - front-pages
  if n < 10 { "0" + str(n) } else { str(n) }
}

#let _total-body(total) = {
  let n = total - front-pages
  if n < 10 { "0" + str(n) } else { str(n) }
}

// ============================================================ 页面与页眉页脚

#let lite-report(
  body,
  company: "",
  report-title: "",
  draft: true,
  simulation: false,
  sign-line: "",
) = {
  set document(title: report-title, author: company)
  set page(
    paper: "a4",
    margin: (x: 2.0cm, top: 2.35cm, bottom: 2.1cm),
    header: context {
      let p = counter(page).get().first()
      if p > front-pages {
        grid(
          columns: (1fr, auto),
          align: (left + bottom, right + bottom),
          {
            grid(
              columns: (auto, auto, auto),
              column-gutter: 6pt,
              align: horizon,
              box(width: 6pt, height: 6pt, fill: primary-mid, radius: 1pt),
              text(size: 8.2pt, weight: 700, fill: ink)[#company],
              text(size: 8.2pt, fill: muted)[· #report-title],
            )
          },
          text(size: 8pt, fill: primary, tracking: 0.4pt, if simulation [精炼版 · 仿真演练] else [精炼版 · 机密]),
        )
        v(-5pt)
        line(length: 100%, stroke: 0.5pt + linec)
      }
    },
    footer: context {
      let p = counter(page).get().first()
      let total = counter(page).final().first()
      if p > front-pages {
        let pstr = _page-body(p)
        let tstr = _total-body(total)
        let pn = p - front-pages
        let tn = total - front-pages
        v(-2pt)
        line(length: 100%, stroke: 0.4pt + linec)
        v(4pt)
        grid(
          columns: (1fr, auto, 1fr),
          align: (left, center, right),
          text(size: 7.8pt, fill: muted)[DerivReport · 风险管理报告模块],
          text(size: 8pt, fill: muted)[#text(weight: 700, fill: primary)[#pstr] / #tstr],
          if pn == tn and sign-line != "" {
            text(size: 7.8pt, fill: muted)[#sign-line]
          } else {
            text(size: 7.8pt, fill: muted, if simulation [合成台账 · 仅供测试] else [AI 生成内容])
          },
        )
      }
    },
    background: if draft {
      place(
        center + horizon,
        rotate(-28deg, text(size: 58pt, tracking: 8pt, fill: ink.transparentize(91%), draft-mark)),
      )
    } else { none },
  )

  set text(font: zh-font, size: 10pt, lang: "zh", fill: bodyink)
  set par(justify: true, leading: 0.86em, first-line-indent: 0pt, spacing: 7pt)

  body
}

// ============================================================ 封面

#let cover-page(
  title-lines: (),
  tag: "",
  subtitle: "",
  hero-label: "主推结构",
  hero-value: "",
  band-label: "有效成本带",
  band-value: "",
  stats: (),
  meta: (),
  company: "",
  task-id: "",
  date-text: "",
  simulation: false,
) = {
  // 顶部品牌行
  grid(
    columns: (1fr, auto),
    align: (left + horizon, right + horizon),
    text(size: 8.2pt, weight: 700, fill: primary, tracking: 1.6pt)[DERIVREPORT · 风险管理报告],
    box(
      stroke: 0.6pt + primary-mid,
      fill: primary-tint,
      inset: (x: 10pt, y: 3.5pt),
      radius: 20pt,
    )[#text(size: 8pt, fill: primary, weight: 700)[#tag]],
  )
  v(7pt)
  line(length: 100%, stroke: 2pt + primary)
  v(2.15cm)

  // 主标题区
  text(size: 9.2pt, weight: 700, fill: primary-mid, tracking: 0.8pt)[企业商品价格风险管理方案]
  v(9pt)
  block(width: 100%, {
    for (i, l) in title-lines.enumerate() {
      if i > 0 { v(3pt) }
      text(size: 26pt, weight: 700, fill: primary-deep, l)
    }
  })
  v(10pt)
  text(size: 10.5pt, fill: muted)[#subtitle]
  v(28pt)

  // 方案要素卡：主推结构 + 有效成本带
  block(
    width: 100%,
    fill: primary-tint,
    stroke: (left: 3.5pt + primary-mid),
    radius: 3pt,
    inset: (x: 16pt, y: 13pt),
  )[
    #grid(
      columns: (1fr, auto),
      align: (left + horizon, right + horizon),
      text(size: 8pt, weight: 700, fill: primary, tracking: 0.6pt)[方案要素卡],
      text(size: 8pt, fill: muted)[#if simulation [合成数据演练] else [模型测算]],
    )
    #v(8pt)
    #text(size: 8.5pt, fill: muted)[#hero-label]
    #v(3pt)
    #text(size: 13.5pt, weight: 700, fill: primary-deep)[#hero-value]
    #v(9pt)
    #line(length: 100%, stroke: 0.6pt + rgb("#cfe0ee"))
    #v(8pt)
    #grid(
      columns: (auto, 1fr),
      column-gutter: 10pt,
      align: (left + horizon, left + horizon),
      text(size: 8.5pt, fill: muted)[#band-label],
      text(size: 13pt, weight: 700, fill: primary)[#band-value],
    )
  ]
  v(12pt)

  // 关键数据卡
  if stats.len() > 0 {
    grid(
      columns: if stats.len() == 1 { (1fr,) } else { (1fr, 2.1fr) },
      column-gutter: 8pt,
      ..stats.map(pair => block(
        width: 100%,
        fill: white,
        stroke: 0.6pt + linec,
        radius: 3pt,
        inset: (x: 11pt, y: 9pt),
      )[
        #text(size: 7.8pt, fill: muted)[#pair.at(0)]
        #v(3pt)
        #text(size: 9.4pt, weight: 700, fill: ink)[#pair.at(1)]
      ]).flatten()
    )
    v(16pt)
  }

  // 元信息
  if meta.len() > 0 {
    grid(
      columns: (1fr, 1fr),
      row-gutter: 6pt,
      column-gutter: 22pt,
      ..meta.map(pair => (
        [#text(size: 8.5pt, fill: muted)[#pair.at(0)]],
        [#text(size: 8.8pt, fill: ink, weight: 700)[#pair.at(1)]],
      )).flatten()
    )
  }

  v(1.1cm)
  line(length: 100%, stroke: 0.5pt + linec)
  v(9pt)
  grid(
    columns: (1fr, auto),
    align: (left + bottom, right + bottom),
    {
      set par(leading: 0.78em, justify: true)
      text(size: 8pt, fill: muted)[
        #if simulation [
          本报告基于风险案例与衍生品测算数据自动生成，全部金额、数量、合约与价格路径均为模拟假设，
          结论止于方案评估，不构成任何投资或交易建议，不得据以作出真实决策。
        ] else [
          本报告基于风险案例与衍生品测算数据自动生成，结论止于方案评估，
          不构成任何投资或交易建议，不得据以作出真实决策。
        ]
      ]
    },
    text(size: 8pt, fill: muted)[#task-id　·　#date-text],
  )
  v(10pt)
  if simulation {
    box(
      fill: rgb("#f2f7fc"),
      stroke: 0.5pt + rgb("#c9dcee"),
      radius: 2pt,
      inset: (x: 8pt, y: 3.5pt),
    )[#text(size: 7.8pt, fill: primary)[合成数据演练 · 不用于交易或记账]]
  } else {
    box(
      fill: primary-tint,
      stroke: 0.5pt + linec,
      radius: 2pt,
      inset: (x: 8pt, y: 3.5pt),
    )[#text(size: 7.8pt, fill: primary)[精炼版 · 仅供内部风险管理决策使用]]
  }
}

// ============================================================ 目录

#let toc-head() = {
  v(0.7cm)
  text(size: 8pt, weight: 700, fill: primary-mid, tracking: 2pt)[CONTENTS]
  v(5pt)
  text(size: 20pt, weight: 700, fill: primary-deep)[目　录]
  v(6pt)
  line(length: 100%, stroke: 1.2pt + primary)
  v(4pt)
  line(length: 3.2cm, stroke: 2.4pt + primary-mid)
  v(14pt)
}

#let toc-chapter(no, title, target) = {
  v(8pt)
  grid(
    columns: (24pt, 1fr, auto),
    column-gutter: 8pt,
    align: (left + horizon, left + horizon, right + horizon),
    box(width: 22pt, height: 16pt, fill: primary, radius: 2pt, align(center + horizon, text(size: 8pt, weight: 700, fill: white, no))),
    text(size: 10.8pt, weight: 700, fill: ink, title),
    context text(size: 9.6pt, weight: 700, fill: primary, str(counter(page).at(target).first() - front-pages)),
  )
}

#let toc-section(label, title, target) = {
  grid(
    columns: (24pt, 1fr, auto),
    column-gutter: 8pt,
    align: (left + horizon, left + horizon, right + horizon),
    text(size: 8.5pt, fill: muted)[#label],
    text(size: 9.2pt, fill: bodyink, title),
    context text(size: 9pt, fill: muted, str(counter(page).at(target).first() - front-pages)),
  )
}

// ============================================================ 章节、段落、提示框

#let chapter-head(no, title) = block(
  width: 100%,
  above: 2pt,
  below: 12pt,
  breakable: false,
)[
  #grid(
    columns: (1fr, auto),
    align: (left + bottom, right + bottom),
    {
      text(size: 8.3pt, weight: 700, fill: primary-mid, tracking: 0.8pt)[第 #no 章]
      v(3pt)
      text(size: 21pt, weight: 700, fill: primary-deep)[#title]
    },
    text(size: 38pt, weight: 700, fill: primary-soft)[#if int(no) < 10 [0#no] else [#no]],
  )
  #v(5pt)
  #line(length: 100%, stroke: 1.4pt + primary)
]

#let section-head(label, title) = block(
  width: 100%,
  above: 15pt,
  below: 6pt,
  breakable: false,
)[
  #grid(
    columns: (auto, 1fr),
    column-gutter: 7pt,
    align: (left + horizon, left + horizon),
    box(width: 3pt, height: 11pt, fill: primary-mid, radius: 1pt),
    text(size: 12.2pt, weight: 700, fill: primary-deep)[#label　#title],
  )
]

#let sub-head(label, title) = block(
  width: 100%,
  above: 10pt,
  below: 4pt,
  breakable: false,
)[
  #text(size: 10.6pt, weight: 700, fill: primary)[#label　#title]
]

#let guide(body) = block(
  width: 100%,
  above: 4pt,
  below: 13pt,
  fill: primary-tint,
  stroke: (left: 2.5pt + primary-mid),
  radius: 3pt,
  inset: (x: 14pt, y: 10pt),
)[
  #set par(leading: 0.9em, justify: true, first-line-indent: 0pt)
  #set text(size: 9.3pt, fill: rgb("#35536f"))
  #body
]

// 正文：首行缩进两个汉字（2em），行距 0.95em、段间距 7pt，保证中文长文阅读舒适
#let body-para(body) = block(width: 100%, above: 7pt, below: 7pt)[
  #set par(leading: 0.95em, justify: true, first-line-indent: 0pt)
  #set text(size: 10pt, fill: bodyink)
  #h(2em)#body
]

#let legal-note(body) = block(
  width: 100%,
  above: 12pt,
  below: 10pt,
  fill: rgb("#f5f8fc"),
  stroke: (left: 2.5pt + muted, top: 0.5pt + linec, right: 0.5pt + linec, bottom: 0.5pt + linec),
  radius: 3pt,
  inset: (x: 13pt, y: 9pt),
  breakable: false,
)[
  #text(size: 7.8pt, weight: 700, fill: primary, tracking: 0.8pt)[免责声明]
  #v(4pt)
  #set par(leading: 0.86em, justify: true, first-line-indent: 0pt)
  #set text(size: 8.3pt, fill: muted)
  #body
]

// ============================================================ 表格与图

#let data-table(
  no,
  cap,
  headers,
  rows,
  widths: none,
  aligns: auto,
  kpi: false,
  dense: false,
) = block(width: 100%, above: 11pt, below: 12pt, breakable: false)[
  #grid(
    columns: (auto, auto, 1fr),
    column-gutter: 6pt,
    align: (left + horizon, left + horizon, left + horizon),
    box(width: 6pt, height: 6pt, fill: primary-mid, radius: 1pt),
    text(size: 8.6pt, weight: 700, fill: primary)[#no],
    text(size: 8.6pt, weight: 600, fill: ink)[#cap],
  )
  #v(5pt)
  #block(width: 100%, stroke: 0.6pt + linec, radius: 4pt, clip: true)[
    #let fsize = if dense { 7.75pt } else { 8.45pt }
    #let inx = if dense { 4pt } else { 6.5pt }
    #let iny = if dense { 4.8pt } else { 5.6pt }
    #set text(size: fsize, fill: bodyink)
    #table(
      columns: if widths == none { headers.len() } else { widths },
      align: aligns,
      inset: (x: inx, y: iny),
      stroke: none,
      fill: (x, y) => if y == 0 { primary } else if calc.even(y) { softrow } else { white },
      ..headers.map(h => text(size: if dense { 8pt } else { 8.45pt }, weight: 700, fill: white, h)),
      ..rows.map(r => r.enumerate().map(pair => {
        let ci = pair.at(0)
        let c = pair.at(1)
        if kpi and ci == 1 {
          text(size: 9.3pt, weight: 700, fill: primary-deep, c)
        } else {
          c
        }
      })).flatten(),
    )
  ]
]

#let data-figure(no, cap, path) = block(width: 100%, above: 11pt, below: 12pt, breakable: false)[
  #grid(
    columns: (auto, auto, 1fr),
    column-gutter: 6pt,
    align: (left + horizon, left + horizon, left + horizon),
    box(width: 6pt, height: 6pt, fill: primary-mid, radius: 1pt),
    text(size: 8.6pt, weight: 700, fill: primary)[#no],
    text(size: 8.6pt, weight: 600, fill: ink)[#cap],
  )
  #v(5pt)
  #block(
    width: 100%,
    stroke: 0.6pt + linec,
    radius: 4pt,
    clip: true,
    inset: (x: 8pt, y: 7pt),
  )[
    #align(center, image(path, width: 100%))
  ]
]
