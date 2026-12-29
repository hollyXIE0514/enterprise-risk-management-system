"use strict";
import {decisionPanels} from "./decision.js";

// Both entry points share the controls, validation, run polling and result rendering.
export function mountAnalysis(root, { service = "", archived, initial, workflow, active = () => true } = {}) {
let disposed = false;
const byId = (id) => root.getElementById(id);
const runButton = byId("run");
const results = byId("results");
const progress = byId("run-progress");
const chart = byId("replay-chart");
const viewButtons = [...root.querySelectorAll(".workspace-nav [data-view]")];
const stageMarkers = [...root.querySelectorAll(".run-flow li")];
const recordButton = root.querySelector('[data-detail="record-dialog"]');
const products = {
  FUTURE: "期货", AMERICAN_CALL: "场内美式看涨期权", AMERICAN_PUT: "场内美式看跌期权",
  LISTED_COLLAR: "场内领口组合", OTC_COLLAR: "场外领口",
  OTC_ASIAN_CALL: "场外亚式看涨期权", OTC_ASIAN_PUT: "场外亚式看跌期权",
  OTC_BARRIER_CALL: "场外障碍看涨期权", OTC_BARRIER_PUT: "场外障碍看跌期权",
};
const names = { CALL: "看涨期权", PUT: "看跌期权", FUTURE: "期货", LONG: "买入", SHORT: "卖出" };
const models = {
  LINEAR_FUTURE: "期货线性估值", BLACK76: "Black-76 模型", AMERICAN_FUTURES_TREE_300_STEPS: "CRR 二叉树模型",
  CONDITIONAL_PATH_MONTE_CARLO: "条件蒙特卡洛法",
};
const methodGuide = {
  AMERICAN_FUTURES_TREE_300_STEPS:["Cox–Ross–Rubinstein · 300 步","逐步比较立即行权与继续持有的价值，计入美式期权的提前行权权利。"],
  BLACK76:["Black-76 · 欧式期货期权","按各自执行价计算欧式买卖腿的价值，两腿相抵得到领口净价。"],
  CONDITIONAL_PATH_MONTE_CARLO:["Conditional Monte Carlo","按合约观察日模拟价格路径，对末次观察的收益做条件估值。"],
  LINEAR_FUTURE:["按建仓价与结算价的差额核算","按持仓方向和数量计算盈亏，核对逐日盯市现金流。"],
};
const greekNames = [
  ["delta", "Delta", "价格敏感度", "标的价格变动时，头寸相当于多少吨期货敞口。"],
  ["gamma", "Gamma", "敏感度变化", "标的每上涨 1,000 元/吨时，Delta 的局部变化。"],
  ["vega", "Vega", "波动率敏感度", "波动率每上升 1 个百分点时，估值的局部变化。"],
  ["theta", "Theta", "时间价值变化", "其他条件固定时，时间前进 1 个自然日的估值变化。"],
  ["rho", "Rho", "贴现率敏感度", "年化贴现率每上升 1 个百分点时，估值的局部变化。"],
];
const metricStatuses = {
  CHECKED: "已交叉复核", ANALYTIC: "解析计算", NOT_APPLICABLE: "不适用",
  UNSTABLE: "复核未通过", UNAVAILABLE: "无法计算",
};
const isNumber = (value) => typeof value === "number" && Number.isFinite(value);
const decimals = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
const fixedMoney = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const precise = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 6 });
const signed = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const signedMoney = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" });
const format = (value, unit = "", formatter = decimals) =>
  isNumber(value) ? `${formatter.format(value)}${unit ? ` ${unit}` : ""}` : "—";
const tenThousands = (value) => format(isNumber(value) ? value / 10000 : null, "万元");
const yuan = (value) => format(value, "元");
const perTonne = (value) => format(value, "元/吨");
const price = (value) => format(value / 10000, "万元/吨", signedMoney).replace(/^\+/, "");
const percent = (value) => `${signed.format(value * 100)}%`;
const totalGreeksStatus = {
  COMPLETE: "五项敏感度均已获得结果。", PARTIAL: "部分敏感度缺少可用结果，详见逐腿计算状态。",
  SUSPENDED: "本轮敏感度停估，详见逐腿计算状态。",
};

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined && content !== null) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function namedLeg(leg) {
  return [names[leg.side], names[leg.right]].filter(Boolean).join("") || products[leg.product] || leg.product;
}

function planName(legs) {
  return [...new Set(legs.map((leg) => products[leg.product] || leg.product))].join(" ＋ ") || "不新增套保";
}

function stat(label, value, note, highlighted = false) {
  const group = element("div");
  const body = element("dd");
  body.append(element("strong", value, highlighted ? "value highlight" : "value"));
  if (note) body.append(element("small", note));
  group.append(element("dt", label), body);
  return group;
}

function showOutcome(id, value, label, note, tone = "") {
  const line = element("div", undefined, "outcome-value");
  line.append(element("strong", value, `value ${tone}`.trim()), element("span", label));
  byId(id).replaceChildren(line, element("p", note, "outcome-note"));
}

function summarizeExcerpt(excerpt) {
  if (!excerpt) return null;
  const start = excerpt.points[0];
  const end = excerpt.points.at(-1);
  const peak = excerpt.points.reduce((highest, point) => point.price > highest.price ? point : highest);
  return { start, end, peak, rise: peak.price / start.price - 1, retreat: end.price / peak.price - 1 };
}

const scenarioNames = {
  FLAT: "价格不变", UP: "持续上涨", DOWN: "持续下跌", UP_THEN_DOWN: "先涨后跌",
  DOWN_THEN_UP: "先跌后涨", SPOT_BASIS_UP: "现货基差上升", SPOT_BASIS_DOWN: "现货基差下降",
};
const priorities = { protection: "控制极端亏损", liquidity: "降低资金峰值", premium: "降低权利金" };
const modelSource = result => result.advice?.usage?.test ? "模拟接口" : "AI";
const labelOf = (option, result) => [
  ...(result.recommendation===option.id ? [modelSource(result)+" 首选"] : result.backup===option.id ? [modelSource(result)+" 备选"] :
    !result.recommendation && result.advice?.candidate===option.id ? ["模型候选"] : []),
  ...(result.reference===option.id ? ["程序参照"] : []),
  ...option.views.map((name) => priorities[name]), ...(option.id === "BASELINE" ? ["比较基准"] : []),
].join(" / ") || "敏感性对照";
const captionOf = (option) => option.positions.map((p) =>
  p.contract_month.slice(5) + "月" + (p.direction > 0 ? "防涨" : "防跌") + products[p.product] + " " +
  p.quantity_tonnes + " 吨").join(" ＋ ") || "不新增套保";
const frequency = (value) => isNumber(value) ? format(value * 100) + "%" : "—";
const inWan = (value) => isNumber(value) ? format(value / 10000) : "—";
let previewing = false;
const decisions = decisionPanels({
  byId, element, captionOf, scenarioNames, inWan, frequency, signed, labelOf,
  preview(active) {
    previewing = active;
    workflow?.preview?.(active);
    toggleExport(false);
  },
  prepare: workflow ? workflow.prepare : (key, value) => {
    if (byId("dirty").textContent) return;
    if (key === "short_options") byId("short-options").checked = value;
    else byId(key).value = value / 10000;
    byId("policy").dispatchEvent(new Event("input"));
    byId("policy").scrollIntoView({block:"center"});
  }
});

function inspect(result, option) {
  const base = result.options.find((item) => item.id === "BASELINE").metrics;
  const m = option.metrics;
  const rules = result.rules;
  const excerpt = option.historical_excerpt;
  decisions.inspect(result, option, base);
  const rows = root.querySelectorAll("#comparison tbody tr");
  byId("inspect").value = option.id;
  workflow?.inspect?.(option.id);
  byId("receipt").replaceChildren();
  byId("designation-note").textContent = "当前查看 · " + captionOf(option) + "。仅用于本机仿真，不会交易或写入正式账簿。";
  byId("designate").textContent = option.id === "BASELINE" ? "确认不新增并出报告" : "指定当前方案并演练会计";
  toggleExport(false);
  rows.forEach((row, i) => {
    const active = result.options[i].id === option.id;
    row.classList.toggle("active", active);
    row.querySelector("button").setAttribute("aria-pressed", String(active));
  });
  const improvement = m.worst_contribution_cny - base.worst_contribution_cny;
  showOutcome("stress-outcome-content", tenThousands(m.worst_contribution_cny),
    scenarioNames[m.worst_scenario], "基准最差 " + tenThousands(base.worst_contribution_cny) +
    " · 变化 " + format(improvement / 10000, "万元", signedMoney), improvement < 0 ? "negative" : "highlight");
  showOutcome("history-outcome-content", tenThousands(m.peak_cny), "压力情景峰值",
    "预算 " + tenThousands(rules.incremental_liquidity_budget_cny) +
    " · 余量 " + tenThousands(rules.incremental_liquidity_budget_cny - m.peak_cny));
  const exposure = Object.entries(result.exposure).map(([day, qty]) =>
    day.slice(5) + (qty === 0 ? " 无敞口" : (qty > 0 ? " 怕跌 " : " 怕涨 ") + format(Math.abs(qty), "吨")));
  byId("summary").replaceChildren(
    stat("分期剩余敏感量", exposure.join(" / "), "已扣除原有保护"),
    stat("当前查看 · " + labelOf(option,result), captionOf(option), "平价情景成本 " + tenThousands(m.flat_cost_cny), true),
    stat("补充评估 · 最差 " + frequency(result.tail_fraction) + " 路径平均目标缺口",
      result.model.status === "READY" ? tenThousands(base.tail_shortfall_cny) + " → " + tenThousands(m.tail_shortfall_cny) : "未计算",
      "经营贡献目标 " + tenThousands(rules.minimum_contribution_cny)));
  const warning = byId("warning");
  warning.dataset.review = String(m.risk_status === "REVIEW");
  const repeated = Object.values(option.holdouts).map((v) => frequency(v.liquidity_over_budget_frequency));
  warning.textContent = result.model.status === "READY" ?
    (m.risk_status === "REVIEW" ? "资金需复核。" : "样本内未发现资金超限。") +
    "主样本资金 P95 为 " + tenThousands(m.p95_liquidity_cny) + "，超限频率 " +
    frequency(m.liquidity_over_budget_frequency) + "，换种子复测 " + repeated.join(" / ") +
    "。模拟频率仅描述本次样本。" : result.model.reason + "，未评估随机路径下的资金超限风险。";
  const changed = Object.entries(result.sensitivity).filter(([, k]) => k !== result.reference);
  byId("sensitivity").textContent = changed.length ?
    "固定资格集合，逐条移出评分情景。" + changed.map(([s, k]) =>
      "移出「" + scenarioNames[s] + "」后，程序参照变为" + captionOf(result.options.find((o) => o.id === k))).join("。") + "。" :
    "固定资格集合，逐条移出评分情景后，程序参照保持一致。";
  byId("stress-table").replaceChildren(table(["情景 · 万元", "基准贡献", "方案贡献", "变化", "资金峰值"],
    Object.entries(m.stress_contributions_cny).map(([s, v]) => [scenarioNames[s], inWan(base.stress_contributions_cny[s]),
      inWan(v), inWan(v - base.stress_contributions_cny[s]), inWan(m.stress_peak_liquidity_cny[s])])));
  byId("quantity-table").replaceChildren(option.neighbours.length ?
    table(["月份", "数量变化（吨）", "最差贡献（万元）", "资金峰值（万元）", "约束检查"],
      option.neighbours.map((v) => [v.series.slice(-6), v.from_tonnes + " → " + v.tonnes, inWan(v.worst_cny),
        inWan(v.peak_cny), v.issues.length ? "未通过" : "通过"]), { caption: "单期增减 1 吨，其他条件固定，仅作敏感性观察" }) :
    element("p", "本方案没有可检验的相邻吨数。", "table-note"));
  contractTable(option.contract);
  pricingPanel(result, option);
  dynamicPanel(result, option);
  greekCards(option.contract);
  replayPanel(excerpt, summarizeExcerpt(excerpt));
}

