// Projections belong to the current calculation. A preview never enters the option picker.
const causes = {
  premium_budget_exceeded: "权利金超过预算",
  stress_liquidity_budget_exceeded: "固定压力资金峰值超过上限",
  short_options_not_permitted: "结构包含禁用的卖出腿",
  path_options_not_permitted: "结构包含禁用的路径期权"
};
const batches = {INVENTORY:"库存", DEFERRED:"延迟定价", REPLENISH:"补采"};

function structure(product) {
  if (product === "FUTURE") return "期货按价格变动线性抵补，留意追加保证金。";
  if (product.includes("COLLAR")) return "领口通过卖出另一侧期权抵减成本，同时承担履约义务并限制有利收益。";
  if (product.includes("BARRIER")) return "敲入期权须在约定观察日触及障碍，未敲入时没有赔付。";
  if (product.includes("ASIAN")) return "亚式期权按约定均价结算，需检查观察日与业务定价日是否一致。";
  return "买入期权保留有利价格变化的收益，须预付权利金。";
}

export function decisionPanels({byId, element: el, captionOf, scenarioNames, inWan, frequency,
                                signed, labelOf, preview, prepare}) {
  const context = byId("decision-context");
  const outcome = byId("decision-outcome");
  const box = byId("decision-preview");
  const line = (text, cls="dv-note") => el("p",text,cls);
  const block = cls => el("div",null,cls);
  const diff = n => signed.format(n/10000);
  const tone = n => n < 0 ? "dv-loss" : "dv-gain";
  function button(text, click) {
    const b = el("button",text);
    b.type = "button";
    b.onclick = click;
    return b;
  }
  function exposures(result) {
    const head = block("dv-head");
    head.append(el("h2","敞口怎样形成"), el("small","RiskCase 风险路径  →  Derivative 分期核定"));
    const grid = block("dv-grid");
    const scale = Math.max(1,...Object.values(result.decision.windows).flat().map(x=>Math.abs(x.tonnes)));
    for (const [date, legs] of Object.entries(result.decision.windows)) {
      const net = result.exposure[date];
      const card = block("dv-window");
      const title = block("dv-head");
      title.append(el("b",date+" 定价窗口"),el("strong",signed.format(net)+" 吨 · "+
        (net > 0 ? "防跌" : net < 0 ? "防涨" : "已抵销"),tone(net)));
      card.append(title);
      for (const {kind,tonnes,batch} of legs) {
        const row = block("dv-leg");
        const track = block("dv-track");
        const bar = el("i",null,tone(tonnes));
        bar.style.width = Math.abs(tonnes)/scale*50+"%";
        track.append(bar);
        row.append(el("span",batches[batch] ? batches[batch]+" · "+kind : kind),track,el("b",signed.format(tonnes)+" 吨"));
        card.append(row);
      }
      grid.append(card);
    }
    context.append(head,grid,line("按业务定价日分摊，固定金额不计入敏感量。正值怕跌，负值怕涨。已有期货已计入，各期分别核对。"));
    const flow = block("dv-flow");
    const {advice:a,decision:d} = result;
    flow.append(el("b",a?.usage?.test ? "模拟接口设计" : a ? "智能体设计" : "离线规则比较"),
      el("span",result.count+" 个候选"), el("span",result.eligible+" 个通过约束"),
      el("span",result.options.length+" 个代表方案"));
    context.append(flow);
    if (a?.need) context.append(line(a.need));
    if (a?.designs) context.append(line("本轮设计 "+a.designs.length+" 组结构"+
      (a.previous?.length ? "，初稿被淘汰后调整过一次。" : "。")+
      (a.explanation_source==="VERIFIED_METRICS" ? a.rationale : "")));
    const reasons = Object.entries(d.failures).map(([k,n])=>(causes[k] || k)+" "+n+" 个");
    if (reasons.length) context.append(line("淘汰原因可重叠 · "+reasons.join("　")));
  }

  function chart(base, m) {
    const figure = el("figure",null,"dv-plot");
    const rows = Object.entries(m.stress_contributions_cny).map(([k,v])=>[k,base.stress_contributions_cny[k],v]);
    const max = Math.max(1,...rows.flatMap(([,a,b])=>[Math.abs(a),Math.abs(b)]));
    const head = block("dv-row dv-caption");
    for (const label of ["固定情景","经营贡献 · 万元","原保护","当前","变化"]) head.append(el("span",label));
    figure.append(head);
    for (const [key,a,b] of rows) {
      const row = block("dv-row");
      const track = block("dv-track");
      track.setAttribute("aria-hidden","true");
      for (const v of [a,b]) {
        const bar = el("i",null,tone(v));
        bar.style.width = Math.abs(v)/max*50+"%";
        track.append(bar);
      }
      row.append(el("span",scenarioNames[key] || key),track,el("span",inWan(a)),
        el("b",inWan(b)),el("strong",diff(b-a),tone(b-a)));
      figure.append(row);
    }
    figure.append(el("figcaption","灰条为保留原有保护，青条为当前查看。中线左侧为负，右侧为正。每行使用同一条压力路径。"));
    return figure;
  }

  function inspect(result, option, base) {
    if (!result.decision) return;
    const m = option.metrics;
    const head = block("dv-head");
    head.append(el("h3","保护效果与代价"), el("small","当前查看 · "+labelOf(option,result)));
    const intent = option.positions.map(p=>{
      const leg = option.contract.legs.find(x=>x.contract_month===p.contract_month);
      const window = leg?.expiry && result.exposure[leg.expiry] !== undefined ? leg.expiry+" 窗口 → " : "";
      return window+p.contract_month.slice(5)+" 月合约"+(p.direction>0?"防涨":"防跌")+" · "+structure(p.product);
    });
    const changes = Object.entries(m.stress_contributions_cny)
      .map(([key,v])=>({key,amount:v-base.stress_contributions_cny[key]}))
      .sort((x,y)=>y.amount-x.amount);
    const best=changes[0], worst=changes.at(-1);
    const tradeoffs=[];
    if (best?.amount>0) tradeoffs.push("「"+(scenarioNames[best.key]||best.key)+"」改善最多，增加 "+inWan(best.amount)+" 万元");
    if (worst?.amount<0) tradeoffs.push("「"+(scenarioNames[worst.key]||worst.key)+"」代价最大，减少 "+inWan(-worst.amount)+" 万元");
    const summary = block("dv-actions");
    summary.append(el("b","指定前复核"));
    const amount = result.rules.incremental_liquidity_budget_cny;
    summary.append(line("固定压力峰值 "+inWan(m.peak_cny)+" 万元，预算 "+inWan(amount)+" 万元。"));
    if (result.model.status === "READY") {
      const repeats = Object.values(option.holdouts).map(v=>frequency(v.liquidity_over_budget_frequency));
      summary.append(line("主样本资金 P95 为 "+inWan(m.p95_liquidity_cny)+" 万元，超预算 "+
        frequency(m.liquidity_over_budget_frequency)+(repeats.length?"，复测 "+repeats.join(" / "):"")+"。"));
      if (m.risk_status==="REVIEW") summary.append(line("资金部门 · 按结算日核对可用额度和追保安排，再比较缩量成本。","dv-alert"));
    } else summary.append(line("随机资金风险未评估，不能据此认定没有超限。"));
    const windows = Object.entries(result.dynamic?.plans?.[option.id] || {});
    for (const [date,w] of windows) {
      if (w.reversals || w.amplified) summary.append(line(date+" · "+(w.reversals?"出现方向反转":"敞口放大")+"，业务与风控需核对剩余订单及保护数量。","dv-alert"));
      else if (w.checkpoint?.absolute_change>0) summary.append(line(date+" · 首次观察后敞口可能扩大，复核购销定价进度。","dv-alert"));
    }
    const breaches = Object.values(result.pricing?.trials || {}).filter(t=>t.options[option.id]?.issues.length).length;
    if (breaches) summary.append(line("定价人员 · "+breaches+" 组换模超限，核对报价及剩余额度。","dv-alert"));
    const links = block("dv-links");
    for (const [id,name] of [["dynamic-risk","分期复核"],["pricing-strip","估值依据"]]) {
      if ((id==="dynamic-risk" && windows.length) || (id==="pricing-strip" && result.pricing)) {
        links.append(button(name+" ↓",()=>byId(id).scrollIntoView({block:"start"})));
      }
    }
    summary.append(links);
    const columns = block("dv-columns");
    columns.append(chart(base,m),summary);
    outcome.replaceChildren(head,el("strong",captionOf(option)),
      ...intent.map(text=>line(text)),
      line(tradeoffs.length?"相对原保护，"+tradeoffs.join("。")+"。":"各条固定路径下的经营贡献与原保护一致。","dv-emphasis"),columns);
  }

  let reset = ()=>{};
  function scenarios(result) {
    const ref = result.options.find(o=>o.id===result.reference);
    const m = ref.metrics;
    const buttons = block("dv-links");
    const content = block("dv-trial");
    content.setAttribute("aria-live","polite");
    const names = {short_options:"禁止卖出期权",liquidity:"资金上限降至 60 万",premium:"权利金上限降至 20 万"};
    function select(trial) {
      for (const b of buttons.children) b.setAttribute("aria-pressed",String(b.dataset.key===(trial?.key || "")));
      content.hidden = !trial;
      content.replaceChildren();
      if (trial) {
        const grid = block("dv-grid");
        function side(name,count,option,worst,peak,premium) {
          const card = block("dv-result");
          card.append(el("small",name+" · "+count+" 个可行"),el("b",captionOf(option)),
            line("最差贡献 "+inWan(worst)+"　资金峰值 "+inWan(peak)+"　权利金 "+inWan(premium)));
          grid.append(card);
        }
        side("本轮程序参照",result.eligible,ref,m.worst_contribution_cny,m.peak_cny,m.net_paid_premium_budget_cny);
        side("条件预览",trial.eligible,trial,trial.worst,trial.peak,trial.premium);
        const reason = trial.reasons.length ? "原参照被排除，"+trial.reasons.map(k=>causes[k]).join("、") :
          trial.same ? "原参照仍可行，程序参照未变" : "原参照仍可行，程序参照发生变化";
        content.append(grid,line(reason+"。最差贡献变化 "+diff(trial.worst-m.worst_contribution_cny)+
          " 万元，资金峰值变化 "+diff(trial.peak-m.peak_cny)+" 万元。","dv-emphasis"),
          line("只读预览 · 金额为万元。仅重检固定约束与排序，不更新模拟、换模或 AI 推荐。恢复本轮后方可指定。"));
        if (prepare) content.append(button("将此条件填入重算表单 →",()=>{
          select(null);
          prepare(trial.key,trial.value);
        }));
      }
      preview(Boolean(trial));
    }
    reset = ()=>{ if (!content.hidden) select(null); };
    for (const trial of result.decision.previews) {
      const b = button(names[trial.key],()=>select(trial));
      b.dataset.key = trial.key;
      b.setAttribute("aria-pressed","false");
      buttons.append(b);
    }
    if (buttons.children.length) {
      const back = button("恢复本轮",reset);
      back.dataset.key = "";
      back.setAttribute("aria-pressed","true");
      buttons.append(back);
      content.hidden = true;
      box.append(el("h3","改变一个条件，程序参照会怎么变？"),buttons,content);
    }
    box.append(line((result.decision.previews.length?"只提供比原条件更严格的预设。":"当前条件已达到或严于全部预设。")+
      "下表与专业明细始终来自本轮正式测算。"));
  }
  function start(result) {
    reset = ()=>{};
    preview(false);
    for (const panel of [context,outcome,box]) {
      panel.replaceChildren();
      panel.hidden = !result.decision;
    }
    if (result.decision) {
      exposures(result);
      scenarios(result);
    }
  }
  return {start, inspect, reset:()=>reset()};
}
