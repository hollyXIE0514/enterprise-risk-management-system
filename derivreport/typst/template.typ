// template.typ —— 版面：页面、页眉页脚、标题层级、水印
// 用法：#show: report.with(company: …, title: …, draft: true)

#import "components.typ": *

// 正文是否开始：封面与目录不显示页码/页眉，正文从第 1 章重新计为第 1 页
#let body-started = state("body-started", false)

#let report(
  body,
  company: "",
  report-title: "",
  draft: true,
  simulation: false,
  sign-line: "",
) = {
  set document(title: report-title, author: company)

  set page(
    paper: theme.page.paper,
    margin: (x: theme.page.margin_x_cm * 1cm, y: theme.page.margin_y_cm * 1cm),
    header: context {
      if body-started.get() [
        #grid(
          columns: (1fr, auto),
          text(size: sz(8.5), fill: muted)[#company　·　#report-title],
          text(size: sz(8.5), fill: muted, if simulation [仿真演练] else [机 密]),
        )
        #v(-6pt)
        #line(length: 100%, stroke: 0.5pt + linec)
      ]
    },
    footer: context {
      if body-started.get() {
        set text(size: sz(8.5), fill: muted)
        let p = counter(page).get().first()
        let total = counter(page).final().first()
        grid(
          columns: (1fr, auto, 1fr),
          [],
          align(center)[#p / #total],
          // 签署行只在末页出现，避免每页刷屏
          align(right)[
            #if p == total and sign-line != "" [#sign-line] else if simulation [合成台账 · 仅供测试] else [AI 生成内容]
          ],
        )
      }
    },
    background: if draft {
      place(
        center + horizon,
        rotate(-28deg, text(size: sz(58), tracking: 8pt, fill: ink.transparentize(91%), theme.draft_mark)),
      )
    } else {
      none
    },
  )

  set text(font: theme.font.zh, size: sz(theme.size.body), lang: "zh", fill: rgb("#1f2937"))
  set par(justify: true, leading: 0.78em)

  show heading.where(level: 1): it => block(
    width: 100%,
    above: 4pt,
    below: 12pt,
  )[
    #text(size: sz(theme.size.h1), weight: 700, fill: ink, it.body)
    #v(3pt)
    #line(length: 100%, stroke: 1.1pt + ink)
  ]

  show heading.where(level: 2): it => block(
    above: 12pt,
    below: 6pt,
  )[
    #text(size: sz(theme.size.h2), weight: 700, fill: accent, it.body)
  ]

  body
}