function comparison(result) {
  decisions.start(result);
  const rules = result.rules;
  byId("valuation").textContent = "碳酸锂 · 估值日 " + result.valuation_date;
  byId("scope").textContent = rules.objective_label + " · " + result.eligible + " / " + result.count +
    " 个方案通过约束 · 表内金额单位为万元 · 点击方案查看详情";
  const ready = result.model.status === "READY";
  const headers = ["比较视角", "产品与数量", "最差贡献", "权利金占用", "资金峰值"];
  if (ready) headers.push("模拟资金 P95", "超限频率", "资金提示");
  const rows = result.options.map((o) => {
    const m = o.metrics;
    const cells = [labelOf(o,result), captionOf(o), inWan(m.worst_contribution_cny), inWan(m.net_paid_premium_budget_cny), inWan(m.peak_cny)];
    if (ready) cells.push(inWan(m.p95_liquidity_cny), frequency(m.liquidity_over_budget_frequency),
      m.risk_status === "REVIEW" ? "需复核" : "样本内未超限");
    return cells;
  });
  const grid = table(headers, rows);
  grid.querySelectorAll("tbody tr").forEach((row, i) => {
    const option = result.options[i];
    const button = element("button", captionOf(option));
    button.type = "button";
    button.onclick = () => inspect(result, option);
    row.cells[1].replaceChildren(button);
    if (option.metrics.risk_status === "REVIEW") row.cells[row.cells.length - 1].classList.add("review");
  });
  byId("comparison").replaceChildren(grid);
  const picker = byId("inspect");
  picker.replaceChildren(...result.options.map((o) => new Option(labelOf(o,result) + " · " + captionOf(o), o.id)));
  picker.onchange = () => inspect(result, result.options.find((o) => o.id === picker.value));
  byId("method").textContent = "防护视角先比较最大亏损及极端情景平均亏损。低资金和低权利金视角要求改善基准最差贡献。未找到改善方案时保留基准。" +
    "GARCH 与期后回放不参与程序排序。切换仅用于查看，未采纳或记账。" +
    (result.recommendation?"仅生成比较报告时按 "+modelSource(result)+" 首选展示。人工另选须确认指定。":"");
  const current = result.options.find(o => o.id === (workflow?.selected || workflow?.viewed));
  inspect(result, current || result.options.find((o) => o.id === (result.recommendation||result.reference)));
}

function toggleExport(busy) {
  const dirty = !!byId("dirty").textContent;
  byId("designate").disabled = byId("report-only").disabled = busy || dirty || previewing;
  byId("decision-preview").querySelectorAll("button").forEach(b => { b.disabled = busy || dirty; });
  runButton.disabled = byId("inputs").disabled = byId("inspect").disabled = busy;
  byId("comparison").querySelectorAll("button").forEach(button => { button.disabled = busy; });
}

const mode = byId("analysis-mode");
const online = () => Boolean(service && mode.value === "online");
const connection = byId("model-connection");
const probe = byId("probe-model");
let configured = false;
let usingTest = false;
function usageText(stats) {
  if (!stats) return "";
  const tokens = stats.tokens == null ? "Token 未返回" : stats.tokens.toLocaleString()+" Token";
  return [stats.test ? "本机接口测试" : stats.model, stats.stage, stats.attempts+" 次请求",tokens,
          "接口耗时 "+(stats.elapsed_ms/1000).toFixed(1)+" 秒"].join(" · ");
}
async function connectionInfo(test = false) {
  probe.disabled = true;
  connection.textContent = test ? "正在测试连接…" : "正在读取配置…";
  try {
    const res = await fetch(service+"/api/online", test ? {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({probe:true})
    } : {});
    const data = await res.json();
    if (!online() || disposed) return;
    if (!res.ok) throw Error(data.error || "无法获取模型配置");
    configured = test || data.configured;
    usingTest = data.test;
    probe.hidden = !configured;
    connection.textContent = test ? "测试成功 · "+usageText(data) :
      usingTest ? "本机接口测试，未调用外部模型" : configured ? data.model+" · 已配置，尚未测试" :
      "未配置密钥，请在项目根目录配置 .env 后重启工作台";
  } catch (error) {
    if (online()) connection.textContent = error.message;
  } finally { probe.disabled = false; }
}
if (service) {
  byId("model-mode").hidden = false;
  mode.onchange = () => {
    configured = false;
    probe.hidden = true;
    byId("model-note").hidden = !online();
    if (online()) void connectionInfo();
    else connection.textContent = "本地计算与规则写作";
  };
  probe.onclick = () => {
    if (usingTest || window.confirm("向 DeepSeek 发送简短连接测试，可能产生少量费用。继续吗？")) void connectionInfo(true);
  };
}
function showAdvice(result) {
  const advice = result?.advice;
  const panel = byId("online-notes");
  panel.hidden = !advice;
  if (!advice) return;
  byId("online-stats").textContent = usageText(advice.usage);
  const candidate = result.options.find(o=>o.id===advice.candidate);
  const body = byId("online-body");
  body.replaceChildren();
  const risk = advice.riskcase;
  const paragraphs = [];
  if (risk) {
    const peer = item => item.name+"（仿真相似度 "+(item.score*100).toFixed(1)+"%）";
    paragraphs.push(
      ["风险传导",risk.transmission],
      ["分期方向",risk.windows.map(w=>w.date+" "+w.direction+" "+Math.abs(w.net)+" 吨").join(" · ")],
      ["管理需求",risk.labels.join("、")+"。"+risk.requirement],
      ["可借鉴",peer(risk.reference)+"。"+risk.lesson],
      ["需警惕",peer(risk.caution)+"。"+risk.warning],
      ["待核实",risk.gap]
    );
    body.append(element("h3","RiskCase · 仿真研判"));
  }
  function paragraph([label,text]) {
    const line = element("p");
    line.append(element("strong",label),document.createTextNode(text));
    body.append(line);
  }
  paragraphs.forEach(paragraph);
  if (risk) body.append(element("h3","Derivative · 方案设计"));
  if (result.recommendation) {
    const backup=result.options.find(o=>o.id===result.backup);
    const counts=advice.coverage;
    const issues={premium_budget_exceeded:"权利金超限",stress_liquidity_budget_exceeded:"压力资金超限",
      short_options_not_permitted:"禁用卖出腿",path_options_not_permitted:"禁用路径期权",valuation_suspended:"定价停估"};
    const aims={liquidity:"资金",premium:"成本",protection:"防护",balance:"综合",terms:"条款",robustness:"稳健性"};
    paragraph(["设计约束",advice.need]);
    paragraph(["覆盖检查","全空间 "+counts.total+" 个，"+counts.eligible+" 个通过硬约束。模型设计覆盖 "+counts.designed+
      " 个可行新增方案，另有 "+counts.extra+" 个可供补选，保留不新增基准。"]);
    const details=element("details");
    details.append(element("summary","查看 "+advice.designs.length+" 组结构与淘汰原因"+(advice.previous.length?"（含一次调整）":"")));
    const rows=(plans,stage)=>plans.map(d=>[stage+" · "+aims[d.aim],d.legs.map(k=>{
      const r=result.pricing.records[k];
      return r.month+" "+products[r.product];
    }).join(" ＋ "),d.expanded,d.eligible,Object.entries(d.failures).map(([k,v])=>issues[k]+" "+v).join("、")||"—"]);
    details.append(table(["目标","工具组合","展开","通过","未通过原因（可重叠）"],
      [...rows(advice.previous,"初稿"),...rows(advice.designs,"设计")]));
    body.append(details);
    const review=(o,label)=>{
      const a=advice.audit[o.id], m=a.metrics;
      const line=element("div",undefined,"choice-card");
      const btn=element("button","查看"+label,"detail-button");
      btn.type="button";
      btn.onclick=()=>{if(!byId("inspect").disabled&&!byId("dirty").textContent)inspect(result,o);};
      line.append(element("strong",label+" · "+({DESIGN:"模型设计",COVERAGE:"核漏补选",BASELINE:"保留基准"})[a.source]),
        element("p",captionOf(o)),element("p","通过硬约束 · 防护排名 "+a.rank+" / "+counts.eligible+
          " · 最差贡献 "+tenThousands(m.worst)+" · 权利金 "+tenThousands(m.premium)+" · 资金峰值 "+tenThousands(m.peak)));
      if(m.repriced) line.append(element("p","实际换模 "+m.repriced+" 组，权利金含原估值 "+yuan(m.premium_min)+" 至 "+yuan(m.premium_max)+
        "，其中 "+m.breaches.length+" 组超限。"));
      else line.append(element("p","该方案没有可替换的期权报价。"));
      const warnings=[];
      if(a.dominated_by.length)warnings.push("有 "+a.dominated_by.length+" 个方案在最差贡献、权利金、峰值三项上均不差且至少一项更好");
      if(m.breaches.length)warnings.push("换模后有预算超限");
      if(m.over_frequency>0)warnings.push("模拟资金超限频率 "+frequency(m.over_frequency));
      if(warnings.length)line.append(element("p",warnings.join("。")+"。请在指定前复核。","decision-warning"));
      line.append(btn);
      return line;
    };
    const grid=element("div",undefined,"choice-grid");
    grid.append(review(candidate,modelSource(result)+" 首选"));
    if(backup)grid.append(review(backup,modelSource(result)+" 备选"));
    body.append(grid);
    const verified = advice.explanation_source==="VERIFIED_METRICS";
    paragraph([verified?"智能体侧重与测算复核":"模型取舍 · "+advice.priority+"　",advice.rationale]);
    if(advice.exception)paragraph([verified?"首选复核提示":"仍保留首选的理由",advice.exception]);
    if(advice.supplement)paragraph([verified?"补选来源":"补选理由",advice.supplement]);
    if(backup)paragraph([verified?"备选差异与复核":"备选适用条件",advice.backup_when]);
    paragraph(["程序独立复核",advice.review]);
    paragraph(["人工确认","本页仅为仿真建议，切换展示不会采纳方案或生成会计指定。"]);
    return;
  }
  [[risk?"设计约束":"需求分析",advice.need],["模型候选",captionOf(candidate)+"。"+advice.reason],["方案复核",advice.review]].forEach(paragraph);
  const choose = element("button","查看模型候选","detail-button");
  choose.type = "button";
  choose.onclick = () => {
    if (!byId("inspect").disabled && !byId("dirty").textContent) inspect(result,candidate);
  };
  body.append(choose);
}
async function waitForReport(receipt) {
  const started = Date.now();
  let failures = 0;
  while (!disposed && Date.now()-started < 36*60000) {
    await new Promise(resolve => setTimeout(resolve,1500));
    let state;
    try {
      const response = await fetch(service+"/api/run?id="+encodeURIComponent(runId));
      state = await response.json();
      if (!response.ok) throw Error(state.error);
      failures = 0;
    } catch (e) {
      if (++failures > 5) throw Error("暂时无法读取进度，请先检查任务档案，避免重复计费。");
      continue;
    }
    const pub = state.publication;
    if (pub?.status==="complete") return pub.receipt;
    if (pub?.status==="failed") throw Error(pub.error+" · "+usageText(state.usage));
    receipt.textContent = "报告处理中 · "+Math.floor((Date.now()-started)/1000)+" 秒 · "+usageText(state.usage);
  }
  throw Error("报告仍可能在后台处理，请先检查任务档案。");
}
async function exportReport(selected) {
  if (online() && !usingTest && !window.confirm("将调用 DeepSeek 分章写作、反方审核与证据核验，可能产生多次请求费用。确认生成本轮报告？")) return;
  const receipt = byId("receipt");
  toggleExport(true);
  receipt.textContent = "正在复算本轮结果、生成报告并核验引用，请稍候…";
  try {
    const response = await fetch(service + "/api/export", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: runId, selected_id: selected })
    });
    let data = await response.json();
    if (!response.ok) throw new Error(data.error);
    if (data.pending) data = await waitForReport(receipt);
    if (selected) {
      designatedId = selected;
      showRiskPlan(activeResult, activeResult.options.find(o=>o.id===byId("inspect").value));
    }
    const rows = data.accounting.relations || [];
    const note = rows.length ? rows.length + " 笔仿真凭证已复核" :
      selected === null ? "未指定，未建账" : "不新增套保，未建账";
    receipt.textContent = data.anchors + " 处引用通过核验 · " + note;
    for (const row of rows) {
      receipt.append(element("p", row.expiry + " · " + products[row.product] + " " +
        row.tonnes + " 吨 · " + row.conclusion, row.conclusion === "有效" ? "" : "review"));
    }
    const labels = { pdf:"比较报告 PDF", verify_sheet:"核查单", audit_package:"审计包",
      summary:"完整回执", journal:"仿真凭证", memo:"会计备忘录" };
    const links = element("div", "", "handoff-actions");
    for (const name of data.files) {
      const link = element("a", labels[name]);
      link.href = service + "/api/artifact?" + new URLSearchParams({ token: data.token, name });
      link.target = "_blank";
      link.rel = "noopener";
      links.append(link);
    }
    receipt.append(links);
    if (archived && data.archive) archived(data.archive, active());
    else if (window.parent !== window && data.archive) {
      window.parent.postMessage({ type: "simulation-archived", stamp: data.archive }, "http://127.0.0.1:8790");
    }
  } catch (error) {
    receipt.textContent = "未能获取回执。" + error.message;
  } finally {
    toggleExport(false);
  }
}

