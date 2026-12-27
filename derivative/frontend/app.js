"use strict";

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
  LINEAR_FUTURE: "期货线性估值", BLACK76: "Black–76", AMERICAN_FUTURES_TREE_300_STEPS: "美式期权树模型",
  CONDITIONAL_PATH_MONTE_CARLO: "条件路径蒙特卡洛",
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
const labelOf = (option) => [
  ...option.views.map((name) => priorities[name]), ...(option.id === "BASELINE" ? ["比较基准"] : []),
].join(" / ") || "敏感性对照";
const captionOf = (option) => option.positions.map((p) =>
  p.contract_month.slice(5) + "月" + (p.direction > 0 ? "防涨" : "防跌") + products[p.product] + " " +
  p.quantity_tonnes + " 吨").join(" ＋ ") || "不新增套保";
const frequency = (value) => isNumber(value) ? format(value * 100) + "%" : "—";
const inWan = (value) => isNumber(value) ? format(value / 10000) : "—";

function inspect(result, option) {
  const base = result.options.find((item) => item.id === "BASELINE").metrics;
  const m = option.metrics;
  const rules = result.rules;
  const excerpt = option.historical_excerpt;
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
    stat("当前查看 · " + labelOf(option), captionOf(option), "平价情景成本 " + tenThousands(m.flat_cost_cny), true),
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
      "移出「" + scenarioNames[s] + "」后，本轮默认展示变为" + captionOf(result.options.find((o) => o.id === k))).join("。") + "。" :
    "固定资格集合，逐条移出评分情景后，默认展示方案保持一致。";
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
  greekCards(option.contract);
  replayPanel(excerpt, summarizeExcerpt(excerpt));
}

function comparison(result) {
  const rules = result.rules;
  byId("valuation").textContent = "碳酸锂 · 估值日 " + result.valuation_date;
  byId("scope").textContent = rules.objective_label + " · " + result.eligible + " / " + result.count +
    " 个方案通过约束 · 金额单位为万元 · 点击方案查看详情";
  const ready = result.model.status === "READY";
  const headers = ["比较视角", "产品与数量", "最差贡献", "权利金占用", "资金峰值"];
  if (ready) headers.push("模拟资金 P95", "超限频率", "资金提示");
  const rows = result.options.map((o) => {
    const m = o.metrics;
    const cells = [(result.advice?.candidate===o.id ? "模型候选 · " : "")+labelOf(o), captionOf(o), inWan(m.worst_contribution_cny), inWan(m.net_paid_premium_budget_cny), inWan(m.peak_cny)];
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
  picker.replaceChildren(...result.options.map((o) => new Option((result.advice?.candidate===o.id ? "模型候选 · " : "")+labelOf(o) + " · " + captionOf(o), o.id)));
  picker.onchange = () => inspect(result, result.options.find((o) => o.id === picker.value));
  byId("method").textContent = "防护视角先比较最大亏损及极端情景平均亏损。低资金和低权利金视角要求改善基准最差贡献。未找到改善方案时保留基准。" +
    "GARCH 与期后回放不参与排序。切换仅用于查看，未采纳或记账。";
  const current = result.options.find(o => o.id === workflow?.viewed);
  inspect(result, current || result.options.find((o) => o.id === result.reference));
}

function toggleExport(busy) {
  const dirty = !!byId("dirty").textContent;
  byId("designate").disabled = byId("report-only").disabled = busy || dirty;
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
    premium: Math.round(byId("premium").valueAsNumber * 10000),
    liquidity: Math.round(byId("liquidity").valueAsNumber * 10000),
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
  byId("coverage").value = Math.round(r.max_coverage * 100);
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
    (switches ? switches + " 组改变首选" : "三个视角首选不变") +
    " · 原可行 " + result.eligible + " 个，换模后 " + Math.min(...counts) + " 至 " + Math.max(...counts) + " 个" +
    (results.some(t=>t.options[option.id].issues.length) ? " · 当前方案有超限风险" : "") : "本轮无可对照的期权";
  strip.classList.toggle("flagged", !!(skipped || errors || results.some(t=>t.status==="REVIEW_REQUIRED")));
  const affected = results.filter(t=>t.options[option.id].replaced_positions);
  const costs = [option.metrics.net_paid_premium_budget_cny,...affected.map(t=>t.options[option.id].premium)];
  const range = affected.length ? " · 本方案含原估值的权利金占用 " + yuan(Math.min(...costs)) + " 至 " + yuan(Math.max(...costs)) :
    " · 本方案无可替换期权";
  byId("pricing-summary").textContent = summary + range + (skipped ? " · " + skipped + " 档停估" : "") +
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
    const name=key=>labels[key]||key;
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
  values.replaceChildren(title("逐档比较定价"),note("仿真采用对数正态期货模型。对照模型匹配同期限的仿真平值价格，曲面形状和动态参数为研究假设。缺少同期独立报价，市场 RMSE、MAE 和偏差暂不可评估。"),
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
    ["估值模型", (leg) => models[leg.model] || leg.model],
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
  if (online() && !usingTest && !window.confirm("将向 DeepSeek 发送仿真业务、预算、冻结案例分类与指标、候选条款和测算结果。RiskCase 研判和 Derivative 方案设计预计共 5 次请求，校验重试另计。继续吗？")) return;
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
