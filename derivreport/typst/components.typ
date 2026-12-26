// components.typ —— DerivReport 报告组件与数值绑定（P1）
// 设计约束：数字只经此处的读取函数进入版面，正文不含任何字面数值。

#let theme = json("theme.json")
#let data = json("data.json")

#let ink = rgb(theme.color.ink)
#let accent = rgb(theme.color.accent)
#let muted = rgb(theme.color.muted)
#let linec = rgb(theme.color.line)
#let softc = rgb(theme.color.soft)
#let warnc = rgb(theme.color.warn)
#let dangerc = rgb(theme.color.danger)

#let sz(n) = n * 1pt

// ---------------------------------------------------------------- 数值读取

#let _disp(v) = {
  if type(v) == dictionary {
    if "display" in v { v.display } else { str(v) }
  } else {
    str(v)
  }
}

#let mr(run_id, field) = _disp(data.model.at(run_id).at(field))

#let _dispnum(v) = {
  if type(v) == dictionary {
    if "display_num" in v { v.display_num } else { _disp(v) }
  } else {
    str(v)
  }
}

#let mrnum(run_id, field) = _dispnum(data.model.at(run_id).at(field))
#let casefield(case_id, field) = _disp(data.case.at(case_id).at(field))
#let fact(fact_id) = _disp(data.facts.at(fact_id))
#let snapval(snap_id, field) = _disp(data.snap.at(snap_id).at(field))
#let staticval(key) = _disp(data.static.at(key))
#let ctxfield(ev_id, field) = str(data.ctx.at(ev_id).at(field))

// ---------------------------------------------------------------- 段落

#let para(body) = {
  set par(first-line-indent: (amount: 2em, all: true), justify: true)
  body
}

// 导语与正文同版式：研究报告不做引用块处理，统一首行缩进 2 字符
#let lead(body) = {
  set par(first-line-indent: (amount: 2em, all: true), justify: true)
  body
}

#let note(body) = block(
  width: 100%,
  above: 10pt,
  below: 10pt,
  inset: 9pt,
  fill: rgb("#fff7ed"),
  stroke: (left: 3pt + warnc),
  {
    set par(first-line-indent: 0em)
    set text(size: sz(theme.size.note), fill: rgb("#4b3a2a"))
    body
  },
)

// ---------------------------------------------------------------- 图表

#let report-table(caption, headers, rows, widths: none, aligns: auto) = block(
  width: 100%,
  above: 12pt,
  below: 12pt,
  breakable: false,
)[
  #align(center, text(size: sz(theme.size.caption), weight: 700, fill: ink)[#caption])
  #v(4pt)
  #table(
    columns: if widths == none { headers.len() } else { widths },
    align: aligns,
    stroke: none,
    inset: (x: 6pt, y: 4.5pt),
    table.hline(stroke: 1.1pt + ink),
    ..headers.map(h => text(size: sz(theme.size.table), weight: 700, h)),
    table.hline(stroke: 0.5pt + ink),
    ..rows
      .map(r => r.map(c => text(size: sz(theme.size.table), c)))
      .flatten(),
    table.hline(stroke: 1.1pt + ink),
  )
]

#let report-figure(path, number, caption, width: 88%) = block(
  width: 100%,
  above: 12pt,
  below: 12pt,
  breakable: false,
)[
  #align(center, image(path, width: width))
  #v(4pt)
  #align(center, text(size: sz(theme.size.caption), fill: muted)[#number　#caption])
]

// ---------------------------------------------------------------- 封面 / 目录

#let kv-grid(pairs) = grid(
  columns: (3.4em, 1fr),
  row-gutter: 5pt,
  column-gutter: 16pt,
  ..pairs
    .map(p => (
      text(fill: muted, size: sz(theme.size.body), p.at(0)),
      text(fill: ink, weight: 700, size: sz(theme.size.body), p.at(1)),
    ))
    .flatten(),
)

#let cover(company: "", report-title: "", subtitle: "", task-id: "", date-text: "", draft: true, simulation: false) = [
  #v(1.4cm)
  #align(center)[
    #text(size: sz(9), fill: accent, tracking: 4pt)[DERIVATIVE RISK MANAGEMENT REPORT]
    #v(10pt)
    #text(size: sz(theme.size.cover_title), weight: 700, fill: ink)[#report-title]
    #v(10pt)
    #text(size: sz(theme.size.cover_subtitle), fill: muted)[#subtitle]
  ]
  #v(1.1cm)
  #align(center)[
    #block(
      width: 64%,
      inset: (y: 10pt),
      stroke: (top: 1.4pt + ink, bottom: 1.4pt + ink),
    )[
      #kv-grid((
        ("企业", company),
        ("任务", task-id),
        ("日期", date-text),
      ))
    ]
  ]
  #v(0.9cm)
  #align(center)[
    #if draft {
      box(
        stroke: 1pt + warnc,
        inset: (x: 12pt, y: 7pt),
        radius: 3pt,
      )[#text(size: sz(11), weight: 700, fill: warnc)[#theme.draft_mark]]
    } else {
      text(size: sz(9), tracking: 2pt, fill: warnc, if simulation [合成数据演练 · 不用于交易或记账] else [#theme.confidential])
    }
  ]
]

// 精炼版封面“方案要素卡”：把主推结构、月采购敞口、期初价、方案日期与出品方放在封面
#let cover-card(items) = {
  v(10pt)
  align(center)[
    #block(
      width: 84%,
      inset: (x: 14pt, y: 11pt),
      stroke: (left: 2.2pt + accent),
      fill: rgb("#f7f9fc"),
      radius: 2pt,
    )[
      #text(size: sz(theme.size.body), weight: 700, fill: ink)[方案要素卡]
      #v(4pt)
      #grid(
        columns: (6.8em, 1fr),
        row-gutter: 4pt,
        column-gutter: 10pt,
        ..items.map(p => (
          text(fill: muted, size: sz(theme.size.table), p.at(0)),
          text(fill: ink, size: sz(theme.size.table), p.at(1)),
        )).flatten(),
      )
    ]
  ]
}

#let toc() = [
  #heading(level: 1, outlined: false)[目　录]
  #v(6pt)
  #outline(
    title: none,
    depth: 2,
    // Typst 的 level 从 0 开始：0=一级，1=二级
    indent: (level) => if level == 0 { 0pt } else { 2em },
  )
]