byId("report-only").onclick = () => exportReport(null);
byId("designate").onclick = () => exportReport(byId("inspect").value);

function settings() {
  return {
    ...(online() ? {online:true} : {}),
    objective: byId("objective").value, garch: byId("garch").checked,
    short_options: byId("short-options").checked, path_options: byId("path-options").checked,
    premium: Math.round(byId("premium").valueAsNumber * 1000000) / 100,
    liquidity: Math.round(byId("liquidity").valueAsNumber * 1000000) / 100,
    coverage: byId("coverage").valueAsNumber / 100,
  };
}

function showSettings(result) {
  const r = result.rules;
  byId("objective").value = r.objective;
  byId("garch").checked = result.model.status !== "DISABLED";
  byId("short-options").checked = r.allow_short_options;
  byId("path-options").checked = r.allow_path_options;
  byId("premium").value = r.premium_budget_cny / 10000;
  byId("liquidity").value = r.incremental_liquidity_budget_cny / 10000;
  byId("coverage").value = Number((r.max_coverage * 100).toFixed(8));
  byId("dirty").textContent = "";
}

function table(headers, rows, { caption, footer, className = "" } = {}) {
  const result = element("table", undefined, `data-table ${className}`.trim());
  if (caption) result.createCaption().textContent = caption;
  const heading = result.createTHead().insertRow();
  for (const title of headers) {
    const cell = element("th", title);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = result.createTBody();
  for (const [label, ...values] of rows) {
    const row = body.insertRow();
    const header = element("th", label);
    header.scope = "row";
    row.append(header, ...values.map((value) => element("td", value)));
  }
  if (footer) {
    const cell = result.createTFoot().insertRow().insertCell();
    cell.colSpan = headers.length;
    cell.textContent = footer;
  }
  const wrapper = element("div", undefined, "table-wrap");
  wrapper.tabIndex = 0;
  wrapper.append(result);
  return wrapper;
}

let designatedId;
let activeResult;
function showRiskPlan(result, option) {
  const target = byId("risk-plan");
  const designated = result.options.find(o=>o.id===designatedId);
  target.replaceChildren(element("strong", designated===option ? "人工指定" : "当前查看"),
    element("span",captionOf(option)));
  if (designated && designated!==option) {
    const back = element("button","返回人工指定方案","detail-button");
    back.type = "button";
    back.onclick = () => { if (!byId("inspect").disabled) inspect(result,designated); };
    target.append(back);
  }
}

function adoptedName(record, methods) {
  const leg = record.models[record.selected]?.legs[0];
  return methods[leg?.method] || leg?.method || methods[record.selected] || record.selected;
}

function showMethods(contracts,methods,productName) {
  const pane = byId("risk-methods");
  pane.replaceChildren();
  const groups = new Map();
  for (const [record,qty] of contracts) {
    const legs = record.models[record.selected]?.legs || [];
    const keys = new Set(legs.map(leg=>leg.method));
    if (record.product==="FUTURE") keys.add(record.selected);
    for (const key of keys) {
      if (!groups.has(key)) groups.set(key,{titles:[],legs:[]});
      const group=groups.get(key);
      group.titles.push(productName(record)+" "+qty+" 吨");
      group.legs.push(...legs.filter(leg=>leg.method===key));
    }
  }
  for (const [key,{titles,legs}] of groups) {
    const card=element("section",null,"adopted-method");
    const head=element("div",null,"method-heading");
    head.append(element("span","最终采用的定价方法"));
    const refs=[...new Set(legs.map(x=>methods[x.reference_method]||x.reference_method).filter(Boolean))];
    if (refs.length && legs.every(x=>x.reference_method && isNumber(x.difference) && isNumber(x.tolerance) && x.difference<=x.tolerance)) {
      head.append(element("span",refs.join("、")+"复核通过","method-verified"));
    }
    card.append(head,element("h4",methods[key]||key));
    const guide=methodGuide[key];
    if (guide) card.append(element("div",guide[0],"method-name"));
    card.append(element("strong",titles.join(" · ")));
    if (guide) card.append(element("p",guide[1]));
    pane.append(card);
  }
}

function riskReview(result,option,{changed,partial,breaches,level,spread,high,noise}) {
  const review = byId("risk-review");
  const analysis = result.advice?.pricing_views?.[option.id];
  const test = result.advice?.usage?.test;
  const heading = analysis ? (test ? "模拟接口研判" : "AI 模型风险研判") : "测算结果解读";
  const alert = breaches || partial || !changed.length;
  const verdict = breaches ? "换模可能突破预算" : !changed.length ? "缺少换模依据" :
    partial ? "仅有部分对照结果" : level;
  review.classList.toggle("review-needed",!!alert);
  const head = element("div",null,"review-heading");
  head.append(element("strong",heading),element("span",verdict));
  review.append(head);
  const explanation = !changed.length ? "没有其他模型实际替换本方案报价，无法判断换模会如何影响预算。" :
    "在已测范围内，组合权利金最高与最低相差 "+yuan(spread)+"。"+
    (breaches ? "有 "+breaches+" 组重算后超出权利金或资金峰值上限，需重新核定额度和覆盖量。" :
      "按最高权利金 "+yuan(high)+" 计算，预算还剩 "+yuan(result.rules.premium_budget_cny-high)+
      "。已测各组均满足权利金与压力资金约束。");
  review.append(element("p",explanation));
  if (analysis) {
    review.append(element("p",analysis.driver+analysis.action));
  } else if (changed.length && !breaches) {
    review.append(element("p",noise ? "部分价差可能来自抽样波动，建议增加模拟路径再判断差异。" :
      "建议核对相同日期与条款的独立报价，再确认实际保护成本。"));
  }
  if (result.pricing.market?.status==="NO_INDEPENDENT_QUOTES") {
    review.append(element("p","尚无同期独立报价。模型间价差只反映本次仿真中的敏感性，无法据此判断哪种模型最接近市场。","review-limit"));
  }
}

// Each bar is a signed deviation from the adopted price, on a shared scale in CNY/t.
function quoteChart(record, qty, scale, labels, methods, productName) {
  const card = element("figure",null,"risk-quote");
  const main = record.models[record.selected];
  const title = element("figcaption",productName(record)+" · "+qty+" 吨");
  card.append(title);
  if (!main) {
    card.append(element("p",record.product==="FUTURE" ? "采用期货线性估值，按建仓价和逐日盯市现金流核对。" : "本档无可用主估值。"));
    return card;
  }
  const rows = Object.entries(record.models).sort((a,b)=>a[1].net-b[1].net);
  title.append(element("small",rows.length+" 种估值"));
  const adopted = adoptedName(record,methods);
  card.append(element("p","采用 "+adopted+" · "+(record.selected==="LOGNORMAL_FUTURES"?"对数正态期货模型":labels[record.selected]||record.selected),"risk-method"));
  const head = element("div",null,"quote-line quote-head");
  for (const label of ["定价模型","净价","相对采用价","差额"]) head.append(element("span",label));
  card.append(head);
  for (const [key,m] of rows) {
    const chosen = key===record.selected;
    const diff = m.net-main.net;
    const line = element("div",null,"quote-line"+(chosen?" adopted":""));
    const track = element("span",null,"quote-track");
    track.setAttribute("aria-hidden","true");
    const bar = element("i",null,diff<0?"lower":"higher");
    bar.style.width = (scale ? 50*Math.abs(diff)/scale : 0)+"%";
    track.append(bar);
    line.append(element("span",chosen?adopted:labels[key]||key),element("span",format(m.net,"",fixedMoney)),track,
      element("span",chosen?"采用":format(diff,"",signedMoney)));
    card.append(line);
  }
  const stats=record.dispersion;
  if (stats) card.append(element("p","极差 "+perTonne(stats.spread)+" · 标准差 "+perTonne(stats.std),"quote-foot"));
  if (record.within_sampling_noise) card.append(element("p","抽样误差可能掩盖模型差异。","risk-caution"));
  if (stats && stats.min<0 && stats.max>=0) card.append(element("p","理论净价跨零，需核对买卖腿和点差。","risk-caution"));
  return card;
}

function riskOverview(result, option, focus, affected, labels, methods, productName) {
  const {records,market,trials} = result.pricing;
  const metrics = byId("risk-metrics"), charts = byId("risk-charts"), notes = byId("risk-notes");
  showRiskPlan(result,option);
  metrics.replaceChildren();
  charts.replaceChildren();
  notes.replaceChildren();
  const contracts = [...focus].map(([id,qty])=>[records[id],qty]);
  showMethods(contracts,methods,productName);
  byId("risk-review").replaceChildren();
  const options = contracts.map(([record])=>record).filter(r=>r.product!=="FUTURE");
  if (!options.length) {
    notes.append(element("p",contracts.length ? "仅持有期货，期权模型比较不适用。" :
      "保留原有保护，本方案没有新增合约，期权定价与换模比较不适用。"));
    return;
  }
  const base = option.metrics.net_paid_premium_budget_cny;
  const changed = affected.map(t=>t.options[option.id]);
  const costs = [base,...changed.map(x=>x.premium)];
  const low = Math.min(...costs), high = Math.max(...costs);
  const spread = high-low;
  const partial = options.some(r=>Object.keys(r.models).length<2 || Object.keys(r.excluded).length) ||
    Object.values(trials).some(t=>t.unavailable.some(id=>focus.has(id)));
  const breaches = changed.filter(x=>x.issues.length).length;
  const ratio = changed.length && base>=0.01 ? spread/base : null;
  const warning = breaches>0 || partial || !changed.length;
  const level = !changed.length ? "暂无换模对照" : partial ? "对照不完整" : ratio===null ? "基数过小，未分档" :
    "权利金敏感性"+(ratio<.01?"低":ratio<.05?"中等":"高");
  const share = ratio===null ? "—" : (ratio*100).toFixed(3)+"%";
  function metric(name, value, hint, caution=false) {
    const cell = element("div",null,caution?"caution":"");
    cell.append(element("span",name),element("strong",value),element("small",hint));
    metrics.append(cell);
  }
  metric("主模型权利金占用",yuan(base), "含点差 · 组合合计");
  metric("换模区间（含主模型）",changed.length ? yuan(low)+" 至 "+yuan(high) : "—",
    changed.length ? "组合极差 "+yuan(spread) : "无可替换报价");
  metric("极差占主模型权利金",share,level,partial || ratio>=.05);
  metric("换模后预算",breaches ? breaches+" 组超限" : changed.length ? "已测组均未超限" : "未评估",
    "本方案实际换模 "+changed.length+" 组",warning);
  riskReview(result,option,{changed,partial,breaches,level,spread,high,noise:options.some(r=>r.within_sampling_noise)});
  if (breaches) {
    const failed = Object.entries(trials).filter(([,t])=>t.options[option.id].issues.length);
    notes.append(element("p","请复核预算。超限组为 "+failed.map(([k])=>labels[k]||k).join("、")+"。","risk-caution"));
  }
  if (partial) notes.append(element("p","部分合约缺少有效对照，区间只覆盖已完成的测算。","risk-caution"));
  const differences = options.flatMap(r=>Object.values(r.models).map(m=>Math.abs(m.net-r.models[r.selected].net)));
  const scale = Math.max(0,...differences);
  for (const [r,qty] of contracts) charts.append(quoteChart(r,qty,scale,labels,methods,productName));
  const reasons = [...new Set(options.map(r=>r.reason).filter(Boolean))];
  notes.append(element("p","选模依据　"+reasons.join("。")+"。"+
    (market?.status==="NO_INDEPENDENT_QUOTES"?"缺少同期独立报价，无法检验市场 RMSE 和 MAE。":"")));
  notes.append(element("p","图中为每吨理论净价（元），不含点差。柱长表示与采用价的差额，向左更低，向右更高。组合区间按实际换模重算。"));
  if (ratio!==null && !partial) notes.append(element("p","权利金敏感性按仿真口径分档。低于 1% 为低，1% 至不足 5% 为中等，5% 及以上为高。分档不参与选模或推荐。"));
}

function dynamicPanel(result, option) {
  const panel = byId("dynamic-risk");
  const data = result.dynamic;
  const windows = data?.plans[option.id];
  const expanded = panel.querySelector("details")?.open;
  panel.replaceChildren();
  panel.hidden = !windows;
  if (!windows) return;
  const priority = result.advice?.dynamic_views?.[option.id];
  const tone = value => isNumber(value) ? format(value,"吨",signed) : "待复核";
  const shock = p => "期价 " + signed.format(p.move) + "% · 隐波 " + signed.format(p.vol_pp) + " 个百分点";
  const info = text => element("p",text,"dr-note");
  const entries = Object.entries(windows).sort(([a],[b])=>a.localeCompare(b));
  const cards = element("div",null,"dr-pair");
  const detail = element("details");
  detail.open = !!expanded;
  detail.append(element("summary","查看价格与隐波热力图 · 首次观察后模拟"));
  panel.append(element("h3","分期保护复核"),element("p",captionOf(option),"dr-name"),
    info("正值怕跌，负值怕涨。各期净 Delta = 未锁价业务 + 已有保护 + 新增工具 Delta，两个窗口分开看。"),cards,detail);
  const labels = entries.map(([end],i)=>(i ? "远端" : "近端")+" · "+end);
  entries.forEach(([end,w],i)=>{
    const card = element("article");
    const head = element("h4",labels[i]);
    if (priority===end) head.append(element("span",result.advice?.usage?.test ? "模拟接口优先复核" : "智能体优先复核"));
    card.append(head,element("div",tone(w.current.net),"dr-value"),
      info("新增前 "+tone(w.before)+"　新增工具 "+tone(w.current.delta)));
    const a = w.adverse;
    if (!w.quote_id) card.append(element("p","本期未新增工具，原有价格风险保留。"));
    else if (a) card.append(element("p","原敞口不利方向中，剩余绝对敞口最大时为 "+tone(a.net)+"（"+shock(a)+"）。"));
    else card.append(element("p","没有可用于比较的不利方向格点。"));
    const warnings = [];
    if (w.reversals) {
      const example = w.points.find(p=>p.net*w.before<0);
      warnings.push(w.reversals+" 格方向反转，例如"+shock(example)+" 时净额 "+tone(example.net));
    }
    if (w.amplified) warnings.push(w.amplified+" 格超过原敞口绝对值");
    if (Object.values(w.missing).some(Boolean)) warnings.push("部分指标待复价，极值仅含有效点");
    if (w.checkpoint) {
      const cp=w.checkpoint;
      const drift="行情不变，假设 "+cp.date+" 首次观察后净额 "+tone(cp.points[1].net);
      if (cp.absolute_change>0) warnings.push(drift+"，绝对敞口扩大 "+format(cp.absolute_change,"吨"));
      else card.append(info(drift));
    }
    if (warnings.length) card.append(element("p",warnings.join(" · "),"dr-alert"));
    const trigger = w.amplified || w.reversals ? "核对剩余订单量与工具方向，再比较缩量方案。" :
      w.checkpoint?.absolute_change>0 ? "核对购销定价进度与工具期限，按剩余业务量复算保护。" :
      !w.quote_id ? "订单量变化时复核未覆盖量和预算。" :
      !a ? "补核可用行情与条款后重估。" :
      "接近上述情景或定价进度改变时，更新剩余数量并复算资金需求。";
    card.append(info("复核建议 · "+trigger));
    cards.append(card);
  });
  const bar = element("div",null,"dr-bar"), plots = element("div",null,"dr-pair"), key = info("");
  detail.append(bar,key,plots);
  const metrics = {net:["净 Delta","吨"],gamma:["工具 Gamma","吨 / 每千元每吨"],vega:["工具 Vega","元 / 每隐波百分点"]};
  const buttons = {};
  const heatNumber = (n,metric) => {
    if (!isNumber(n)) return "—";
    return n!==0 && Math.abs(n)<.01 ? n.toExponential(1) :
      metric==="gamma" ? String(+n.toFixed(4)) : signed.format(n);
  };
  function draw(metric) {
    plots.replaceChildren();
    for (const [k,b] of Object.entries(buttons)) b.setAttribute("aria-pressed",String(k===metric));
    const [name,unit] = metrics[metric];
    key.textContent = name+"（"+unit+"） · 纵轴为隐波变动（百分点），横轴为期价变动。蓝色为正，橙色为负，颜色越深绝对值越大，横线表示待复核。选格查看详情。";
    const max = Math.max(1e-12,...entries.flatMap(([,w])=>w.points.map(p=>Math.abs(p[metric]??0))));
    entries.forEach(([,w],i)=>{
      const plot = element("article"), grid = element("div",null,"dr-map"), readout = element("p",null,"dr-readout");
      readout.setAttribute("aria-live","polite");
      plot.append(element("h4",labels[i]),grid,readout);
      grid.append(element("span","隐波"),...data.price_moves.map(m=>element("span",signed.format(m)+"%")));
      w.points.forEach((p,index)=>{
        if (index%data.price_moves.length===0) grid.append(element("span",signed.format(p.vol_pp)));
        const value=p[metric], cell=element("button",heatNumber(value,metric));
        cell.type="button";
        cell.setAttribute("aria-label",labels[i]+" "+shock(p)+" "+name+" "+(isNumber(value)?precise.format(value)+unit:"待复核"));
        const rgb=value<0?"228,123,42":"45,129,214";
        cell.style.backgroundColor=isNumber(value)?"rgba("+rgb+","+(0.045+0.30*Math.abs(value)/max)+")":"#eee";
        const pick=()=>{
          for (const c of grid.querySelectorAll("button")) c.setAttribute("aria-pressed",String(c===cell));
          readout.textContent=shock(p)+" ｜ "+perTonne(p.forward)+" · 隐波 "+decimals.format(p.volatility*100)+"%"+
            " ｜ 工具 Delta "+tone(p.delta)+" · 净额 "+tone(p.net)+" · Gamma "+format(p.gamma,"吨",precise)+" · Vega "+yuan(p.vega);
        };
        grid.append(cell);
        cell.onclick=cell.onfocus=pick;
        if (!p.vol_pp && !p.move) pick();
      });
      const cp=w.checkpoint;
      if (cp) {
        plot.append(element("strong","假设首次观察后 · "+cp.date),info("未新增前剩余 "+tone(cp.before)));
        for (const p of cp.points) {
          const state = p.observation;
          const note = !state ? "" : "barrier_hit" in state ? (state.barrier_hit?" · 已触及障碍":" · 未触及障碍") :
            " · 已观察均价 "+perTonne(state.observed_average_cny_per_tonne);
          plot.append(element("p","期价 "+signed.format(p.move)+"%　净额 "+tone(p.net)+note));
        }
      }
      plots.append(plot);
    });
  }
  for (const [metric,[name]] of Object.entries(metrics)) {
    const b=buttons[metric]=element("button",name);
    b.type="button";
    b.onclick=()=>draw(metric);
    bar.append(b);
  }
  draw("net");
  detail.append(info("估值日固定条款、数量及主定价模型，假设期现等额变动。中心点采用合约复验结果，其他点为情景试算。首次观察假设价格一次变动后保持、隐波不变且未提前行权，剔除已定盘权重。未使用未来实盘行情。"));
  panel.append(info((priority?"推荐前已对 "+result.eligible+" 个可行方案各期进行 9 格比较。":"")+
    "当前方案每期细查 25 格。局部敏感度不代表到期损益，情景点仅供复核，未设企业调仓阈值。"));
}

function pricingPanel(result, option) {
  const strip = byId("pricing-strip");
  const {pricing} = result;
  strip.hidden = !pricing;
  if (!pricing) return;
  const {records, trials} = pricing;
  const focus = new Map(option.contract.legs.map(leg => [leg.offer_id,leg.quantity_tonnes]));
  const labels = {LOGNORMAL_FUTURES:"对数正态", BACHELIER:"Bachelier 正态", BLACK_SMILE:"Black–76 微笑",
    HESTON:"Heston 随机波动率", MERTON:"Merton 跳跃扩散", BATES:"Bates 随机波动与跳跃",
    SCHWARTZ_SMITH:"Schwartz–Smith 双因子", DUPIRE:"Dupire 局部波动率",
    ALL_OPTIONS:"正态 · 全部适用期权", OTC_COLLAR:"正态 · 仅场外领口"};
  const groups = Object.keys(trials).sort((a,b)=>Number(b==="ALL_OPTIONS")-Number(a==="ALL_OPTIONS"));
  const results = Object.values(trials);
  const counts = results.map(t=>t.eligible);
  const errors = Object.values(records).filter(r=>r.selected && Object.keys(r.excluded).some(k=>labels[k])).length;
  const switches = results.filter(t=>t.switched.length).length;
  const skipped = Object.values(records).filter(r => r.status === "VALUATION_SUSPENDED").length;
  const summary = groups.length ? groups.length + " 组换模 · " +
    (switches ? switches + " 组改变程序参照视角的首选" : "三个程序参照视角的首选不变") +
    " · 原可行 " + result.eligible + " 个，换模后 " + Math.min(...counts) + " 至 " + Math.max(...counts) + " 个" :
    "本轮无可对照的期权";
  const affected = results.filter(t=>t.options[option.id].replaced_positions);
  byId("pricing-summary").textContent = "全部候选方案 · " + summary + (skipped ? " · " + skipped + " 档停估" : "") +
    (errors ? " · " + errors + " 档对照不完整" : "");
  byId("pricing-current").textContent = "当前方案 · " + captionOf(option);
  const impact = byId("pricing-impact");
  const values = byId("pricing-values");
  const note = text => element("p", text, "table-note");
  const title = text => element("h3", text);
  const amount = x => format(x, "元", signedMoney);
  const productName = r => r.month.slice(-2) + "月 " + products[r.product] +
    (r.product.endsWith("COLLAR") || r.product === "FUTURE" ? (r.direction > 0 ? " · 防涨" : " · 防跌") : "");
  const readable = id => id.split("+").map(part => {
    const key = part.slice(0,part.lastIndexOf(":"));
    return records[key] ? productName(records[key]) + " " + part.split(":").at(-1) + " 吨" : "不新增套保";
  }).join(" ＋ ");
  const group = (label, ...children) => {
    const details = element("details");
    details.append(element("summary", label), ...children);
    return details;
  };
  impact.replaceChildren(title("换模对预算与排序的影响"));
  const choice = element("select");
  choice.setAttribute("aria-label", "对照组范围");
  for (const key of groups) choice.add(new Option(labels[key] || key, key));
  const firstAffected = groups.find(key=>trials[key].options[option.id].replaced_positions);
  if (firstAffected) choice.value=firstAffected;
  const details = element("div");
  details.setAttribute("aria-live","polite");
  const paint = () => {
    const t = trials[choice.value];
    if (!t) return;
    const after = t.options[option.id], m = option.metrics;
    const change = t.switched.length ? "首选变化 · " + t.switched.map(v => priorities[v] + "改为" + readable(t.perspectives[v])).join("；")
      : "防护、资金与权利金视角的首选均未改变";
    details.replaceChildren(element("p", change + "。共同可行 " + t.common + " 个，防护名次变化 " + t.changed +
      " 个，新增 " + t.added.length + " 个，退出 " + t.removed.length + " 个。", t.status === "REVIEW_REQUIRED" ? "review-warning" : ""),
      note("共同集合排名相关系数 " + format(t.spearman,"",precise) + " · 前 " + t.top_k + " 名重合率 " + frequency(t.top_overlap) +
        " · " + t.replaced.length + " 档报价换模，" + t.unavailable.length + " 档对照不可用。名次变化包含其他方案退出造成的顺位移动。" +
        (isNumber(t.relative_changed) ? "只比较共同集合，" + t.relative_changed + " 个相对名次变化。" : "")),
      table(["当前方案","原仿真",labels[choice.value] || choice.value,"变化"], [
        ["防护名次", after.original_rank, after.rank ?? "未通过预算", "—"],
        ...[["权利金占用",m.net_paid_premium_budget_cny,after.premium],["资金峰值",m.peak_cny,after.peak],
          ["最差经营贡献",m.worst_contribution_cny,after.worst]].map(([k,a,b]) => [k,yuan(a),yuan(b),amount(b-a)]),
      ]), note("本方案替换 " + after.replaced_positions + " 项，持仓理论净值变化 " + amount(after.theory_change) +
        "。仅替换仿真报价，固定敞口、点差和压力情景；展示不会更改原方案或会计指定。"));
    details.append(group("本组替换的合约（" + t.replaced.length + "）",
      ...t.replaced.map(key=>note(productName(records[key])+(focus.has(key)?" · 当前方案":"")))));
    if (t.barrier_check) {
      const a = t.barrier_check;
      details.append(element("p","独立复核 · 两组的障碍腿改用相同观察日的数值积分后，可行方案 " + a.primary_eligible +
        " → " + a.eligible + "，退出 " + a.removed.length + " 个，新增 " + a.added.length + " 个。" +
        (a.switched.length ? "首选有变化。" : "各视角首选不变。") + "预算边界应结合两次结果复核。","notice"));
    } else if (t.barrier_issue) details.append(note(t.barrier_issue));
    if (t.minimax) details.append(note("共同可行方案中最大遗憾最小的方案为 " + readable(t.minimax.id) +
      "，相对两组各自最佳防护结果的最大额外亏损为 " + yuan(t.minimax.max_regret_cny) + "。"));
    const changes = Object.entries(t.eligibility_changes);
    if (changes.length) {
      details.append(group("查看预算资格变化（" + changes.length + "）",
        note("权利金上限 " + yuan(result.rules.premium_budget_cny) + " · 资金上限 " + yuan(result.rules.incremental_liquidity_budget_cny)),
        ...changes.map(([id, pair]) => {
          const a = pair.primary, b = pair.alternative;
          const issues = [...a.issues,...b.issues].map(i => i === "premium_budget_exceeded" ? "权利金" : "资金峰值");
          const near = [a,b].some(x => x.premium_se_bound_cny > 0 &&
            Math.abs(x.net_paid_premium_budget_cny-result.rules.premium_budget_cny) <= 2*x.premium_se_bound_cny);
          return element("p",(b.issues.length ? "退出" : "新增") + " · " + readable(id) + "（" + issues.join("、") +
            "） · 权利金 " + yuan(a.net_paid_premium_budget_cny) + " → " + yuan(b.net_paid_premium_budget_cny) +
            "，峰值 " + yuan(a.peak_cny) + " → " + yuan(b.peak_cny) +
            (near ? "。至少一组距权利金上限不足两倍抽样标准误上界，需复核。" : "") +
            (isNumber(b.integral_premium_cny) ? " 障碍积分复核后权利金 " + yuan(a.integral_premium_cny) +
              " → " + yuan(b.integral_premium_cny) + "，对照方案" + (b.integral_issues.length ? "仍超限。" : "符合限额。") : ""));
        })));
    }
    if (t.changed) details.append(group("查看防护名次变化（" + t.changed + "）",
      table(["方案","原名次","换模后"], Object.entries(t.rank_changes).sort((a,b)=>a[1][0]-b[1][0])
        .map(([id, ranks])=>[readable(id),...ranks]))));
  };
  if (choice.length) {
    const base = option.metrics;
    impact.append(note("固定候选集、敞口、点差与压力情景。只替换该组适用且通过校验的报价，其余沿用主模型。换模档数仅统计候选集用到的报价。"),
      table(["换模范围","档数","可行方案","新增 / 退出","首选","当前方案权利金","资金峰值","防护名次"],[
        ["主模型", "—",result.eligible,"—","基准",yuan(base.net_paid_premium_budget_cny),yuan(base.peak_cny),results[0].options[option.id].original_rank],
        ...groups.map(key=>{
          const t=trials[key], x=t.options[option.id];
          return [labels[key]||key,t.replaced.length,t.eligible,t.added.length+" / "+t.removed.length,
            t.switched.length?"有变化":"不变",yuan(x.premium),yuan(x.peak),x.rank??"超限"];
        })
      ]),title("分组复核"),choice,details);
    choice.onchange = paint;
    paint();
  } else impact.append(note("没有可替换的报价。期货和不新增套保不适用期权模型比较。"));
  const methods = {...models, LOGNORMAL_QUADRATURE:"对数正态积分", NORMAL_QUADRATURE:"正态积分",
    FUTURES_FINITE_DIFFERENCE:"有限差分", FULL_PATH_MONTE_CARLO:"全路径模拟", NORMAL_FULL_PATH_MC:"正态路径模拟",
    NORMAL_DISCRETE_MC:"正态离散观察模拟", NORMAL_AVERAGE_ANALYTIC:"正态均价解析",
    BACHELIER_ANALYTIC:"Bachelier 解析", NORMAL_BINOMIAL_600:"正态二叉树", NORMAL_TRINOMIAL_400:"正态三叉树",
    AMERICAN_FD_320:"美式有限差分", AMERICAN_FD_200_128:"两档粗网格", BLACK76_SMILE:"分执行价隐波",
    LOGNORMAL_MIXTURE:"对数正态混合", FOURIER_420:"傅里叶积分",FOURIER_260:"粗网格积分",
    FIXING_MC_CV:"观察日路径模拟", INDEPENDENT_MC_CV:"独立路径模拟"};
  riskOverview(result,option,focus,affected,labels,methods,productName);
  const paramNames = {diffusion:"扩散波动率",low_vol:"低波动率",high_vol:"高波动率",low_weight:"低波动权重",
    v0:"初始方差",theta:"长期方差",rho:"价格与方差冲击相关系数",vol_of_vol:"方差扩散系数",reversion:"方差回归速度",
    intensity:"年跳跃强度",jump_mean:"对数跳幅均值",jump_sd:"对数跳幅标准差",short_vol:"短期波动率",
    long_vol:"长期波动率",correlation:"因子相关系数",decay:"短期回归速度",delivery_years:"至合约月首日年数"};
  const inspect = element("select");
  inspect.id = "pricing-inspect";
  inspect.setAttribute("aria-label","查看合约定价");
  const quotes = Object.keys(records).sort((a,b)=>Number(focus.has(b))-Number(focus.has(a)) ||
    (records[b].dispersion?.spread||0)*(focus.get(b)||1)-(records[a].dispersion?.spread||0)*(focus.get(a)||1));
  for (const id of quotes) {
    const r=records[id], qty=focus.get(id);
    inspect.add(new Option((qty?"当前 · ":"")+productName(r)+(qty?" · "+qty+" 吨":"")+
      (r.dispersion?" · "+Object.keys(r.models).length+" 种估值":""),id));
  }
  const panel = element("div");
  panel.setAttribute("aria-live","polite");
  const metric = (label,value,hint)=>{
    const box=element("div");
    box.append(element("span",label),element("strong",value),element("span",hint));
    return box;
  };
  const renderQuote = () => {
    const r=records[inspect.value], qty=focus.get(inspect.value), f=r.inputs, stats=r.dispersion;
    panel.replaceChildren();
    if (!r.models.LOGNORMAL_FUTURES) {
      panel.append(note((r.product==="FUTURE"?"期货线性核算 · ":"停估 · ")+r.reason));
      return;
    }
    const rows=Object.entries(r.models).sort((a,b)=>a[1].net-b[1].net);
    const base=r.models[r.selected];
    const name=key=>key===r.selected?adoptedName(r,methods):labels[key]||key;
    if (stats) {
      const grid=element("div",undefined,"price-range");
      grid.append(metric("最低净价",perTonne(stats.min),name(rows[0][0])),
        metric("最高净价",perTonne(stats.max),name(rows.at(-1)[0])),
        metric("每吨极差",perTonne(stats.spread),stats.relative===null?"跨零或近零，省略比例":"占中位数 "+frequency(stats.relative)),
        qty?metric("持仓价差",yuan(stats.spread*qty),qty+" 吨 · 单档影响"):
            metric("跨模型标准差",perTonne(stats.std),rows.length+" 种估值"));
      panel.append(grid);
    }
    panel.append(table(["模型 · 元/吨","理论净价","与采用价之差","含点差权利金","抽样标准误","估值算法"],
      rows.map(([key,m])=>[(key===r.selected?"采用 · ":"")+name(key),format(m.net),
        key===r.selected?"—":format(m.net-base.net,"",signedMoney),format(m.premium),
        m.standard_error?format(m.standard_error):"—",methods[m.legs[0].method]||m.legs[0].method]),
      {className:"price-models"}));
    panel.querySelectorAll("tbody tr").forEach((tr,i)=>tr.classList.toggle("price-base",rows[i][0]===r.selected));
    if (stats) panel.append(note("模型净价标准差 "+perTonne(stats.std)+"。极差按最高与最低理论净价计算，未含点差。各合约的极值可能来自不同模型，组合影响见下方重算。"+
      (r.month && r.terms.observation_dates?"抽样标准误只反映模拟噪声，不含模型偏差或时间离散误差。":"")));
    if (r.within_sampling_noise) panel.append(element("p","极差未超过两倍抽样标准误合计，当前精度下难以区分模型差异和抽样波动。","review-warning"));
    if (stats && rows.some(([,m])=>m.legs.some(x=>x.difference>=stats.spread && !x.standard_error && stats.spread>0)))
      panel.append(element("p","至少一条腿的数值复核差达到本档极差，细小价差需进一步加密网格复核。","review-warning"));
    const legs = rows.flatMap(([key,m])=>m.legs.map(x=>[
      name(key)+" · "+(x.sign>0?"买":"卖")+names[x.right],yuan(x.strike),yuan(x.price),
      methods[x.reference_method]||x.reference_method,yuan(x.reference),yuan(x.difference),yuan(x.tolerance),
      x.paths || x.reference_paths ? yuan(x.standard_error)+" / "+yuan(x.reference_standard_error) : "—"]));
    const extras = [note(r.reason + "。期价 " + perTonne(f.forward) + "，隐波 " + frequency(f.volatility) +
      "，贴现率 " + frequency(f.annual_rate) + "，单腿半点差 " + perTonne(r.half_spread) + "。"),
      table(["合约腿（元/吨）","行权价","单腿价格","复核方法","复核价","绝对差","容差","抽样标准误 · 主 / 复核"],legs)];
    if (r.calibration) extras.push(note("平值锚点 " + perTonne(r.calibration.atm_price) + " · 正态波动率 " +
      format(r.calibration.normal_volatility,"元/吨/√年") + "。"));
    if (r.terms.observation_dates) extras.push(note("观察日 "+r.terms.observation_dates.join("、")+
      (r.terms.barrier_type?" · "+(r.direction>0?"向上":"向下")+"触及即敲入 "+perTonne(r.terms.barrier_cny_per_tonne):" · 算术均价")));
    for (const [k,m] of rows) if (m.parameters) {
      const parameters=Object.entries(m.parameters).map(([key,v])=>(paramNames[key]||key)+" "+format(v,"",precise));
      for (const leg of m.legs) if (leg.strike_iv) parameters.push((leg.sign>0?"买腿":"卖腿")+"隐波 "+frequency(leg.strike_iv));
      extras.push(note(name(k)+" · "+parameters.join("，")));
    }
    if (r.barrier_check) extras.push(note("按离散观察日独立积分 · 对数正态 " + perTonne(r.barrier_check.LOGNORMAL_FUTURES.price) +
      "，正态 " + perTonne(r.barrier_check.BACHELIER.price) + "。"));
    const c = r.parameter_changes;
    if (c) extras.push(table(["参数扰动 · 主估值变化","下调","上调"],[
      ["隐波 ±1 个百分点",perTonne(c.volatility_down),perTonne(c.volatility_up)],
      ["贴现率 ±10 个基点",perTonne(c.annual_rate_down),perTonne(c.annual_rate_up)]]));
    for (const [k,v] of Object.entries(r.excluded)) panel.append(element("p",name(k)+" 未运行或复核失败 · "+v,"review-warning"));
    panel.append(group("逐腿复核与仿真参数",...extras));
    const excluded=Object.entries(r.out_of_scope||{});
    if (excluded.length) panel.append(group("其余模型为何跳过",...excluded.map(([k,v])=>note(name(k)+" · "+v))));
  };
  values.replaceChildren(title("逐档比较定价"),note("各合约的主方法标为“采用”，期权主估值使用对数正态期货价格假设。对照模型匹配同期限的仿真平值价格，曲面形状和动态参数为研究假设。缺少同期独立报价，市场 RMSE、MAE 和偏差暂不可评估。"),
    inspect,panel,group("全部报价与估值区间（" + quotes.length + "）",
      table(["产品","估值数","采用价 / 吨","最低 / 吨","最高 / 吨","极差 / 吨","状态"],quotes.map(id=>{
        const r=records[id], s=r.dispersion;
        return [productName(r),Object.keys(r.models).length||"—",yuan(r.models[r.selected]?.net),yuan(s?.min),yuan(s?.max),
          yuan(s?.spread),({COMPARED:"已对照",NOT_APPLICABLE:"线性",SINGLE_MODEL_ONLY:"单模型"})[r.status]||r.reason];
      }))));
  inspect.onchange=renderQuote;
  if (inspect.length) renderQuote();
}

function contractTable(contract) {
  const legs = contract.legs;
  const container = byId("contract-content");
  if (!legs.length) {
    container.replaceChildren(element("p", "基准保留已有保护，无新增合约。", "notice"));
    return;
  }

  const fields = [
    ["挂钩标的", (leg) => `碳酸锂期货 · ${leg.contract_month}`],
    ["交易场所", (leg) => ({ EXCHANGE: "场内", OTC: "场外" })[leg.venue] || leg.venue],
    ["覆盖数量", (leg) => format(leg.quantity_tonnes, "吨")],
    ["到期日", (leg) => leg.expiry],
    ["执行价 / 建仓价", (leg) => perTonne(leg.strike_cny_per_tonne ?? leg.entry_cny_per_tonne)],
    ["权利金", (leg) => perTonne(leg.premium_per_tonne)],
    ["理论估值", (leg) => perTonne(leg.model_value_per_tonne)],
    ["行权方式", (leg) => ({ AMERICAN: "美式", EUROPEAN: "欧式" })[leg.exercise_style] || leg.exercise_style],
    ["观察安排", (leg) => {
      const dates = leg.observation_dates ?? [];
      if (dates.length === 1) return dates[0];
      return dates.length ? `${dates[0]} 至 ${dates.at(-1)}（${dates.length} 日）` : null;
    }],
    ["障碍价", (leg) => leg.barrier_cny_per_tonne == null ? null : perTonne(leg.barrier_cny_per_tonne)],
    ["障碍类型", (leg) => ({ UP_IN: "向上敲入", UP_OUT: "向上敲出", DOWN_IN: "向下敲入", DOWN_OUT: "向下敲出" })[leg.barrier_type]],
    ["触碰规则", (leg) => ({ AT_OR_BEYOND: "到达或越过障碍价", STRICT_BEYOND: "严格越过障碍价" })[leg.touch_rule]],
    ["结算方式", (leg) => leg.settlement],
    ["定价方法", (leg) => models[leg.model] || leg.model],
  ];
  const rows = fields.map(([label, read]) => [label, ...legs.map(read)])
    .filter(([, ...values]) => values.some((value) => value != null))
    .map(([label, ...values]) => [label, ...values.map((value) => value ?? "—")]);
  const headers = ["合约条款", ...legs.map((leg, index) => `第 ${index + 1} 腿 · ${namedLeg(leg)}`)];
  container.replaceChildren(table(headers, rows, {
    caption: `${planName(legs)} · 仿真合约`,
    footer: `净权利金 ${yuan(contract.net_premium_cny)}　｜　合计理论估值 ${yuan(contract.model_value_cny)}　｜　手续费 ${yuan(contract.fees_cny)}`,
    className: "contract-table",
  }), element("p", "权利金正值为支付、负值为收取。交易费用按本轮仿真规则计算。", "table-note"));
}

function greekCards(contract) {
  const container = byId("greeks-content");
  const detail = byId("greeks-detail");
  const applicable = contract.greeks.status !== "NOT_APPLICABLE";
  root.querySelector('[data-detail="greeks-dialog"]').hidden = !applicable;
  if (!applicable) {
    container.replaceChildren(element("p", "本轮无新增衍生品头寸，敏感度不适用。", "notice"));
    detail.replaceChildren();
    return;
  }
  const grid = element("dl", undefined, "greek-grid");
  for (const [key, label, title] of greekNames) {
    const metric = contract.greeks.position[key] ?? {};
    const term = element("dt", label);
    term.append(element("span", title));
    const value = element("dd");
    value.append(element("strong", format(metric.value, "", precise), "value"),
      element("span", isNumber(metric.value) ? metric.unit : "本轮未取得", "unit"));
    const card = element("div");
    card.append(term, value);
    grid.append(card);
  }
  const rows = greekNames.map(([key, label, , meaning]) => [label, ...contract.legs.map((leg) => {
    const metric = leg.greeks[key] ?? {};
    const value = format(metric.position, contract.greeks.position[key]?.unit, precise);
    return `${value} · ${metricStatuses[metric.status] || "状态未知"}`;
  }), meaning]);
  const headers = ["指标", ...contract.legs.map((leg, index) => `第 ${index + 1} 腿 · ${namedLeg(leg)}`), "含义"];
  const status = element("p", totalGreeksStatus[contract.greeks.status], "table-note");
  detail.replaceChildren(table(headers, rows), status);
  container.replaceChildren(grid);
  if (contract.greeks.status !== "COMPLETE") container.append(status.cloneNode(true));
}

let points = [];
let chartSeries = [];
let selectedPoint = null;
let plot = null;
let expiryNote = "";

function replayPanel(excerpt, stats) {
  const available = excerpt !== null;
  byId("replay-unavailable").hidden = available;
  byId("replay-content").hidden = !available;
  root.querySelector('[data-detail="replay-dialog"]').hidden = !available;
  plot = null;
  selectedPoint = null;
  if (!available) {
    points = [];
    byId("replay-period").textContent = "";
    byId("replay-unavailable").textContent = "本轮暂无可展示的挂钩期货历史行情片段。";
    return;
  }
  const { start, end, peak, retreat } = stats;
  byId("replay-period").textContent = `${start.date} 至 ${end.date} · ${excerpt.points.length} 个观测日`;
  const product = excerpt.product === "OTC_COLLAR" ? "场外领口期权" : products[excerpt.product] || excerpt.product;
  byId("chart-measure").textContent = `${product} · 挂钩期货代理价`;
  const plottedCall = isNumber(excerpt.call_strike);
  const plottedPut = isNumber(excerpt.put_strike);
  byId("call-line").hidden = !plottedCall;
  byId("put-line").hidden = !plottedPut;
  chartSeries = [["price", "#08786d", []]];
  if (plottedCall) chartSeries.push(["call", "#914522", [6, 4]]);
  if (plottedPut) chartSeries.push(["put", "#426fbe", [2, 4]]);
  points = excerpt.points.map((point) => ({ ...point, call: excerpt.call_strike, put: excerpt.put_strike }));
  expiryNote = excerpt.exercise_style === "EUROPEAN" ? `欧式期权于 ${excerpt.expiry} 到期结算` : `合约到期日 ${excerpt.expiry}`;
  const metrics = [
    ["片段起点", price(start.price)], ["区间高点", price(peak.price)],
    ["片段末日", price(end.price)], ["较高点回撤", percent(retreat)],
  ];
  byId("replay-metrics").replaceChildren(...metrics.map(([label, value]) => {
    const item = element("div");
    item.append(element("dt", label), element("dd", value, "value"));
    return item;
  }));
  const headers = ["观测日", "挂钩期货代理价"];
  if (plottedCall) headers.push("买入看涨执行价");
  if (plottedPut) headers.push("卖出看跌执行价");
  const rows = points.map((day) => [day.date, perTonne(day.price),
    ...(plottedCall ? [perTonne(day.call)] : []), ...(plottedPut ? [perTonne(day.put)] : [])]);
  byId("replay-daily").replaceChildren(table(
    headers, rows, { className: "daily-table" },
  ));
  showPoint(null);
}

function axisStep(span) {
  const size = span / 4;
  const power = 10 ** Math.floor(Math.log10(size));
  return ([1, 2, 5, 10].find((tick) => tick * power >= size) ?? 10) * power;
}

function drawChart() {
  const { width, height } = chart.getBoundingClientRect();
  if (!points.length || !width || !height) return;
  const density = window.devicePixelRatio || 1;
  const pixelWidth = Math.round(width * density);
  const pixelHeight = Math.round(height * density);
  if (chart.width !== pixelWidth || chart.height !== pixelHeight) {
    chart.width = pixelWidth;
    chart.height = pixelHeight;
  }
  const ctx = chart.getContext("2d");
  ctx.setTransform(density, 0, 0, density, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.font = '13px "Microsoft YaHei", sans-serif';

  const values = points.flatMap((point) => chartSeries.map(([key]) => point[key] / 10000));
  const low = Math.min(...values);
  const high = Math.max(...values);
  const step = axisStep(high - low || Math.max(1, Math.abs(high) / 10));
  const min = Math.floor(low / step) * step;
  const divisions = Math.max(1, Math.ceil((high - min) / step));
  const ticks = Array.from({ length: divisions + 1 }, (_, index) => min + index * step);
  const left = 10 + Math.max(...ticks.map((tick) => ctx.measureText(decimals.format(tick)).width));
  const right = width - 18;
  const top = 10;
  const bottom = height - 24;
  const x = (index) => points.length === 1 ? (left + right) / 2 : left + (right - left) * index / (points.length - 1);
  const y = (amount) => bottom - (amount - min) * (bottom - top) / (divisions * step);
  plot = { left, right };

  ctx.strokeStyle = "#dce6f0";
  ctx.fillStyle = "#4b6078";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const tick of ticks) {
    ctx.beginPath();
    ctx.moveTo(left, y(tick));
    ctx.lineTo(right, y(tick));
    ctx.stroke();
    ctx.fillText(decimals.format(tick), left - 7, y(tick));
  }
  const labels = Math.min(points.length, width < 420 ? 3 : 5);
  for (let label = 0; label < labels; label += 1) {
    const index = Math.round(label * (points.length - 1) / Math.max(1, labels - 1));
    ctx.textAlign = index === 0 ? "left" : index === points.length - 1 ? "right" : "center";
    ctx.fillText(points[index].date.slice(5), x(index), bottom + 14);
  }

  if (selectedPoint !== null) {
    ctx.strokeStyle = "#a0b6cf";
    ctx.beginPath();
    ctx.moveTo(x(selectedPoint), top);
    ctx.lineTo(x(selectedPoint), bottom);
    ctx.stroke();
  }
  for (const [key, color, dash] of chartSeries) {
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = key === "price" ? 2.5 : 1.4;
    ctx.setLineDash(dash);
    ctx.beginPath();
    points.forEach((point, index) => {
      if (index === 0) ctx.moveTo(x(index), y(point[key] / 10000));
      else ctx.lineTo(x(index), y(point[key] / 10000));
    });
    ctx.stroke();
    ctx.setLineDash([]);
    const marker = selectedPoint ?? (points.length === 1 ? 0 : null);
    if (key === "price" && marker !== null) {
      ctx.beginPath();
      ctx.arc(x(marker), y(points[marker][key] / 10000), 4, 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

function showPoint(index) {
  selectedPoint = index;
  byId("chart-readout").textContent = index === null ? expiryNote : `${points[index].date} · 代理价 ${perTonne(points[index].price)} · ${expiryNote}`;
  drawChart();
}

chart.addEventListener("pointermove", (event) => {
  if (!plot) return;
  const position = event.clientX - chart.getBoundingClientRect().left;
  const ratio = Math.min(1, Math.max(0, (position - plot.left) / (plot.right - plot.left)));
  const index = Math.round(ratio * (points.length - 1));
  if (selectedPoint !== index) showPoint(index);
});
chart.addEventListener("pointerleave", () => { if (points.length) showPoint(null); });
chart.addEventListener("keydown", (event) => {
  if (!points.length || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const current = selectedPoint ?? points.length - 1;
  const index = {
    ArrowLeft: Math.max(0, current - 1), ArrowRight: Math.min(points.length - 1, current + 1),
    Home: 0, End: points.length - 1,
  }[event.key];
  showPoint(index);
});
const observer = new ResizeObserver(drawChart);
observer.observe(chart);

let timer;
let runId;

function selectView(view) {
  const overviewVisible = view === "overview";
  if (!overviewVisible) decisions.reset();
  (root.body || root.host).dataset.view = view;
  for (const button of viewButtons) {
    if (button.dataset.view === view) {
      button.setAttribute("aria-current", "page");
      if (byId("view-label")) byId("view-label").textContent = button.dataset.title;
    } else {
      button.removeAttribute("aria-current");
    }
  }
  byId("overview-panel").hidden = !overviewVisible;
  byId("decision-context").hidden = !overviewVisible || !activeResult?.decision;
  byId("decision-outcome").hidden = byId("decision-preview").hidden = !overviewVisible || !activeResult?.decision;
  byId("contract").hidden = !overviewVisible && view !== "contract";
  byId("result-side").hidden = view === "contract";
  byId("greeks").hidden = !overviewVisible && view !== "greeks";
  byId("replay").hidden = !overviewVisible && view !== "replay";
  if (active()) window.scrollTo({ top: 0 });
}

function updateFlow(state) {
  const done = state.status === "complete" ? 9 : state.progress?.done ?? 0;
  stageMarkers.forEach((marker, index) => {
    const active = state.status === "running" && done >= index * 3 && done < (index + 1) * 3;
    marker.dataset.step = done >= (index + 1) * 3 ? "done" : "pending";
    if (active) marker.setAttribute("aria-current", "step");
    else marker.removeAttribute("aria-current");
  });
}

function duration(milliseconds) {
  if (!isNumber(milliseconds)) return "—";
  if (milliseconds < 1) return "少于 1 毫秒";
  return milliseconds < 1000 ? format(Math.round(milliseconds), "毫秒") : format(milliseconds / 1000, "秒");
}

function showRunRecord(id, record) {
  const statuses = { DONE: "完成", SKIP: "已跳过", FAILED: "失败" };
  const rows = record.stages.map((stage) => [stage.label, statuses[stage.status] || stage.status, duration(stage.elapsed_ms)]);
  byId("record-summary").textContent = `运行编号 ${id} · 总耗时 ${duration(record.elapsed_ms)}`;
  byId("record-stages").replaceChildren(table(["处理阶段", "状态", "耗时"], rows));
}

function renderState(state) {
  clearTimeout(timer);
  const working = state.status === "running";
  const complete = state.status === "complete";
  runButton.disabled = working;
  byId('inputs').disabled = working;
  runButton.textContent = working ? "分析运行中" : state.status === "idle" ? "运行分析" : "重新运行分析";
  byId("run-panel").dataset.state = state.status;
  progress.hidden = !working;
  results.hidden = !complete;
  if (!complete) byId("decision-context").hidden = true;
  byId("start-panel").hidden = complete;
  byId("run-id").hidden = !complete;
  byId("valuation").hidden = !complete;
  recordButton.disabled = !complete || !state.result.run_record;
  for (const button of viewButtons) button.disabled = !complete && button.dataset.view !== "overview";
  updateFlow(state);
  let message;
  switch (state.status) {
    case "running":
      if (state.progress) {
        progress.max = state.progress.total;
        progress.value = state.progress.done;
        message = `${state.progress.label} · ${state.progress.done} / ${state.progress.total} 阶段`;
      } else {
        progress.removeAttribute("value");
        message = "正在启动本轮分析…";
      }
      byId("start-note").textContent = "正在处理本轮仿真，结果完成后会自动显示。";
      if (state.usage) message = usageText(state.usage);
      timer = setTimeout(refresh, 700);
      break;
    case "complete": {
      const record = state.result.run_record;
      message = record ? `已完成 · ${duration(record.elapsed_ms)}` : "已完成";
      showSettings(state.result);
      designatedId = workflow?.selected;
      activeResult = state.result;
      comparison(state.result);
      showAdvice(state.result);
      byId("run-id").textContent = `运行编号 ${state.id}`;
      if (record) showRunRecord(state.id, record);
      if (active()) window.scrollTo({ top: 0 });
      break;
    }
    case "failed":
      message = state.error + (state.usage ? " · "+usageText(state.usage) : "");
      byId("start-note").textContent = "本轮分析失败，可从顶部重新运行。";
      break;
    default:
      message = "等待运行";
      byId("start-note").textContent = "选择仿真条件并运行分析，比较经营贡献、保护成本和资金压力。";
  }
  const liveStatus = byId("run-status");
  if (liveStatus.textContent !== message) liveStatus.textContent = message;
}

async function update(method, followingRun = false) {
  try {
    const options = method === "POST" ? { method, body: JSON.stringify(settings()), headers: { "Content-Type": "application/json" } } : {};
    const endpoint = method === "GET" && runId ? `/api/run?id=${encodeURIComponent(runId)}` : "/api/run";
    const response = await fetch(service + endpoint, options);
    const state = await response.json();
    if (disposed) return;
    if (service && response.status === 409) {
      renderState({ status: "failed", error: "另一轮测算或报告正在处理，请稍后重新运行本轮分析。" });
      return;
    }
    if (!response.ok && response.status !== 409) {
      renderState({ status: "failed", error: state.error });
      return;
    }
    if (state.id) runId = state.id;
    renderState(state);
  } catch (error) {
    console.error(error);
    if (disposed) return;
    if (service && !runId) {
      renderState({ status: "failed", error: "未取得本轮编号，请确认仿真服务可用后重新运行。" });
      return;
    }
    if (followingRun || method === "POST") {
      byId("run-status").textContent = "暂时无法读取运行状态，正在重新连接…";
      timer = setTimeout(refresh, 1800);
      return;
    }
    renderState({ status: "failed", error: "网页入口暂时无法读取分析状态。请确认本地入口正在运行，然后重试。" });
  }
}

function refresh() { return update("GET", true); }

for (const button of viewButtons) {
  button.addEventListener("click", () => selectView(button.dataset.view));
}

for (const button of root.querySelectorAll("[data-detail]")) {
  button.addEventListener("click", () => byId(button.dataset.detail).showModal());
}

byId("policy").addEventListener("input", () => {
  if (!results.hidden) {
    decisions.reset();
    byId("dirty").textContent = "条件已变更，重新运行后更新结果";
    byId("receipt").replaceChildren();
    toggleExport(false);
  }
});
byId("policy").addEventListener("submit", (event) => { event.preventDefault(); runButton.click(); });
runButton.addEventListener("click", () => {
  if (!byId("policy").reportValidity()) return;
  if (online() && !configured) { void connectionInfo(); return; }
  if (workflow) {
    if (online() && !usingTest && !window.confirm("将向 DeepSeek 发送仿真业务、预算和案例指标，风险识别预计 2 次请求，可能计费。完成后等待人工确认。继续吗？")) return;
    runButton.disabled = true;
    workflow.start(settings()).catch(error => {
      byId("run-status").textContent = error.message;
    }).finally(()=>{runButton.disabled = false;});
    return;
  }
  if (online() && !usingTest && !window.confirm("将向 DeepSeek 发送仿真业务、预算、冻结案例分类与指标、候选条款和测算结果。RiskCase 研判、Derivative 设计推荐和逐方案复核预计共 6 次请求，结构重拟和校验重试另计。继续吗？")) return;
  showAdvice(null);
  runId = null;
  selectView("overview");
  renderState({ status: "running" });
  clearTimeout(timer);
  void update("POST");
});

if (service) {
  // Never load another task's most recent run into a fresh calculation.
  renderState({ status: "idle" });
  if (initial) showSettings(initial);
  if (workflow) {
    runButton.textContent = "开始风险识别";
    byId("start-note").textContent = "先确认分期风险，再启动方案测算。每个阶段都会保存，离开后可从任务档案继续。";
    byId("run-status").textContent = "第 1 步 · 提交风险识别";
    if (workflow.result) {
      renderState({status:"complete", result:workflow.result, id:workflow.run});
      runButton.hidden = true;
      byId("inputs").disabled = true;
    }
  }
} else {
  runButton.disabled = true;
  void update("GET");
}
return () => {
  disposed = true;
  clearTimeout(timer);
  observer.disconnect();
};
}

if (document.body?.dataset.standalone === "derivative") mountAnalysis(document);
