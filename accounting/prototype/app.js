(function () {
  "use strict";

  const clone = (x) => JSON.parse(JSON.stringify(x));
  let BASE_EXPOSURES = [];

  const state = {
    view: "dashboard",
    relId: null,
    tab: "archive",
    filter: "all",
    entityFilter: "",
    search: "",
    draft: { step: 1, hedgeType: "cash_flow", exposureId: null, type: "远期", notional: "", rate: "", amortRate: "", amortMonths: "", counterparty: "中国银行宁波分行" },
    relations: clone(DB.relations),
    logs: clone(DB.logs),
    chat: [],
    chatOpen: false,
    thinking: false,
    online: false,
    user: null,
    allowOffline: false,
    lineage: null,
    lineageFor: null,
    lineageLoading: false,
    lineageError: null,
    scenario: null,
    scenarioLoading: false,
    scenarioError: null,
    auditVerify: null,
    auditArchiveResult: null,
    groupScenario: null,
    groupScenarioLoading: false,
    groupScenarioError: null,
  };

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const esc = (s) =>
    String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const fmt = (n) => Number(n).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmt0 = (n) => Number(n).toLocaleString("zh-CN", { maximumFractionDigits: 0 });
  const signed = (n) => { const v = Number(n) || 0; return (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v)); };
  const pct = (n) => (Number(n) * 100).toFixed(1) + "%";
  const INEFFECTIVE_CAUSES = [
    ["basis", "基差变化"], ["term", "期限不匹配"], ["quantity", "数量不匹配"],
    ["spec", "商品规格差异"], ["timing", "定价时间差"], ["credit", "信用风险"],
    ["valuation", "估值假设变化"], ["design", "套期设计问题"], ["other", "其他"],
  ];
  const INEFFECTIVE_DECISIONS = [
    ["", "待定"], ["continue", "继续观察"], ["rebalance", "评估再平衡"], ["terminate", "评估终止"],
  ];
  const INEFFECTIVE_LABELS = Object.fromEntries(INEFFECTIVE_CAUSES);
  const offsetText = (r) => (r.status === "terminated" || (r.valuation.instrumentFV === 0 && r.valuation.hedgedPV === 0) ? "—" : pct(r.valuation.offset));

  const byId = (id) => state.relations.find((r) => r.id === id);
  const activeRelations = () => state.relations.filter((r) => r.status === "active" || r.status === "warning");
  const ROLE_LABEL = { accountant: "套期会计专员", reviewer: "复核人", auditor: "只读审计", admin: "管理员" };
  const canWrite = () => !state.online || !state.user || state.user.role === "accountant" || state.user.role === "admin";
  const canApprove = () => state.online && !!state.user && (state.user.role === "reviewer" || state.user.role === "admin");
  const reserveTotal = () => activeRelations().reduce((s, r) => s + r.valuation.reserve, 0);
  const ineffectiveTotal = () => activeRelations().reduce((s, r) => s + r.valuation.ineffective, 0);

  const hasGroupConsolidationContext = () => {
    if (!window.DB) return false;
    const c = DB.consolidation || {};
    const operatingEntities = (c.entities || []).filter((e) => Number(e.relations || 0) > 0).length;
    return operatingEntities > 1
      || (c.suggestions || []).length > 0
      || (c.eliminations || []).length > 0
      || ((DB.translationDifferences || {}).rows || []).length > 0
      || (DB.exposures || []).some((e) => e.counterpartyEntityId);
  };

  function syncGroupConsolidationNav() {
    const nav = document.getElementById("nav");
    if (!nav) return;
    const existing = nav.querySelector('[data-group-consolidation]');
    if (!hasGroupConsolidationContext()) {
      if (existing) existing.remove();
      return;
    }
    if (existing) return;
    const group = document.createElement("div");
    group.className = "nav-group";
    group.setAttribute("data-group-consolidation", "1");
    group.innerHTML = `<div class="nav-group-label">高级功能 · 集团合并</div>
      <a class="nav-item" href="#/consolidation" data-view="consolidation"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 4h5v5H4zM11 4h5v5h-5zM4 11h5v5H4zM11 11h5v5h-5z"/></svg><span>主体汇总</span></a>`;
    nav.appendChild(group);
  }

  const ICON = {
    check: '<svg viewBox="0 0 20 20"><path d="m4 10.5 3.5 3.5L16 5.5"/></svg>',
    alert: '<svg viewBox="0 0 20 20"><path d="M10 3 18 17H2L10 3Z"/><path d="M10 8v4M10 14.5v.5"/></svg>',
    x: '<svg viewBox="0 0 20 20"><path d="m5 5 10 10M15 5 5 15"/></svg>',
    down: '<svg viewBox="0 0 20 20"><path d="M10 3v11M5.5 9.5 10 14l4.5-4.5"/><path d="M4 17h12"/></svg>',
    plus: '<svg viewBox="0 0 20 20"><path d="M10 4v12M4 10h12"/></svg>',
    arrow: '<svg viewBox="0 0 20 20"><path d="M4 10h12M11 5l5 5-5 5"/></svg>',
    refresh: '<svg viewBox="0 0 20 20"><path d="M16 10a6 6 0 1 1-1.8-4.3"/><path d="M16 3.5V7h-3.5"/></svg>',
  };

  const STATUS = {
    active: ["green", "生效"],
    warning: ["amber", "预警"],
    pending: ["amber", "待复核"],
    rebalancing: ["blue", "再平衡中"],
    terminated: ["gray", "已终止"],
    draft: ["gray", "草稿"],
  };

  const statusPill = (s) => {
    const [cls, label] = STATUS[s] || STATUS.draft;
    return `<span class="pill ${cls}">${label}</span>`;
  };

  const typePill = (t) => {
    const map = {
      cash_flow: ["teal", "现金流量套期"],
      fair_value: ["blue", "公允价值套期"],
      net_investment: ["gray", "境外净投资套期"],
    };
    const [cls, label] = map[t] || map.cash_flow;
    return `<span class="pill ${cls} plain">${label}</span>`;
  };

  /* ---------------- entries ---------------- */

  function entriesFor(r) {
    const fv = r.valuation.instrumentFV;
    const pv = r.valuation.hedgedPV;
    const effective = r.valuation.effective;
    const ineffective = r.valuation.ineffective;
    const out = [];

    if (r.type === "fair_value") {
      if (pv !== 0) {
        out.push({
          no: "记-01",
          summary: "被套期项目公允价值变动（价格下跌）",
          lines: [
            { account: "公允价值变动损益", debit: Math.abs(pv), credit: 0 },
            { account: "存货——电解铜", debit: 0, credit: Math.abs(pv) },
          ],
        });
      }
      if (fv !== 0) {
        out.push({
          no: "记-02",
          summary: "套期工具公允价值变动",
          lines: [
            { account: "衍生金融工具——铜期货", debit: Math.abs(fv), credit: 0 },
            { account: "公允价值变动损益", debit: 0, credit: Math.abs(fv) },
          ],
        });
      }
      return { entries: out, effective, ineffective };
    }

    if (fv === 0) return { entries: out, effective, ineffective };
    const lines = [];
    if (fv > 0) {
      lines.push({ account: "衍生金融工具", debit: fv, credit: 0 });
      lines.push({ account: "其他综合收益——现金流量套期储备", debit: 0, credit: effective });
      if (ineffective > 0) lines.push({ account: "投资收益——套期无效部分", debit: 0, credit: ineffective });
    } else {
      lines.push({ account: "衍生金融工具", debit: 0, credit: Math.abs(fv) });
      lines.push({ account: "其他综合收益——现金流量套期储备", debit: effective, credit: 0 });
      if (ineffective > 0) lines.push({ account: "投资收益——套期无效部分", debit: ineffective, credit: 0 });
    }
    out.push({ no: "记-01", summary: "期末按公允价值重新计量套期工具", lines });
    return { entries: out, effective, ineffective };
  }

  /* ---------------- views ---------------- */

  function renderDashboard() {
    const active = activeRelations();
    const warning = active.filter((r) => r.status === "warning").length;
    const reserve = reserveTotal();
    const ineff = ineffectiveTotal();
    const totalFV = active.reduce((s, r) => s + Math.abs(r.valuation.instrumentFV), 0);
    const exposureRows = DB.exposures || [];
    const riskCount = new Set(exposureRows.map((e) => e.risk).filter(Boolean)).size;
    const exposureBase = exposureRows.reduce((s, e) => s + (Number(e.amount) || 0), 0);
    const exposureCovered = exposureRows.reduce((s, e) => s + (Number(e.amount) || 0) * (Number(e.hedgedPct) || 0), 0);
    const coverage = exposureBase ? Math.round((exposureCovered / exposureBase) * 100) : 0;

    const kpis = [
      { label: "在效套期关系", value: active.length, unit: "个", foot: `<span class="delta flat">含预警 ${warning} 个</span><span>覆盖 ${riskCount} 类风险</span>` },
      { label: "敞口覆盖率", value: String(coverage), unit: "%", foot: `<span class="delta flat">按敞口名义规模加权</span>` },
      { label: "现金流量套期储备", value: `¥ ${fmt0(reserve)}`, foot: `<span class="delta up">+60,000</span><span>本月增加</span>` },
      { label: "本期无效部分（净额）", value: `${ineff < 0 ? "−" : ""}¥ ${fmt0(Math.abs(ineff))}`, foot: `<span class="delta down">占工具变动 ${pct(Math.abs(ineff) / totalFV)}</span>` },
    ];

    const healthRows = active
      .map((r) => {
        const warn = r.status === "warning";
        return `
        <tr data-action="open-relation" data-id="${r.id}">
          <td><div class="strong">${r.name}</div><div class="muted" style="font-size:11px;margin-top:2px">${r.id}</div></td>
          <td>${r.typeLabel}</td>
          <td>
            <div class="health-row">
              <div class="health-bar ${warn ? "warn" : ""}"><i style="width:${Math.round(r.valuation.offset * 100)}%"></i></div>
              <span class="num" style="font-size:12px;color:var(--ink-2)">${pct(r.valuation.offset)}</span>
            </div>
          </td>
          <td class="num">${r.valuation.reserve ? fmt0(r.valuation.reserve) : "—"}</td>
          <td>${statusPill(r.status)}</td>
        </tr>`;
      })
      .join("");

    const alertItems = DB.alerts
      .map(
        (a) => `
      <div class="alert-item" data-action="open-relation" data-id="${a.relationId}">
        <span class="alert-dot ${a.level}"></span>
        <div class="body">
          <div class="title">${a.title}</div>
          <div class="desc">${a.desc}</div>
          <div class="meta">${a.meta} · ${a.relationId}</div>
        </div>
      </div>`
      )
      .join("");

    return `
    <div class="page-head">
      <div>
        <h1>工作台</h1>
        <p>${DB.meta.entity} · 报告期 ${DB.meta.period} · 数据截至 ${DB.meta.asOf}${DB.market && DB.market.source ? ` · 行情 ${DB.market.source} ${DB.market.as_of}` : ""}</p>
      </div>
      <div class="actions">
        ${DB.mode !== "standalone" && state.online && canWrite() ? `<button class="btn btn-ghost" data-action="refresh-market">刷新行情</button>` : ""}
        <button class="btn btn-ghost" data-action="export-audit">${ICON.down}导出审计包</button>
        ${canWrite() ? `<button class="btn btn-primary" data-action="new-relation">${ICON.plus}新建套期关系</button>` : ""}
      </div>
    </div>

    <div class="grid-4">
      ${kpis
        .map(
          (k) => `
        <div class="card kpi">
          <div class="label">${k.label}</div>
          <div class="value">${k.value}${k.unit ? `<small>${k.unit}</small>` : ""}</div>
          <div class="foot">${k.foot}</div>
        </div>`
        )
        .join("")}
    </div>

    <div class="grid-2 mt-16">
      <div class="card">
        <div class="card-head">
          <h2>关系健康度</h2>
          <span class="sub">抵销比率低于 80% 触发再平衡评估</span>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>关系</th><th>类型</th><th>抵销比率</th><th class="num">储备余额</th><th>状态</th></tr></thead>
            <tbody>${healthRows}</tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>预警清单</h2>
          <span class="sub">${DB.alerts.length} 条</span>
        </div>
        <div class="alert-list">${alertItems}</div>
      </div>
    </div>

    <div class="grid-2 mt-16">
      <div class="card">
        <div class="card-head">
          <h2>现金流量套期储备</h2>
          <span class="sub">近 6 个月 · 期末 ¥ ${fmt0(reserve)}</span>
        </div>
        <div class="card-body">
          ${sparkline(DB.trend)}
          <div style="display:flex;justify-content:space-between;margin-top:8px;font-size:11px;color:var(--muted-2)">
            ${(DB.trendLabels || []).map((t) => `<span>${t}</span>`).join("")}
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><h2>本期要点</h2></div>
        <div class="card-body" style="display:flex;flex-direction:column;gap:12px">
          <div class="check ok"><span class="dot">${ICON.check}</span><div><div class="t">${active.length} 个关系完成期末计量</div><div class="d">分录合计 ${active.reduce((s, r) => s + ((r.entries && r.entries.length) || 0), 0)} 条</div></div></div>
          ${(() => {
            const wr = active.find(r=>r.assessment?.conclusion==="应终止") || active.find(r=>r.status==="warning");
            return wr
              ? `<div class="check warn"><span class="dot">${ICON.alert}</span><div><div class="t">${esc(wr.id)} · ${esc(wr.assessment?.conclusion || "需复核")}</div><div class="d">抵销比率 ${pct(wr.valuation.offset)}，请核对本期测试依据</div></div></div>`
              : `<div class="check ok"><span class="dot">${ICON.check}</span><div><div class="t">无预警关系</div><div class="d">抵销比率均在监控区间</div></div></div>`;
          })()}
          <div class="check ok"><span class="dot">${ICON.check}</span><div><div class="t">关账检查 ${DB.closing ? DB.closing.summary.passed : 0}/${DB.closing ? DB.closing.summary.total : 0} 通过</div><div class="d">${DB.closing && DB.closing.status === "closed" ? "本期已关账" : "本期可以关账"}</div></div></div>
          <div class="check no" style="opacity:.55"><span class="dot">${ICON.arrow}</span><div><div class="t">下一期按期末流程准备</div><div class="d">估值、测试、凭证、文档逐项收口</div></div></div>
        </div>
      </div>
      <div class="card mt-16">
        <div class="card-head"><h2>主体汇总</h2><span class="sub">按主体合并，未做内部抵销</span></div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>主体</th><th class="num">关系</th><th class="num">生效</th><th class="num">储备</th><th class="num">无效部分</th><th class="num">敞口</th></tr></thead>
          <tbody>${(DB.consolidation ? DB.consolidation.entities : []).map((e) => `
            <tr class="no-hover">
              <td class="strong">${e.name}</td>
              <td class="num">${e.relations}</td>
              <td class="num">${e.active}</td>
              <td class="num">${e.reserve ? fmt0(e.reserve) : "—"}</td>
              <td class="num">${e.ineffective ? fmt0(e.ineffective) : "—"}</td>
              <td class="num">${e.exposureCount} 笔 / ${fmt0(e.exposureAmount)}</td>
            </tr>`).join("")}</tbody>
        </table></div>
      </div>
    </div>`;
  }

  function closeModal() {
    const modal = $("#modal");
    if (modal) modal.hidden = true;
  }

  function openFormModal(title, sub, fields, submitLabel, onSubmit) {
    const body = $("#modal-body");
    body.innerHTML = `
      <div class="modal-head"><h2>${title}</h2><button type="button" data-action="close-modal" aria-label="关闭">×</button></div>
      <div class="modal-sub">${sub}</div>
      ${fields}
      <div class="modal-actions">
        <button class="btn btn-ghost" type="button" data-action="close-modal">取消</button>
        <button class="btn btn-primary" type="button" id="modal-submit">${submitLabel}</button>
      </div>`;
    $("#modal").hidden = false;
    $("#modal-submit").onclick = function () { onSubmit(this); };
  }

  function openNetInvestment() {
    openFormModal("新建境外净投资套期", "用于境外子公司净资产份额的汇率风险对冲", `
      <label class="modal-field">名称<input id="ni-name" value="境外经营净投资套期"></label>
      <label class="modal-field">净投资金额<input id="ni-notional" type="number" step="0.01" value="1000000"></label>
      <label class="modal-field">币种<input id="ni-currency" value="USD"></label>
      <label class="modal-field">远期汇率<input id="ni-rate" type="number" step="0.0001" value="7.0000"></label>
      <label class="modal-field">对手方<input id="ni-counterparty" value="中国银行"></label>
    `, "创建", function (button) {
      button.disabled = true;
      window.HAAApi.post("/api/relations/net-investment", {
        name: $("#ni-name").value.trim(),
        notional: Number($("#ni-notional").value),
        currency: $("#ni-currency").value.trim().toUpperCase(),
        contractRate: $("#ni-rate").value,
        counterparty: $("#ni-counterparty").value.trim(),
      })
        .then((rel) => {
          closeModal();
          return refreshFromApi().then(() => {
            location.hash = "#/relation/" + rel.id;
            toast("净投资套期已创建，待复核");
          });
        })
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openDispose(r) {
    openFormModal("处置境外经营", `${r.id} · 当前储备 ¥${fmt0(r.valuation.reserve)} · 处置后按比例转出`, `
      <label class="modal-field">处置比例（0–1）<input id="dp-portion" type="number" min="0.01" max="1" step="0.01" value="1"></label>
      <label class="modal-field">处置原因<textarea id="dp-reason">出售部分股权</textarea></label>
    `, "确认处置", function (button) {
      const portion = Number($("#dp-portion").value);
      if (!(portion > 0 && portion <= 1)) { toast("处置比例必须在 0 到 1 之间"); return; }
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.id}/dispose`, {
        portion: portion, reason: $("#dp-reason").value.trim(),
      })
        .then((rel) => {
          closeModal();
          return refreshFromApi().then(() => toast(rel.status === "terminated" ? "已全部处置" : "已部分处置，剩余继续"));
        })
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openAmortization(r) {
    openFormModal("建立摊销计划", `${r.id} · 本期账面调整 ¥${fmt0(Math.abs(r.valuation.hedgedPV))} · 按年金法逐期摊销`, `
      <label class="modal-field">年利率（小数，5% 填 0.05）<input id="am-rate" type="text" inputmode="decimal" value="0.05"></label>
      <label class="modal-field">摊销月数<input id="am-months" type="number" min="1" max="360" step="1" value="12"></label>
    `, "建立计划", function (button) {
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.id}/amortization`, {
        rate: Number($("#am-rate").value), months: Number($("#am-months").value),
      })
        .then(() => refreshFromApi().then(() => { closeModal(); toast("摊销计划已建立"); }))
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openEdit(r) {
    const amort = r.type === "fair_value"
      ? `<label class="modal-field">摊销年利率（可选，5% 填 0.05）<input id="ed-amort-rate" type="text" value=""></label>
         <label class="modal-field">摊销月数（可选）<input id="ed-amort-months" type="number" min="1" max="360" value=""></label>`
      : "";
    openFormModal("编辑套期关系", `${r.id} · 修改后版本加一，备忘录回到待复核`, `
      <label class="modal-field">被套期项目数量<input id="ed-hedged" type="number" step="0.01" value="${r.hedged.amount}"></label>
      <label class="modal-field">工具名义金额<input id="ed-instrument" type="number" step="0.01" value="${r.instrument.notional}"></label>
      <label class="modal-field">对手方<input id="ed-counterparty" type="text" value="${esc(r.instrument.counterparty || "")}"></label>
      <label class="modal-field">到期日<input id="ed-end" type="date" value="${r.instrument.end}"></label>
      ${amort}
      <label class="modal-field">修改原因<textarea id="ed-reason">调整套保数量</textarea></label>
    `, "保存修改", function (button) {
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.id}/edit`, {
        hedgedNotional: Number($("#ed-hedged").value),
        instrumentNotional: Number($("#ed-instrument").value),
        counterparty: $("#ed-counterparty").value.trim(),
        endDate: $("#ed-end").value,
        amortRate: $("#ed-amort-rate") ? $("#ed-amort-rate").value : "",
        amortMonths: $("#ed-amort-months") ? $("#ed-amort-months").value : "",
        reason: $("#ed-reason").value.trim(),
      })
        .then(() => refreshFromApi().then(() => { closeModal(); toast("关系已修改，备忘录待复核"); }))
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openReclassify(r) {
    const closing = r.reserveRoll ? r.reserveRoll.closing : 0;
    openFormModal("结转储备", `${r.id} · 当前储备 ¥${fmt0(closing)}`, `
      <label class="modal-field">结转金额（输入正数，借贷方向由余额方向决定）<input id="rc-amount" type="number" step="0.01" value="${Math.abs(closing)}"></label>
      <label class="modal-field">结转目标<select id="rc-target">
        <option value="pl">转损益</option>
        <option value="inventory">转存货成本</option>
      </select></label>
      <label class="modal-field">说明<textarea id="rc-note">预期交易已发生，储备结转</textarea></label>
    `, "确认结转", function (button) {
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.id}/reserve/reclassify`, {
        amount: Number($("#rc-amount").value),
        target: $("#rc-target").value,
      })
        .then(() => refreshFromApi().then(() => { closeModal(); toast("储备已结转"); }))
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openHedgeCostReclassify(r) {
    openFormModal("结转套期成本", `${r.relationId} · 当前套期成本 ¥${fmt0(r.closing)}`, `
      <label class="modal-field">结转金额<input id="hc-amount" type="number" step="0.01" value="${Math.abs(r.closing)}"></label>
      <label class="modal-field">结转去向<select id="hc-target">
        <option value="pl">转当期损益</option>
        <option value="inventory">转存货成本</option>
      </select></label>
      <label class="modal-field">说明<textarea id="hc-note">套期成本结转</textarea></label>
    `, "确认结转", function (button) {
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.relationId}/hedge-cost/reclassify`, {
        amount: Number($("#hc-amount").value), target: $("#hc-target").value,
      })
        .then(() => refreshFromApi().then(() => { closeModal(); toast("套期成本已结转"); }))
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function openTerminate(r) {
    const body = $("#modal-body");
    body.innerHTML = `
      <div class="modal-head"><h2>终止套期关系</h2><button type="button" data-action="close-modal" aria-label="关闭">×</button></div>
      <div class="modal-sub">${r.id} · ${r.name} · 当前储备 ¥${fmt0(r.valuation.reserve)}</div>
      <label class="modal-field">终止比例（0–1，1 表示整条终止）
        <input id="term-portion" type="number" min="0.01" max="1" step="0.01" value="1">
      </label>
      <label class="modal-field">预期交易状态
        <select id="term-probable">
          <option value="yes">仍很可能发生（保留储备）</option>
          <option value="no">不再发生（储备转损益）</option>
          <option value="unknown">不确定（先补充证据）</option>
        </select>
      </label>
      <label class="modal-field">终止原因
        <textarea id="term-reason">风险管理目标变化</textarea>
      </label>
      <div class="modal-actions">
        <button class="btn btn-ghost" type="button" data-action="close-modal">取消</button>
        <button class="btn btn-primary" type="button" id="term-submit">确认终止</button>
      </div>`;
    $("#modal").hidden = false;

    $("#term-submit").onclick = function () {
      const portion = Number($("#term-portion").value);
      if (!(portion > 0 && portion <= 1)) {
        toast("终止比例必须在 0 到 1 之间");
        return;
      }
      const probable = $("#term-probable").value;
      if (probable === "unknown") {
        toast("预期交易状态不确定，请先补充证据再终止");
        return;
      }
      const treatment = probable === "no" ? "release" : "retain";
      const reason = $("#term-reason").value.trim();
      const button = this;
      button.disabled = true;
      window.HAAApi.post(`/api/relations/${r.id}/terminate`, {
        treatment: treatment, reason: reason, portion: portion,
        forecastProbable: probable === "yes",
      })
        .then((rel) => {
          closeModal();
          return refreshFromApi().then(() => toast(rel.status === "terminated" ? "关系已终止" : "已部分终止，剩余继续生效"));
        })
        .catch((err) => {
          button.disabled = false;
          toast(err.message);
        });
    };
  }

  function previewImport(input, csv) {
    const period = DB.closing ? DB.closing.period : "";
    const configs = {
      "exp-file": { kind: "exposure", path: "/api/exposures/import", extra: {} },
      "ins-file": { kind: "instrument", path: "/api/instruments/import", extra: {} },
      "val-file": { kind: "valuation", path: "/api/valuations/import", extra: {} },
      "gl-file": { kind: "gl", path: "/api/gl/import", extra: { period: period } },
    };
    const cfg = configs[input.id];
    if (!cfg) return;
    window.HAAApi.post("/api/imports/preview", { kind: cfg.kind, csv: csv, period: period })
      .then((preview) => {
        const errors = preview.errors || [];
        const sample = (preview.sample || []).map((x) => `<li>${x}</li>`).join("");
        const body = `
          ${errors.length ? `<div class="check warn" style="padding:8px 12px"><div><div class="t">有 ${errors.length} 个错误，不能导入</div><div class="d">${errors.join("；")}</div></div></div>` : ""}
          <div class="hint" style="margin:10px 0">共 ${preview.total} 行，新增 ${preview.created} 行，更新 ${preview.updated} 行。</div>
          ${sample ? `<ul style="font-size:12px;color:var(--muted);padding-left:18px">${sample}</ul>` : ""}`;
        openFormModal("导入预览", errors.length ? "修正后再导入" : "确认后写入数据库", body,
          errors.length ? "关闭" : "确认导入", function (button) {
            if (errors.length) { closeModal(); return; }
            button.disabled = true;
            window.HAAApi.post(cfg.path, { csv: csv, ...cfg.extra })
              .then((res) => refreshFromApi().then(() => {
                closeModal();
                toast(`导入完成：新增 ${res.created}，更新 ${res.updated}`);
              }))
              .catch((err) => { button.disabled = false; toast(err.message); });
          });
      })
      .catch((err) => toast(err.message));
  }

  function downloadText(text, filename) {
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function downloadJson(obj, filename) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function sparkline(values) {
    const vals = (Array.isArray(values) ? values : []).map(Number).filter(Number.isFinite);
    if (vals.length < 2) {
      return `<div class="hint" style="padding:22px 0">暂无历史储备趋势，待有多个期间数据后显示。</div>`;
    }
    const w = 560;
    const h = 64;
    const max = Math.max.apply(null, vals) || 1;
    const step = w / (vals.length - 1);
    const pts = vals.map((v, i) => [i * step, h - 6 - (v / max) * (h - 14)]);
    const line = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ");
    const area = `${line} L${w} ${h} L0 ${h} Z`;
    const last = pts[pts.length - 1];
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
      <defs><linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d9488" stop-opacity=".16"/><stop offset="1" stop-color="#0d9488" stop-opacity="0"/></linearGradient></defs>
      <path class="area" d="${area}"></path>
      <path class="line" d="${line}" vector-effect="non-scaling-stroke"></path>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="3"></circle>
    </svg>`;
  }

  function renderInbox() {
    const box = DB.inbox;
    if (!box) {
      return `<div class="page-head"><div><h1>待办</h1><p>离线模式不提供待办清单。</p></div></div>`;
    }
    const block = (kind, title, hint) => {
      const items = box.items.filter((i) => i.kind === kind);
      if (!items.length) {
        return `<div class="card"><div class="card-head"><h2>${title}</h2><span class="sub">0 项</span></div>
          <div class="card-body"><div class="hint">${hint}</div></div></div>`;
      }
      return `<div class="card">
        <div class="card-head"><h2>${title}</h2><span class="sub">${items.length} 项</span></div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>关系</th><th>待办</th><th>说明</th></tr></thead>
          <tbody>${items.map((i) => `
            <tr data-action="open-relation" data-id="${i.relationId}">
              <td class="strong">${i.relationId}</td>
              <td>${i.title}</td>
              <td class="muted">${i.detail}</td>
            </tr>`).join("")}</tbody>
        </table></div>
      </div>`;
    };

    return `
    <div class="page-head">
      <div><h1>待办</h1><p>报告期 ${box.period} · 当前角色 ${box.role} · 点击待办进入关系处理</p></div>
    </div>
    <div class="grid-4">
      <div class="card kpi"><div class="label">待办总数</div><div class="value">${box.summary.total}<small>项</small></div><div class="foot"><span>复核加数据待补</span></div></div>
      <div class="card kpi"><div class="label">复核待办</div><div class="value">${box.summary.review}<small>项</small></div><div class="foot"><span>文档、凭证、审批</span></div></div>
      <div class="card kpi"><div class="label">数据待补</div><div class="value">${box.summary.data}<small>项</small></div><div class="foot"><span>测试、凭证、台账</span></div></div>
      <div class="card kpi"><div class="label">当前角色</div><div class="value" style="font-size:16px">${box.role}</div><div class="foot"><span>按角色过滤</span></div></div>
    </div>
    <div class="stack mt-16">
      ${block("review", "复核待办", "没有待复核事项")}
      ${block("data", "数据待补", "本期数据齐全")}
    </div>`;
  }

  function renderExposures() {
    const rows = DB.exposures
      .map(
        (e) => `
      <tr data-action="${e.relationId ? "open-relation" : "new-relation"}" data-id="${e.relationId || e.id}">
        <td><div class="strong">${e.desc}</div><div class="muted" style="font-size:11px;margin-top:2px">${e.ref}</div></td>
        <td>${e.kind}</td>
        <td>${e.risk}<div class="muted" style="font-size:11px">${e.pair}</div></td>
        <td class="num strong">${e.amountLabel}</td>
        <td>${e.date}</td>
        <td>
          <div class="health-row">
            <div class="health-bar ${e.hedgedPct < 0.8 ? "warn" : ""}"><i style="width:${Math.round(e.hedgedPct * 100)}%"></i></div>
            <span style="font-size:11.5px;color:var(--muted)">${Math.round(e.hedgedPct * 100)}%</span>
          </div>
        </td>
        <td>${e.status === "已套保" ? '<span class="pill green">已套保</span>' : e.status === "部分套保" ? '<span class="pill amber">部分套保</span>' : '<span class="pill gray">未套保</span>'}</td>
        <td>${e.counterpartyEntityId ? `<span class="pill blue">${esc(e.counterpartyEntityName || e.counterpartyEntityId)}</span>` : (canWrite() ? `<button class="btn btn-ghost btn-sm" data-action="set-internal-counterparty" data-id="${e.id}">设为内部</button>` : "—")}</td>
      </tr>`
      )
      .join("");

    return `
    <div class="page-head">
      <div><h1>敞口池</h1><p>按主体、币种、期限归集的可套保敞口，未做内部交易抵销。</p></div>
      <div class="actions">
        ${canWrite() ? `<button class="btn btn-primary" data-action="new-relation">${ICON.plus}发起套保</button>` : ""}
        ${state.online && canWrite() ? `<details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <div class="menu-title">敞口数据</div>
          <label class="btn btn-ghost" style="cursor:pointer">导入敞口<input id="exp-file" type="file" accept=".csv,text/csv" hidden></label>
          <button class="btn btn-ghost" data-action="exposure-template">下载模板</button>
        </div></details>` : ""}
      </div>
    </div>
    ${(() => {
      const exposures = DB.exposures || [];
      const risks = new Set(exposures.map((e) => e.risk).filter(Boolean)).size;
      const open = exposures.filter((e) => e.status !== "已套保");
      const base = exposures.reduce((s, e) => s + (Number(e.amount) || 0), 0);
      const covered = exposures.reduce((s, e) => s + (Number(e.amount) || 0) * (Number(e.hedgedPct) || 0), 0);
      const weighted = base ? Math.round((covered / base) * 100) : 0;
      const anomalies = exposures.filter((e) => e.status === "部分套保" && (Number(e.hedgedPct) || 0) < 0.8).length;
      const openLabel = open.length ? open.slice(0, 2).map((e) => e.desc).join("、") + (open.length > 2 ? "等" : "") : "无";
      return `<div class="grid-4">
        <div class="card kpi"><div class="label">敞口笔数</div><div class="value">${exposures.length}<small>笔</small></div><div class="foot"><span>覆盖 ${risks} 类风险</span></div></div>
        <div class="card kpi"><div class="label">未套保敞口</div><div class="value">${open.length}<small>笔</small></div><div class="foot"><span>${openLabel}</span></div></div>
        <div class="card kpi"><div class="label">加权覆盖率</div><div class="value">${weighted}<small>%</small></div><div class="foot"><span>按敞口名义规模加权</span></div></div>
        <div class="card kpi"><div class="label">待处理异常</div><div class="value">${anomalies}<small>笔</small></div><div class="foot"><span>${anomalies ? "部分套保低于下限" : "无低于下限"}</span></div></div>
      </div>`;
    })()}
    <div class="card mt-16">
      <div class="card-head"><h2>敞口台账</h2><span class="sub">按到期日排序</span></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>敞口</th><th>项目性质</th><th>风险</th><th class="num">名义金额 / 数量</th><th>到期日</th><th>套保比例</th><th>状态</th><th>内部对手方</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>净敞口</h2><span class="sub">仅外汇，按币种与到期月归集</span></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>币种</th><th>到期月</th><th class="num">收入</th><th class="num">支出</th><th class="num">抵销影响</th><th class="num">净额</th><th>笔数</th></tr></thead>
          <tbody>
            ${(DB.netExposures || []).map((n) => `
              <tr class="no-hover">
                <td>${n.currency}</td>
                <td>${n.bucket}</td>
                <td class="num">${fmt0(n.inflow)}</td>
                <td class="num">${fmt0(n.outflow)}</td>
                <td class="num muted">${n.eliminated ? fmt0(n.eliminated) : "—"}</td>
                <td class="num strong">${n.net < 0 ? "−" : ""}${fmt0(Math.abs(n.net))}</td>
                <td>${n.count}</td>
              </tr>`).join("") || `<tr class="no-hover"><td colspan="6" class="muted">暂无可归集的外汇敞口；先导入敞口 CSV 或从上游同步。</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>`;
  }

  function renderRelations() {
    const q = state.search.trim().toLowerCase();
    let list = state.relations.slice();
    if (state.filter !== "all") list = list.filter((r) => r.status === state.filter);
    if (state.entityFilter) list = list.filter((r) => r.entity === state.entityFilter);
    if (q) list = list.filter((r) => (r.id + r.name + r.entity + r.instrument.ref).toLowerCase().includes(q));

    const chips = [
      ["all", "全部"],
      ["active", "生效"],
      ["warning", "预警"],
      ["terminated", "已终止"],
    ]
      .map(
        ([k, label]) =>
          `<button class="chip" style="${state.filter === k ? "background:#0f172a;color:#fff" : ""}" data-action="filter" data-filter="${k}">${label}</button>`
      )
      .join("");

    const rows = list
      .map(
        (r) => `
      <tr data-action="open-relation" data-id="${r.id}">
        <td><div class="strong">${r.id}</div><div class="muted" style="font-size:11px;margin-top:2px">${r.designatedAt}</div></td>
        <td><div class="strong">${r.name}</div><div class="muted" style="font-size:11px;margin-top:2px">${r.entity}</div></td>
        <td>${typePill(r.type)}</td>
        <td>${r.risk}<div class="muted" style="font-size:11px">${r.pair}</div></td>
        <td class="num">${r.ratio.toFixed(2)}</td>
        <td class="num">${offsetText(r)}</td>
        <td class="num">${r.valuation.reserve ? fmt0(r.valuation.reserve) : "—"}</td>
        <td>${statusPill(r.status)}</td>
      </tr>`
      )
      .join("");

    return `
    <div class="page-head">
      <div><h1>套期关系</h1><p>每个关系一份档案，串联指定、测试、计量、披露与审计证据。</p></div>
      <div class="actions">
        <select id="entity-filter" style="height:34px;border:1px solid var(--line);border-radius:8px;padding:0 10px;background:#fff;font-size:13px">
          <option value="">全部主体</option>
          ${[...new Set(state.relations.map((r) => r.entity))].map((e) => `<option value="${e}" ${state.entityFilter === e ? "selected" : ""}>${e}</option>`).join("")}
        </select>
        ${canWrite() ? `<button class="btn btn-primary" data-action="new-relation">${ICON.plus}新建关系</button>` : ""}
        ${state.online ? `<details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <div class="menu-title">导入与模板</div>
          ${DB.mode !== "standalone" && canWrite() ? `<label class="btn btn-ghost" style="cursor:pointer">导入上游包<input id="bundle-file" type="file" accept=".json,application/json" hidden></label><button class="btn btn-ghost" data-action="bundle-sample">下载示例包</button>` : ""}
          ${canWrite() ? `<label class="btn btn-ghost" style="cursor:pointer">导入合约<input id="ins-file" type="file" accept=".csv,text/csv" hidden></label><button class="btn btn-ghost" data-action="instrument-template">下载模板</button>` : ""}
          <div class="menu-title">其他</div>
          <button class="btn btn-ghost" data-action="export-memo-batch">${ICON.down}批量备忘录</button>
          ${canWrite() ? `<button class="btn btn-ghost" data-action="new-net-investment">新建净投资</button>` : ""}
        </div></details>` : ""}
      </div>
    </div>
    <div class="card">
      <div class="card-head">
        <div style="display:flex;gap:6px">${chips}</div>
        <span class="sub">${list.length} / ${state.relations.length} 个关系</span>
      </div>
      ${
        list.length
          ? `<div class="table-wrap"><table class="table">
              <thead><tr><th>编号</th><th>关系</th><th>类型</th><th>被套期风险</th><th class="num">比率</th><th class="num">抵销</th><th class="num">储备</th><th>状态</th></tr></thead>
              <tbody>${rows}</tbody>
            </table></div>`
          : `<div class="empty"><strong>没有匹配的关系</strong>换个关键词，或调整筛选条件。<div style="margin-top:12px"><button class="btn btn-ghost btn-sm" data-action="clear-relation-filters">清除筛选</button></div></div>`
      }
    </div>`;
  }

  function relationNextStep(r) {
    if (r.status === "pending") return { text: "关系待复核；复核通过后才能进入测试和计量。", action: null };
    if (r.status === "terminated") return { text: "关系已终止；可查看终止记录、剩余储备和披露。", action: null };
    if (!(r.tests || []).length) {
      return { text: "尚未运行有效性测试；先完成测试，再生成会计凭证。", action: canWrite() ? { action: "run-test", label: "运行测试" } : null };
    }
    const meta = r.entriesMeta || {};
    if (!meta.persisted || !(r.entries || []).length) {
      return { text: "测试已就绪；下一步按本期估值生成会计凭证。", action: canWrite() ? { action: "generate-entries", label: "生成凭证" } : null };
    }
    if (meta.status === "draft") {
      return { text: "凭证草稿待复核；复核后才能进入期末披露和关账。", action: canApprove() ? { action: "review-entries", label: "复核凭证" } : null };
    }
    return { text: "凭证已复核；可继续检查披露、期末关账和审计证据。", action: null };
  }

  function renderRelation(id) {
    const r = byId(id);
    if (!r) return `<div class="empty"><strong>关系不存在</strong>它可能已被归档。</div>`;

    const tabs = [
      ["archive", "档案"],
      ["effectiveness", "有效性"],
      ["accounting", "会计处理"],
      ["docs", "文档与轨迹"],
      ["lineage", "血缘与审计"],
    ];
    const tabHtml = tabs
      .map(([k, label]) => `<button class="tab ${state.tab === k ? "active" : ""}" data-action="tab" data-tab="${k}">${label}</button>`)
      .join("");

    let body = "";
    if (state.tab === "archive") body = archiveTab(r);
    if (state.tab === "effectiveness") body = effectivenessTab(r);
    if (state.tab === "accounting") body = accountingTab(r);
    if (state.tab === "docs") body = docsTab(r);
    if (state.tab === "lineage") body = lineageTab(r);

    return `
    <div class="detail-head">
      <div>
        <div class="detail-title">
          <h1>${r.name}</h1>
          ${statusPill(r.status)}
          ${typePill(r.type)}
        </div>
        <div class="detail-meta">
          <span>关系编号 <b>${r.id}</b></span>
          <span>主体 <b>${r.entity}</b></span>
          <span>指定日 <b>${r.designatedAt}</b></span>
          <span>文档 <b>${r.docStatus}</b></span>
          <span>准则 <b>${r.rulePack || "CAS24-2017"}</b></span>
        </div>
      </div>
      <div class="actions" style="display:flex;gap:10px;flex-shrink:0">
        ${canApprove() && r.type === "net_investment" && (r.status === "active" || r.status === "warning") ? `<button class="btn btn-ghost" data-action="dispose" data-id="${r.id}">处置</button>` : ""}
        ${canApprove() && (r.status === "active" || r.status === "warning") ? `<button class="btn btn-ghost" data-action="rebalance" data-id="${r.id}">再平衡</button><button class="btn btn-ghost" data-action="terminate" data-id="${r.id}">终止</button>` : ""}
        ${r.docStatus !== "已复核" && canApprove() ? `<button class="btn btn-ghost" data-action="review-document" data-id="${r.id}">复核文档</button>` : ""}
        ${canWrite() && r.status !== "terminated" ? `<button class="btn btn-ghost" data-action="edit-relation" data-id="${r.id}">编辑</button>` : ""}
        <button class="btn btn-ghost" data-action="export-bundle" data-id="${r.id}">导出会计包</button>
        <button class="btn btn-ghost" data-action="export-relation" data-id="${r.id}">${ICON.down}导出档案</button>
        <button class="btn btn-primary" data-action="tab" data-tab="docs">查看备忘录</button>
      </div>
    </div>

    <div class="card" style="padding:18px 20px;margin-bottom:20px">
      <div class="meta-grid">
        <div class="item"><div class="k">被套期项目</div><div class="v">${r.hedged.amountLabel}</div></div>
        <div class="item"><div class="k">套期工具</div><div class="v">${r.instrument.kind} · ${r.instrument.ref}</div></div>
        <div class="item"><div class="k">套期比率</div><div class="v num">${r.ratio.toFixed(2)}</div></div>
        <div class="item"><div class="k">当前计量抵销比率</div><div class="v num">${offsetText(r)}</div></div>
        <div class="item"><div class="k">最近测试抵销比率</div><div class="v num">${r.tests && r.tests[0] && r.tests[0].offset != null ? pct(r.tests[0].offset) : "—"}</div></div>
        <div class="item"><div class="k">工具到期日</div><div class="v num">${r.instrument.end}</div></div>
        <div class="item"><div class="k">本期无效部分</div><div class="v num">${r.valuation.ineffective < 0 ? "−" : ""}¥ ${fmt0(Math.abs(r.valuation.ineffective))}</div></div>
        <div class="item"><div class="k">储备余额</div><div class="v num">${r.valuation.reserve ? "¥ " + fmt0(r.valuation.reserve) : "—"}</div></div>
        <div class="item"><div class="k">评估方法</div><div class="v">${esc(r.effectivenessMethod?.label || r.method)}</div></div>
      </div>
    </div>

    ${(() => {
      const next = relationNextStep(r);
      return `<div class="next-action"><div><span class="next-kicker">下一步</span><span>${esc(next.text)}</span></div>${next.action ? `<button class="btn btn-primary btn-sm" data-action="${next.action.action}" data-id="${r.id}">${next.action.label}</button>` : ""}</div>`;
    })()}
    ${r.status === "pending" ? pendingBanner(r) : ""}
    <div class="tabs">${tabHtml}</div>
    <div id="tab-body">${body}</div>`;
  }

  function pendingBanner(r) {
    const p = r.approvalPolicy || {};
    const selfBlocked = !!(p.preparer && state.user && p.preparer === state.user.name);
    const already = !!(state.user && (p.approvedBy || []).includes(state.user.username));
    const blocked = selfBlocked || already;
    const note = p.dualApproval
      ? `大额关系 · 需 ${p.requiredApprovals} 人审批，已批 ${p.approvedCount} 人${p.approvedBy && p.approvedBy.length ? "（" + p.approvedBy.join("、") + "）" : ""} · 制单人：${esc(p.preparer || "")}`
      : (p.preparer ? `制单人：${esc(p.preparer)} · 四眼原则：制单人不能审批自己提交的关系` : "指定备忘录尚未复核，暂不生成会计分录。");
    return `<div class="pending-banner">
      <div><strong>待复核</strong><span>${note}</span></div>
      ${
        canApprove()
          ? `<div class="actions">
               <button class="btn btn-ghost btn-sm" data-action="approve" data-id="${r.id}" data-decision="rejected" ${blocked ? "disabled title=\"请由另一位复核人处理\"" : ""}>驳回</button>
               <button class="btn btn-primary btn-sm" data-action="approve" data-id="${r.id}" data-decision="approved" ${blocked ? "disabled title=\"请由另一位复核人处理\"" : ""}>通过</button>
             </div>`
          : ""
      }
    </div>`;
  }

  function archiveTab(r) {
    return `
    <div class="grid-half">
      <div class="card">
        <div class="card-head"><h2>风险管理目标与策略</h2></div>
        <div class="card-body prose">
          <p><strong style="color:var(--ink)">目标</strong>　${r.objective}</p>
          <p><strong style="color:var(--ink)">策略</strong>　${r.strategy}</p>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2>被套期项目</h2></div>
        <div class="card-body">
          <dl class="def-list">
            <dt>项目描述</dt><dd>${r.hedged.desc}</dd>
            <dt>单据编号</dt><dd>${r.hedged.ref}</dd>
            <dt>项目性质</dt><dd>${r.hedged.kind}</dd>
            <dt>数量 / 金额</dt><dd>${r.hedged.amountLabel}</dd>
            <dt>预计到期</dt><dd>${r.hedged.period}</dd>
          </dl>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2>套期工具</h2></div>
        <div class="card-body">
          <dl class="def-list">
            <dt>工具类型</dt><dd>${r.instrument.kind}</dd>
            <dt>合约编号</dt><dd>${r.instrument.ref}</dd>
            <dt>名义金额 / 数量</dt><dd>${r.instrument.notionalLabel}</dd>
            <dt>价格条款</dt><dd>${r.instrument.rate}</dd>
            <dt>估值模型（上游）</dt><dd>${esc(r.valuation.modelLabel || "上游未提供")}${r.valuation.model ? ` <span class="hint">${esc(r.valuation.model)}</span>` : ""}</dd>
            <dt>存续期间</dt><dd>${r.instrument.start} 至 ${r.instrument.end}</dd>
            <dt>对手方</dt><dd>${r.instrument.counterparty}（${r.instrument.creditRating}）</dd>
          </dl>
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2>指定与文档</h2></div>
        <div class="card-body">
          <dl class="def-list">
            <dt>套期类型</dt><dd>${r.typeLabel}</dd>
            <dt>被套期风险</dt><dd>${r.risk}（${r.pair}）</dd>
            <dt>评估方法</dt><dd>${esc(r.effectivenessMethod?.label || r.method)}</dd>
            <dt>比率依据</dt><dd>${r.ratioBasis}</dd>
            <dt>文档状态</dt><dd>${r.docStatus}${r.docStatus === "待复核" ? ' <span class="pill amber" style="margin-left:6px">待复核</span>' : ""}</dd>
          </dl>
        </div>
      </div>
    </div>`;
  }

  function effectivenessTab(r) {
    const terminated = r.status === "terminated";
    const last = r.tests[0] || {};
    const a = r.assessment;
    const verdict = a?.conclusion || last.conclusion || "待核对";
    const warn = !terminated && verdict !== "有效";
    const conditions = a ? [
      {ok:a.economic, title:"经济关系", desc:a.economic?"通过本期经济关系检查。":"未通过。请核对变动方向和风险关联。"},
      {ok:a.creditOK, title:"信用风险不占主导", desc:a.creditOK?"本期信用风险检查通过。":"本期信用风险检查未通过。"},
      {ok:a.ratioOK, title:"套期比率", desc:`指定比率 ${r.ratio.toFixed(4)}，本期内控区间 ${esc(a.floor)} 至 ${esc(a.cap)}。`}
    ] : [];

    const condHtml = conditions
      .map(
        (c) => `
      <div class="cond ${c.ok ? "" : "warn"}">
        <span class="ico">${c.ok ? ICON.check : ICON.alert}</span>
        <div><div class="t">${c.title}</div><div class="d">${c.desc}</div></div>
      </div>`
      )
      .join("");

    const history = r.tests
      .map(
        (t) => `
      <tr class="no-hover"><td>${t.date}</td><td>${t.method}</td><td class="num">${t.offset === null ? "—" : pct(t.offset)}</td><td class="num">${t.r2 === null ? "—" : t.r2.toFixed(3)}</td><td>${t.conclusion}</td></tr>`
      )
      .join("");

    const bridge = r.gainLossBridge || null;
    const timing = r.designationTiming || null;
    const ineff = r.ineffectiveAnalysis || { causeCodes: [], note: "", decision: "", evidence: "", updatedAt: null, updatedBy: null };
    const ineffHasWarning = (r.diagnosis?.causes || []).some((c) => c.code === "ineffective");
    const canEditAnalysis = state.online && !!state.user && state.user.role !== "auditor";

    const awaiting = r.status === "pending";
    const noTests = !r.tests.length;
    const verdictText = awaiting ? "待复核" : terminated ? "套期关系已终止" : noTests ? "待首次测试" : esc(verdict);
    const verdictSub = awaiting
      ? "指定备忘录尚未复核，审批通过后才能运行测试与生成分录"
      : terminated
      ? `终止日 ${r.instrument.end} · 累计储备已结转 · 无后续计量`
      : noTests
      ? "关系已生效，等待首个资产负债表日计量"
      : `最近测试 ${last.date || "—"} · ${last.method || ""} · 抵销比率 ${pct(r.valuation.offset)} · 无效部分 ¥ ${fmt0(r.valuation.ineffective)}`;

    const em = r.effectivenessMethod || {};
    const emMetrics = em.metrics || {};
    const canEditMethod = state.online && !!state.user && state.user.role !== "auditor";
    const methodConfirmed = !!em.confirmed;
    const methodMetricNotes = (emMetrics.notes || []).join("；");
    const methodControls = canEditMethod
      ? `<div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin-top:12px">
           <label class="muted" style="font-size:12px">评估方法
             <select id="effectiveness-method" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px">
               ${(em.options || []).map((o) => `<option value="${esc(o.code)}" ${o.code === em.code ? "selected" : ""} ${o.available === false ? "disabled" : ""} title="${esc(o.description || "")}">${esc(o.label)}${o.available === false ? "（数据不足）" : ""}</option>`).join("")}
             </select>
           </label>
           <label class="muted" style="font-size:12px">选择依据
             <input id="effectiveness-method-reason" type="text" value="${esc(em.rationale || em.recommendationReason || "")}" style="display:block;height:34px;width:320px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px">
           </label>
           <button class="btn btn-primary btn-sm" data-action="save-effectiveness-method" data-id="${esc(r.id)}">确认并保存</button>
         </div>
         <div class="hint" style="margin-top:8px">回归分析至少需要 ${em.minimumRegressionObservations || 6} 个不同估值日，当前 ${em.observationCount || 0} 期。修改方法后请重新运行测试。</div>`
      : `<div class="hint" style="margin-top:10px">当前为只读角色，不能修改评估方法。</div>`;

    const methodPanel = `<div class="card mt-16">
      <div class="card-head"><h2>有效性评估方法</h2><span class="sub">${methodConfirmed ? "已人工确认" : "系统建议 · 待确认"}</span></div>
      <div class="card-body">
        <div class="hint">系统推荐：<b>${esc(em.recommendedLabel || "美元抵销法")}</b>。${esc(em.recommendationReason || "")}</div>
        <div class="hint">当前使用：<b>${esc(em.label || "美元抵销法")}</b>${emMetrics.available === false ? "（数据不足，无法按该方法计算）" : ""}。${esc(em.rationale || "")}</div>
        ${methodMetricNotes ? `<div class="hint">${esc(methodMetricNotes)}</div>` : ""}
        ${methodControls}
      </div>
    </div>`;

    return `
    <div class="verdict ${terminated ? "" : warn ? "warn" : ""}">
      <div>
        <div class="v-main">${verdictText}</div>
        <div class="v-sub">${verdictSub}</div>
      </div>
      <div style="margin-left:auto">${terminated || awaiting || !canWrite() ? "" : `<button class="btn btn-ghost btn-sm" data-action="run-test" data-id="${r.id}">${ICON.refresh}运行测试</button>`}</div>
    </div>

    <div class="grid-half mt-16">
      <div class="card">
        <div class="card-head"><h2>准则三条件</h2><span class="sub">CAS 24 第十六条</span></div>
        <div class="card-body"><div class="cond-list">${condHtml || "静态样例未提供本期检查明细"}</div><div class="sub">${(a?.notes||[]).map(esc).join("。")}</div></div>
      </div>
      <div class="card">
        <div class="card-head"><h2>定量测算</h2><span class="sub">${esc(em.label || "美元抵销法")}</span></div>
        <div class="card-body" style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
          <div class="stat-mini"><div class="k">套期工具变动</div><div class="v">${r.valuation.instrumentFV >= 0 ? "+" : "−"}${fmt0(Math.abs(r.valuation.instrumentFV))}</div><div class="n">期末重估</div></div>
          <div class="stat-mini"><div class="k">被套期项目变动</div><div class="v">${r.valuation.hedgedPV >= 0 ? "+" : "−"}${fmt0(Math.abs(r.valuation.hedgedPV))}</div><div class="n">预计现金流现值</div></div>
          <div class="stat-mini"><div class="k">抵销比率</div><div class="v">${pct(r.valuation.offset)}</div><div class="n">较小绝对值 ÷ 较大绝对值</div></div>
          <div class="stat-mini"><div class="k">无效部分</div><div class="v">${fmt0(r.valuation.ineffective)}</div><div class="n">计入当期损益</div></div>
          <div class="hint" style="grid-column:1/-1">估值模型：${esc(r.valuation.modelLabel || "上游未提供")}${r.valuation.model ? `（${esc(r.valuation.model)}，上游 Derivative 传入）` : ""}</div>
        </div>
      </div>
    </div>

    ${methodPanel}

    ${bridge ? `<div class="card mt-16">
      <div class="card-head"><h2>期现损益桥</h2><span class="sub">套期工具 ↔ 被套期项目 · ${esc(bridge.equation)}</span></div>
      <div class="card-body">
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          ${bridge.components.map((c) => `<div style="flex:1;min-width:155px;border:1px solid var(--line-soft);border-radius:10px;padding:10px">
            <div class="label" style="font-size:11px;color:var(--muted)">${esc(c.label)}</div>
            <div style="font-size:18px;font-weight:600;font-variant-numeric:tabular-nums">${signed(c.amount)}</div>
            <div class="hint">${esc(c.treatment)}</div>
          </div>`).join("")}
        </div>
        <div class="hint" style="margin-top:10px">${esc(bridge.note)}</div>
        <div class="hint" style="margin-top:4px">${bridge.reconciled ? "勾稽通过：期现变动与会计处理金额一致。" : "勾稽不一致：请检查估值和计量口径。"}</div>
      </div>
    </div>` : ""}

    ${timing ? `<div class="card mt-16">
      <div class="card-head"><h2>指定时点</h2><span class="sub">${timing.status === "late" ? "时点不合规" : timing.status === "warning" ? "需核对" : "检查通过"}</span></div>
      <div class="card-body">
        <div class="hint">指定日 ${esc(timing.designatedOn || "—")} · 套期工具开始日 ${esc(timing.instrumentStart || "—")} · 最早估值日 ${esc(timing.earliestValuation || "—")} · 最早测试日 ${esc(timing.earliestTest || "—")}</div>
        <div class="cond-list" style="margin-top:10px">
          ${(timing.blockers || []).map((x) => `<div class="cond bad"><span class="ico">${ICON.alert}</span><div><div class="t">时点不合规</div><div class="d">${esc(x)}</div></div></div>`).join("")}
          ${(timing.warnings || []).map((x) => `<div class="cond warn"><span class="ico">${ICON.alert}</span><div><div class="t">时点需核对</div><div class="d">${esc(x)}</div></div></div>`).join("")}
        </div>
        ${timing.status === "ok" ? `<div class="hint" style="margin-top:8px">指定日不晚于套期工具开始日。</div>` : ""}
      </div>
    </div>` : ""}

    ${
      r.diagnosis && r.diagnosis.causes.length
        ? `<div class="card mt-16">
             <div class="card-head"><h2>异常诊断</h2><span class="sub">${r.diagnosis.summary.high} 项高优先级</span></div>
             <div class="card-body"><div class="cond-list">
               ${r.diagnosis.causes.map((c) => `
                 <div class="cond ${c.severity === "high" ? "bad" : "warn"}">
                   <span class="ico">${ICON.alert}</span>
                   <div><div class="t">${c.label}</div><div class="d">${c.detail} · 建议：${c.action}</div></div>
                   ${diagActions(r, c)}
                 </div>`).join("")}
             </div></div>
           </div>`
        : ""
    }

    <div class="card mt-16">
      <div class="card-head"><h2>无效原因分析</h2><span class="sub">${ineffHasWarning ? "本期无效部分超过监控线" : "结构化原因与处理建议"}</span></div>
      <div class="card-body">
        <div style="display:flex;flex-wrap:wrap;gap:8px 14px">
          ${INEFFECTIVE_CAUSES.map(([code, label]) => `<label style="white-space:nowrap;font-size:12px"><input type="checkbox" class="ineff-cause" value="${code}" ${(ineff.causeCodes || []).includes(code) ? "checked" : ""} ${canEditAnalysis ? "" : "disabled"}> ${label}</label>`).join("")}
        </div>
        <label style="display:block;margin-top:10px;font-size:12px">分析说明<textarea id="ineffective-note" rows="2" style="display:block;width:100%;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:6px 8px" ${canEditAnalysis ? "" : "readonly"}>${esc(ineff.note || "")}</textarea></label>
        <div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin-top:8px">
          <label class="muted" style="font-size:12px">处理建议<select id="ineffective-decision" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px" ${canEditAnalysis ? "" : "disabled"}>${INEFFECTIVE_DECISIONS.map(([value, label]) => `<option value="${value}" ${ineff.decision === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
          <label class="muted" style="font-size:12px">证据说明<input id="ineffective-evidence" type="text" value="${esc(ineff.evidence || "")}" placeholder="例如：附件中的套期有效性分析表" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px;width:260px" ${canEditAnalysis ? "" : "disabled"}></label>
          ${canEditAnalysis ? `<button class="btn btn-primary btn-sm" data-action="save-ineffective-analysis" data-id="${r.id}">保存原因分析</button>` : ""}
        </div>
        <div class="hint" style="margin-top:8px">${ineff.updatedAt ? `最近由 ${esc(ineff.updatedBy || "")} 于 ${esc(ineff.updatedAt)} 保存` : "尚未记录；请选择原因、填写分析说明，并注明证据所在附件。"}</div>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>测试历史</h2><span class="sub">按资产负债表日持续评估</span></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>测试日</th><th>方法</th><th class="num">抵销比率</th><th class="num">R²</th><th>结论</th></tr></thead>
          <tbody>${history}</tbody>
        </table>
      </div>
    </div>`;
  }

  function accountingTab(r) {
    const computed = entriesFor(r);
    const entries = Array.isArray(r.entries) ? r.entries : computed.entries;
    const meta = r.entriesMeta || { status: "preview", label: "试算", version: 0, persisted: false };
    const isFV = r.type === "fair_value";

    const rows = entries
      .map((e) =>
        e.lines
          .map(
            (l, i) => `
        <tr class="no-hover">
          ${i === 0 ? `<td rowspan="${e.lines.length}" class="muted" style="font-size:11px">${e.no}</td><td rowspan="${e.lines.length}">${e.summary}</td>` : ""}
          <td class="acct">${l.account}</td>
          <td class="debit">${l.debit ? fmt(l.debit) : ""}</td>
          <td class="credit">${l.credit ? fmt(l.credit) : ""}</td>
        </tr>`
          )
          .join("")
      )
      .join("");

    const debit = entries.reduce((s, e) => s + e.lines.reduce((x, l) => x + l.debit, 0), 0);
    const credit = entries.reduce((s, e) => s + e.lines.reduce((x, l) => x + l.credit, 0), 0);

    const stats = isFV
      ? [
          ["套期工具变动", fmt0(r.valuation.instrumentFV), "计入当期损益"],
          ["被套期项目变动", fmt0(Math.abs(r.valuation.hedgedPV)), "调整存货账面价值"],
          ["无效部分", fmt0(r.valuation.ineffective), "当期损益"],
          ["账面调整累计", fmt0(Math.abs(r.valuation.hedgedPV)), "销售时结转成本"],
        ]
      : [
          ["有效部分（储备）", fmt0(r.valuation.effective), "计入其他综合收益"],
          ["无效部分", fmt0(r.valuation.ineffective), "计入当期损益"],
          ["工具变动", fmt0(r.valuation.instrumentFV), "带符号金额"],
          ["储备余额", fmt0(r.valuation.reserve), "累计"],
        ];

    const v = r.valuation;
    const basis = r.assessment?.basis ?? v.instrumentFV;
    const low = Math.min(Math.abs(basis),Math.abs(v.hedgedPV));
    const high = Math.max(Math.abs(basis),Math.abs(v.hedgedPV));
    const reasoning = (r.assessment?.measurementNotes || []).map(esc).join("。");
    const formula = `<div class="formula">
        ${isFV
          ? `无效部分 = 工具变动与项目变动的带符号合计 = <span class="res">${fmt(v.ineffective)}</span>`
          : `指定部分变动 ${fmt(basis)}，项目现值变动 ${fmt(v.hedgedPV)}<br>
             递延有效部分 <span class="res">${fmt(v.effective)}</span>，无效部分 <span class="res">${fmt(v.ineffective)}</span>`}
        <br>抵销比率按两项变动的绝对值计算，${high ? fmt(low)+" ÷ "+fmt(high) : "本期无可比变动"}　
        <span class="res">${high ? (v.offset*100).toFixed(2)+"%" : "—"}</span>
        ${reasoning ? "<br>"+reasoning : ""}
      </div>`;

    return `
    <div class="grid-4">
      ${stats
        .map(
          (s) => `<div class="card stat-mini"><div class="k">${s[0]}</div><div class="v">${s[1]}</div><div class="n">${s[2]}</div></div>`
        )
        .join("")}
    </div>

    <div class="card mt-16">
      <div class="card-head">
        <h2>期末分录 · ${DB.meta.asOf}</h2>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <span class="sub" style="align-self:center">${meta.label}${meta.version ? " v" + meta.version : ""} · 借贷合计 ${fmt(debit)} / ${fmt(credit)}</span>
          ${
            state.online && canWrite() && (meta.status === "preview" || meta.status === "draft")
              ? `<button class="btn btn-ghost btn-sm" data-action="revalue" data-id="${r.id}">按市场数据重估</button>`
              : ""
          }
          ${
            state.online && canApprove() && meta.status === "draft"
              ? `<button class="btn btn-primary btn-sm" data-action="review-entries" data-id="${r.id}">复核凭证</button>`
              : ""
          }
          ${
            state.online && canWrite() && r.status !== "pending" && r.status !== "terminated" && meta.status !== "reviewed" && meta.status !== "posted"
              ? `<button class="btn btn-ghost btn-sm" data-action="generate-entries" data-id="${r.id}">${meta.status === "preview" ? "生成凭证" : "重算凭证"}</button>`
              : ""
          }
          ${
            state.online && (meta.status === "reviewed" || meta.status === "posted")
              ? `<button class="btn btn-ghost btn-sm" data-action="export-entries" data-id="${r.id}">导出凭证</button>`
              : ""
          }
          ${
            state.online && r.reserveRoll
              ? `<button class="btn btn-ghost btn-sm" data-action="export-reserve" data-id="${r.id}">导出台账</button>`
              : ""
          }
        </div>
      </div>
      <div class="table-wrap">
        <table class="table entry-table">
          <thead><tr><th style="width:64px">凭证</th><th>摘要</th><th>科目</th><th class="debit">借方</th><th class="credit">贷方</th></tr></thead>
          <tbody>${rows || '<tr class="no-hover"><td colspan="5" class="muted">该关系暂无分录；完成有效性测试后生成凭证。</td></tr>'}</tbody>
        </table>
      </div>
    </div>

    ${
      r.reserveRoll
        ? `<div class="card mt-16">
             <div class="card-head"><h2>储备滚动</h2><span class="sub">${r.reserveRoll.period} · 期初 + 本期 − 结转 = 期末</span>
               ${canWrite() && Math.abs(r.reserveRoll.closing) > 0 ? `<button class="btn btn-ghost btn-sm" data-action="reclassify-reserve" data-id="${r.id}">结转储备</button>` : ""}
             </div>
             <div class="card-body" style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px">
               <div class="stat-mini"><div class="k">期初余额</div><div class="v">${fmt0(r.reserveRoll.opening)}</div><div class="n">上期结转</div></div>
               <div class="stat-mini"><div class="k">本期增加</div><div class="v">${fmt0(r.reserveRoll.additions)}</div><div class="n">有效部分</div></div>
               <div class="stat-mini"><div class="k">本期结转</div><div class="v">${fmt0(r.reserveRoll.reclassified)}</div><div class="n">转入损益或存货</div></div>
               <div class="stat-mini"><div class="k">期末余额</div><div class="v">${fmt0(r.reserveRoll.closing)}</div><div class="n">应与账面一致</div></div>
             </div>
           </div>`
        : ""
    }

    ${
      r.type === "fair_value"
        ? `<div class="card mt-16">
             <div class="card-head">
               <h2>摊销计划</h2>
               <span class="sub">${r.amortization && r.amortization.length ? r.amortization.length + " 期，已入账 " + r.amortization.filter((x) => x.booked).length + " 期" : "未建立"}</span>
             </div>
             <div class="card-body">
               ${
                 r.amortization && r.amortization.length
                   ? `<div class="table-wrap"><table class="table">
                        <thead><tr><th>期次</th><th>期间</th><th class="num">期初</th><th class="num">利息</th><th class="num">摊销</th><th class="num">期末</th><th>状态</th></tr></thead>
                        <tbody>${r.amortization.map((a) => `
                          <tr class="no-hover">
                            <td>${a.seq}</td><td>${a.period}</td>
                            <td class="num">${fmt0(a.opening)}</td><td class="num">${fmt0(a.interest)}</td>
                            <td class="num">${fmt0(a.amortization)}</td><td class="num">${fmt0(a.closing)}</td>
                            <td>${a.booked ? '<span class="check-ok">已入账</span>' : '<span class="muted">未入账</span>'}</td>
                          </tr>`).join("")}</tbody>
                      </table></div>`
                   : r.hedged.account && r.hedged.account.indexOf("存货") >= 0
                     ? `<div class="hint">存货类被套期项目不适用摊销，销售时直接结转成本。</div>`
                     : `<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
                          <button class="btn btn-ghost btn-sm" data-action="open-amortization" data-id="${r.id}">建立摊销计划</button>
                          <span class="hint">仅适用于按摊余成本计量的被套期项目；计划建立后随凭证逐期入账。</span>
                        </div>`
               }
             </div>
           </div>`
        : ""
    }

    <div class="card mt-16">
      <div class="card-head"><h2>计算底稿</h2><span class="sub">每个数字可回溯到估值与测试</span></div>
      <div class="card-body">${formula}</div>
    </div>`;
  }

  function diagActions(r, c) {
    if (!state.online) return "";
    const buttons = [];
    const add = (action, label) => buttons.push(
      `<button class="btn btn-ghost btn-sm" data-action="${action}" data-id="${r.id}">${label}</button>`
    );
    if (c.code === "ratio" || c.code === "offset" || c.code === "ineffective") {
      if (canApprove()) add("rebalance", "去再平衡");
      if (canApprove() && c.code !== "ratio") add("terminate", "去终止");
    } else if (c.code === "expired" || c.code === "expiry" || c.code === "credit") {
      if (canApprove()) add("terminate", "去终止");
    } else if (c.code === "document") {
      if (canApprove()) add("review-document", "复核文档");
    } else if (c.code === "test") {
      if (canWrite()) add("run-test", "运行测试");
    } else if (c.code === "market") {
      if (canWrite()) add("refresh-market", "刷新行情");
    }
    if (!buttons.length) return "";
    return `<div style="margin-left:auto;display:flex;gap:6px;flex-shrink:0">${buttons.join("")}</div>`;
  }

  function docsTab(r) {
    const logs = state.logs.filter((l) => l.target === r.id);
    const tl = logs.length
      ? logs
          .map(
            (l) => `
        <div class="tl-item"><div class="t">${l.action}</div><div class="m">${l.time} · ${l.user}</div><div class="d">${l.detail}</div></div>`
          )
          .join("")
      : '<div class="muted" style="font-size:12px">暂无轨迹记录；生成文档或审批后显示。</div>';

    const finalMemo = (r.attachments || []).find((a) => a.category === "memo" && a.isFinal);
    return `
    <div style="display:flex;justify-content:flex-end;margin-bottom:8px">
      <button class="btn btn-ghost btn-sm" data-action="export-memo" data-id="${r.id}">导出系统草稿 Word</button>
    </div>
    ${
      finalMemo
        ? `<div class="card" style="margin-bottom:12px">
             <div class="card-head"><h2>最终版备忘录</h2><span class="sub">已上传签字版，优先展示</span></div>
             <div class="card-body" style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
               <span class="strong">${finalMemo.filename}</span>
               <span class="muted">v${finalMemo.version} · ${finalMemo.uploadedBy} · ${Math.round(finalMemo.size / 1024)} KB</span>
               <button class="btn btn-ghost btn-sm" style="margin-left:auto" data-action="download-attachment" data-id="${finalMemo.id}" data-filename="${finalMemo.filename}">下载签字版</button>
             </div>
           </div>`
        : `<div class="check warn" style="margin-bottom:12px"><span class="dot">${ICON.alert}</span><div><div class="t">尚未上传签字版备忘录</div><div class="d">当前展示的是系统生成草稿，正式归档前请上传签字版并设为最终版。</div></div></div>`
    }
    <div class="grid-2">
      <div>${memoHTML(r)}</div>
      <div class="card" style="align-self:start">
        <div class="card-head"><h2>审计轨迹</h2><span class="sub">版本 v${r.memory ? r.memory.stats.version : 1} · 测试 ${r.memory ? r.memory.stats.tests : 0} · 审批 ${r.memory ? r.memory.stats.approvals : 0}</span></div>
        <div class="card-body"><div class="timeline">${tl}</div></div>
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>附件</h2><span class="sub">${(r.attachments || []).length} 个</span></div>
      <div class="card-body">
        ${canWrite() ? `
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <select id="att-category" style="height:30px;border:1px solid var(--line);border-radius:8px;padding:0 8px;font-size:12px">
            <option value="memo">指定备忘录</option>
            <option value="contract">合同</option>
            <option value="valuation">估值单</option>
            <option value="other" selected>其他</option>
          </select>
          <label class="hint" style="display:flex;align-items:center;gap:4px"><input id="att-final" type="checkbox"> 设为最终版</label>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer">上传附件<input id="att-file" data-id="${r.id}" type="file" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx" hidden></label>
        </div>` : ""}
        <div class="hint" style="margin-top:8px">支持 PDF、图片、Word、Excel，单个不超过 5 MB；同一分类自动累加版本。</div>
        <div style="margin-top:10px">
          ${(r.attachments || []).map((a) => `
            <div style="display:flex;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid var(--line-soft)">
              <span class="strong">${a.filename}</span>
              <span class="muted">${a.categoryLabel || "其他"} · v${a.version || 1} · ${Math.round(a.size / 1024)} KB · ${a.uploadedBy}</span>
              ${a.isFinal ? '<span class="check-ok">最终版</span>' : ""}
              <button class="btn btn-ghost btn-sm" style="margin-left:auto" data-action="download-attachment" data-id="${a.id}" data-filename="${a.filename}">下载</button>
              ${canWrite() && !a.isFinal ? `<button class="btn btn-ghost btn-sm" data-action="set-final-attachment" data-id="${a.id}">设为最终版</button>` : ""}
            </div>`).join("") || '<div class="muted" style="font-size:12px">暂无附件；在文档与轨迹上传合同或估值单。</div>'}
        </div>
      </div>
    </div>`;
  }

  function lineageTab(r) {
    if (!state.online) {
      return `<div class="check warn"><span class="dot">${ICON.alert}</span><div><div class="t">血缘与审计包需要在线模式</div><div class="d">请连接后端后查看数字来源、上游包和审计链。</div></div></div>`;
    }
    if (state.lineageFor !== r.id) {
      if (state.lineageError) {
        return `<div class="check warn"><span class="dot">${ICON.alert}</span><div><div class="t">血缘加载失败</div><div class="d">${esc(state.lineageError)}</div><button class="btn btn-ghost btn-sm" style="margin-top:8px" data-action="tab" data-tab="lineage">重试</button></div></div>`;
      }
      if (!state.lineageLoading) {
        state.lineageLoading = true;
        state.lineageError = null;
        const rid = r.id;
        window.HAAApi.get(`/api/relations/${rid}/lineage`)
          .then((data) => {
            if (state.relId === rid) {
              state.lineage = data;
              state.lineageFor = rid;
            }
          })
          .catch((err) => { state.lineageError = err.message || "接口失败"; })
          .finally(() => { state.lineageLoading = false; render(); });
      }
      return `<div class="card"><div class="card-body"><div class="t">正在读取数字血缘…</div><div class="muted" style="margin-top:6px">关系、上游原始包、估值、测试、凭证、储备和审计链。</div></div></div>`;
    }

    const d = state.lineage;
    const bundles = d.upstreamBundles || [];
    const integrity = d.auditIntegrity || {};
    const val = (d.relation && d.relation.valuation) || {};
    const tests = (d.relation && d.relation.tests) || [];
    const entries = (d.relation && d.relation.entries) || [];
    const reserve = (d.relation && d.relation.reserveRoll) || {};
    const audits = d.audit || [];
    const emptyBundleMessage = d.bundleLink
      ? "这条关系有上游链路编号，但上游原始包未存档；请检查导入流程或重新导入。"
      : "暂无上游原始包；这条关系是手工创建，或尚未导入上游数据包。";
    const bundleRows = bundles.map((b) => `
      <tr class="no-hover">
        <td>${esc(b.bundleType)}</td>
        <td class="mono" style="font-size:11px">${esc(b.bundleId)}</td>
        <td>${esc(b.producer || "—")}</td>
        <td>${b.status === "imported" ? '<span class="pill green">已入库</span>' : `<span class="pill amber">${esc(b.status)}</span>`}</td>
        <td class="mono" style="font-size:10px">${esc((b.sha256 || "").slice(0, 16))}…</td>
      </tr>`).join("") || `<tr class="no-hover"><td colspan="5" class="muted">${esc(emptyBundleMessage)}</td></tr>`;

    const auditRows = audits.slice(-20).reverse().map((a) => `
      <div class="tl-item">
        <div class="t">${esc(a.action)}</div>
        <div class="m">${esc(a.createdAt)} · ${esc(a.actor)}</div>
        <div class="d">${esc(a.detail)}</div>
      </div>`).join("") || '<div class="muted">暂无关系审计记录</div>';

    return `
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
      <span class="pill ${integrity.ok ? "green" : "red"}">审计链 ${integrity.ok ? "完整" : "断裂"}</span>
      <span class="muted" style="font-size:11px">检查 ${integrity.checked || 0} / ${integrity.total || 0} 条</span>
      <span class="muted" style="font-size:11px">包哈希 ${esc((d.packageHash || "").slice(0, 16))}…</span>
      <button class="btn btn-ghost btn-sm" style="margin-left:auto" data-action="export-lineage-zip" data-id="${esc(r.id)}">导出审计包 ZIP</button>
      <button class="btn btn-primary btn-sm" data-action="export-lineage" data-id="${esc(r.id)}">导出审计包 JSON</button>
    </div>

    <div class="grid-4">
      <div class="card kpi"><div class="label">上游包</div><div class="value">${bundles.length}<small>个</small></div><div class="foot"><span>${bundles.length ? "原始 JSON 已存档" : "上游原始包未存档"}</span></div></div>
      <div class="card kpi"><div class="label">估值</div><div class="value">¥ ${fmt0(val.instrumentFV || 0)}</div><div class="foot"><span>工具变动 · 项目 ¥ ${fmt0(val.hedgedPV || 0)}</span></div></div>
      <div class="card kpi"><div class="label">测试</div><div class="value">${tests.length}<small>次</small></div><div class="foot"><span>${tests[0] ? "最近抵销 " + pct(tests[0].offset) : "尚未测试"}</span></div></div>
      <div class="card kpi"><div class="label">凭证 / 储备</div><div class="value">${entries.length}<small>张</small></div><div class="foot"><span>期末储备 ¥ ${fmt0(reserve.closing || 0)}</span></div></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>数字链路</h2><span class="sub">从上游包到凭证和储备</span></div>
      <div class="card-body" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:12px">
        <span class="pill blue">A/B 原始包</span><span>→</span>
        <span class="pill blue">关系</span><span>→</span>
        <span class="pill blue">估值</span><span>→</span>
        <span class="pill blue">有效性测试</span><span>→</span>
        <span class="pill blue">凭证</span><span>→</span>
        <span class="pill blue">储备</span><span>→</span>
        <span class="pill blue">披露/关账</span>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>上游原始包</h2><span class="sub">这里能追踪“收到的到底是什么”</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>包</th><th>bundle_id</th><th>生产者</th><th>状态</th><th>SHA-256</th></tr></thead>
        <tbody>${bundleRows}</tbody>
      </table></div>
    </div>

    <div class="grid-2 mt-16">
      <div class="card">
        <div class="card-head"><h2>链路编号</h2></div>
        <div class="card-body" style="font-size:12px;line-height:1.8">
          ${d.bundleLink ? `
            <div><span class="muted">task_id</span>　<b>${esc(d.bundleLink.task_id)}</b></div>
            <div><span class="muted">generation_id</span>　<b>${esc(d.bundleLink.generation_id)}</b></div>
            <div><span class="muted">case_bundle_id</span>　<b>${esc(d.bundleLink.case_bundle_id)}</b></div>
            <div><span class="muted">derivatives_bundle_id</span>　<b>${esc(d.bundleLink.derivatives_bundle_id)}</b></div>
            <div><span class="muted">report_bundle_id</span>　<b>${esc(d.bundleLink.report_bundle_id || "—")}</b></div>
          ` : '<div class="muted">这条关系没有上游链路编号，可能是手工创建的关系。</div>'}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2>审计链</h2><span class="sub">${audits.length} 条关系记录</span></div>
        <div class="card-body"><div class="timeline">${auditRows}</div></div>
      </div>
    </div>`;
  }

  function memoHTML(r) {
    const pending = r.docStatus !== "已复核";
    return `
    <div class="memo">
      <div class="memo-head">
        <h2>套期关系指定备忘录 <span class="pill gray plain" style="font-size:10px;vertical-align:middle">系统草稿</span></h2>
        <div class="sub">${r.id} · ${r.typeLabel} · 编制日 ${r.designatedAt}</div>
      </div>
      <h3>一、交易背景与风险管理目标</h3>
      <p>${r.objective}</p>
      <p>${r.strategy}</p>
      <h3>二、被套期项目</h3>
      <p>${r.hedged.desc}，单据编号 ${r.hedged.ref}，金额 ${r.hedged.amountLabel}，预计到期日 ${r.hedged.period}。项目性质为${r.hedged.kind}，符合 CAS 24 第九条规定的被套期项目条件。</p>
      <h3>三、套期工具</h3>
      <p>${r.instrument.desc}，合约编号 ${r.instrument.ref}，名义金额 ${r.instrument.notionalLabel}，价格条款 ${r.instrument.rate}，存续期间 ${r.instrument.start} 至 ${r.instrument.end}，对手方 ${r.instrument.counterparty}。</p>
      <h3>四、被套期风险</h3>
      <p>指定套期的风险为${r.risk}（${r.pair}），该风险成分能够单独识别并可靠计量。</p>
      <h3>五、套期类型判断</h3>
      <p>本关系按${r.typeLabel}处理。${r.type === "fair_value" ? "被套期项目因特定风险形成的公允价值变动计入当期损益，同时调整账面价值。" : "套期工具利得或损失的有效部分计入其他综合收益，无效部分计入当期损益。"}</p>
      <h3>六、有效性评估方法</h3>
      <p>采用${r.method}。预期无效部分主要来源：${r.ineffectiveReason}</p>
      <h3>七、套期比率的确定</h3>
      <p>${r.ratioBasis}</p>
      <h3>八、生效、终止与复核</h3>
      <p>本关系自 ${r.designatedAt} 起生效。当风险管理目标变化、工具到期或不再满足有效性要求时终止；比率失衡时先评估再平衡。</p>
      <p class="noindent" style="margin-top:14px;font-size:12px;color:var(--muted)">编制：陈可　　复核：王敏　　文档状态：${r.docStatus}</p>
      ${pending ? '<div class="stamp">待复核 · 模型生成段落需人工确认</div>' : '<div class="stamp" style="color:var(--green);background:var(--green-soft);border-color:#abefc6">已复核 · 双人签批</div>'}
    </div>`;
  }

  function openCustomScenario() {
    const current = (state.view === "group-scenarios" ? state.groupScenario : state.scenario) || {};
    const spec = current.scenario || {};
    const fx = Number(spec.fx || 0) * 100;
    const commodity = Number(spec.commodity || 0) * 100;
    const rate = Number(spec.rateBps || 0);
    openFormModal("自定义情景", "输入冲击幅度，系统按当前市场曲线重算；不会写入账面", `
      <label class="modal-field">外币冲击（%）<input id="custom-fx" type="number" step="0.01" value="${fx}"></label>
      <label class="modal-field">商品冲击（%）<input id="custom-commodity" type="number" step="0.01" value="${commodity}"></label>
      <label class="modal-field">利率冲击（bp）<input id="custom-rate" type="number" step="1" value="${rate}"></label>
      <div class="hint">例如外币 -3%、商品 +7%、利率 -25bp，表示对应的冲击方向；0 表示不变。</div>
    `, "运行自定义情景", function (button) {
      const payload = {
        fx: Number($("#custom-fx").value) / 100,
        commodity: Number($("#custom-commodity").value) / 100,
        rateBps: Number($("#custom-rate").value),
      };
      const endpoint = state.view === "group-scenarios" ? "/api/scenarios/group" : "/api/scenarios";
      button.disabled = true;
      window.HAAApi.post(endpoint, payload)
        .then((data) => {
          if (state.view === "group-scenarios") state.groupScenario = data;
          else state.scenario = data;
          closeModal(); render(); toast("已按自定义情景重算");
        })
        .catch((err) => { button.disabled = false; toast(err.message); });
    });
  }

  function renderGroupScenarios() {
    if (!state.online) return `<div class="page-head"><div><h1>集团情景</h1><p>需要在线连接后按行情重算。</p></div></div>`;
    if (!state.groupScenario && !state.groupScenarioLoading) {
      state.groupScenarioLoading = true;
      state.groupScenarioError = null;
      window.HAAApi.post("/api/scenarios/group", { code: "stress" })
        .then((data) => { state.groupScenario = data; })
        .catch((err) => { state.groupScenarioError = err.message || "集团情景计算失败"; })
        .finally(() => { state.groupScenarioLoading = false; render(); });
      return `<div class="page-head"><div><h1>集团情景</h1><p>正在运行集团组合压力情景…</p></div></div>`;
    }
    const defs = DB.scenarios || [];
    const buttons = defs.map((d) => `<button class="btn ${state.groupScenario && state.groupScenario.scenario.code === d.code ? "btn-primary" : "btn-ghost"} btn-sm" data-action="run-group-scenario" data-code="${d.code}">${d.label}</button>`).join("")
      + `<button class="btn ${state.groupScenario && state.groupScenario.scenario.code === "custom" ? "btn-primary" : "btn-ghost"} btn-sm" data-action="custom-scenario">自定义情景</button>`;
    if (state.groupScenarioError) return `<div class="page-head"><div><h1>集团情景</h1><p>${esc(state.groupScenarioError)}</p></div></div>`;
    const r = state.groupScenario;
    if (!r) return "";
    return `
    <div class="page-head">
      <div><h1>集团情景</h1><p>${esc(r.scenario.label)} · ${esc(r.scenario.description)} · ${esc(r.period)}</p></div>
      <div class="actions"><button class="btn btn-ghost" data-action="export-group-scenario-xlsx">${ICON.down}情景结果 Excel</button><button class="btn btn-ghost" data-action="export-group-scenario-docx">${ICON.down}情景结果 Word</button><button class="btn btn-ghost" data-action="export-alert-xlsx">${ICON.down}预警报表 Excel</button><button class="btn btn-ghost" data-action="export-alert-docx">${ICON.down}预警报表 Word</button></div>
    </div>
    <div class="card mb-16"><div class="card-body" style="display:flex;gap:8px;flex-wrap:wrap">${buttons}</div></div>
    <div class="grid-4">
      <div class="card kpi"><div class="label">合并净储备 · 基准</div><div class="value">¥ ${fmt0(r.base.netReserve)}</div></div>
      <div class="card kpi"><div class="label">合并净储备 · 情景</div><div class="value">¥ ${fmt0(r.scenarioTotals.netReserve)}</div><div class="foot"><span>变动 ${fmt0(r.delta.netReserve)}</span></div></div>
      <div class="card kpi"><div class="label">集团净敞口 · 基准</div><div class="value">¥ ${fmt0(r.base.exposure)}</div></div>
      <div class="card kpi"><div class="label">集团净敞口 · 情景</div><div class="value">¥ ${fmt0(r.scenarioTotals.exposure)}</div><div class="foot"><span>变动 ${fmt0(r.delta.exposure)}</span></div></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>按主体汇总</h2><span class="sub">${r.entities.length} 个主体 · 跳过 ${r.skipped} 条关系</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>主体</th><th>币种</th><th class="num">基准储备</th><th class="num">情景储备</th><th class="num">储备变动</th><th class="num">情景无效部分</th></tr></thead>
        <tbody>${r.entities.map((e) => `
          <tr class="no-hover">
            <td class="strong">${esc(e.name)}</td><td>${esc(e.currency || "CNY")}</td>
            <td class="num">${fmt0(e.baseReserve)}</td><td class="num">${fmt0(e.scenarioReserve)}</td>
            <td class="num">${fmt0(e.reserveDelta)}</td><td class="num">${fmt0(e.scenarioIneffective)}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="6" class="muted">暂无主体数据</td></tr>'}</tbody>
      </table></div>
      <div class="card-body muted" style="font-size:12px">${esc(r.note)}</div>
    </div>
    ${(r.alerts || []).length ? `<div class="card mt-16">
      <div class="card-head"><h2>情景压力预警</h2><span class="sub">${r.alerts.length} 条</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>预警</th><th>说明</th><th class="num">阈值</th><th>处理状态</th></tr></thead>
        <tbody>${r.alerts.map((a) => `
          <tr class="no-hover"><td>${esc(a.title)}</td><td class="muted">${esc(a.detail)}</td><td class="num">${fmt0(a.threshold)}</td>
          <td>${a.status === "ack" ? '<span class="pill green">已确认</span>' : a.status === "ignored" ? '<span class="pill gray">已忽略</span>' : `<button class="btn btn-ghost btn-sm" data-action="ack-scenario-alert" data-id="${a.id}">确认</button><button class="btn btn-ghost btn-sm" data-action="ignore-scenario-alert" data-id="${a.id}">忽略</button>`}</td></tr>`).join("")}</tbody>
      </table></div>
    </div>` : ""}`;
  }

  function renderScenarios() {
    if (!state.online) return `<div class="page-head"><div><h1>情景分析</h1><p>需要在线连接后按行情重算。</p></div></div>`;
    if (!state.scenario && !state.scenarioLoading) {
      state.scenarioLoading = true;
      state.scenarioError = null;
      window.HAAApi.post("/api/scenarios", { code: "stress" })
        .then((data) => { state.scenario = data; })
        .catch((err) => { state.scenarioError = err.message || "情景计算失败"; })
        .finally(() => { state.scenarioLoading = false; render(); });
      return `<div class="page-head"><div><h1>情景分析</h1><p>正在运行组合压力情景…</p></div></div><div class="card"><div class="card-body">按外币 +5%、商品 -10%、利率 +100bp 重算。</div></div>`;
    }
    const defs = DB.scenarios || [];
    const buttons = defs.map((d) => `<button class="btn ${state.scenario && state.scenario.scenario.code === d.code ? "btn-primary" : "btn-ghost"} btn-sm" data-action="run-scenario" data-code="${d.code}">${d.label}</button>`).join("")
      + `<button class="btn ${state.scenario && state.scenario.scenario.code === "custom" ? "btn-primary" : "btn-ghost"} btn-sm" data-action="custom-scenario">自定义情景</button>`;
    if (state.scenarioError) return `<div class="page-head"><div><h1>情景分析</h1><p>${esc(state.scenarioError)}</p></div></div>`;
    const r = state.scenario;
    if (!r) return "";
    const rows = r.rows.map((x) => x.error
      ? `<tr class="no-hover"><td class="mono" style="font-size:11px">${x.relationId}</td><td colspan="7" class="muted">跳过：${esc(x.error)}</td></tr>`
      : `<tr class="no-hover">
          <td class="mono" style="font-size:11px">${x.relationId}</td>
          <td>${x.name}</td>
          <td class="num">${fmt0(x.baseReserve)}</td><td class="num">${fmt0(x.scenarioReserve)}</td>
          <td class="num ${x.reserveDelta >= 0 ? "up" : "down"}">${x.reserveDelta >= 0 ? "+" : ""}${fmt0(x.reserveDelta)}</td>
          <td class="num">${fmt0(x.baseIneffective)}</td><td class="num">${fmt0(x.scenarioIneffective)}</td>
          <td>${esc(x.scenarioConclusion)}</td>
        </tr>`).join("");
    return `
    <div class="page-head">
      <div><h1>情景分析</h1><p>${esc(r.scenario.label)} · ${esc(r.scenario.description)} · ${r.asOf}</p></div>
      <div class="actions"><button class="btn btn-ghost" data-action="export-scenario-xlsx">${ICON.down}情景结果 Excel</button><button class="btn btn-ghost" data-action="export-scenario-docx">${ICON.down}情景结果 Word</button></div>
    </div>
    <div class="card mb-16"><div class="card-body" style="display:flex;gap:8px;flex-wrap:wrap">${buttons}</div></div>
    <div class="grid-4">
      <div class="card kpi"><div class="label">基准储备</div><div class="value">¥ ${fmt0(r.base.reserve)}</div></div>
      <div class="card kpi"><div class="label">情景储备</div><div class="value">¥ ${fmt0(r.summary.reserve)}</div><div class="foot"><span>变动 ${fmt0(r.summary.reserveDelta)}</span></div></div>
      <div class="card kpi"><div class="label">基准无效部分</div><div class="value">¥ ${fmt0(r.base.ineffective)}</div></div>
      <div class="card kpi"><div class="label">情景无效部分</div><div class="value">¥ ${fmt0(r.summary.ineffective)}</div><div class="foot"><span>变动 ${fmt0(r.summary.ineffectiveDelta)}</span></div></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>按关系</h2><span class="sub">${r.rows.length} 条 · 跳过 ${r.skipped} 条</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>关系</th><th>名称</th><th class="num">基准储备</th><th class="num">情景储备</th><th class="num">储备变动</th><th class="num">基准无效</th><th class="num">情景无效</th><th>情景结论</th></tr></thead>
        <tbody>${rows || '<tr class="no-hover"><td colspan="8" class="muted">没有可重算的关系</td></tr>'}</tbody>
      </table></div>
      <div class="card-body muted" style="font-size:12px">${esc(r.note)}</div>
    </div>`;
  }

  function renderConsolidation() {
    const c = DB.consolidation;
    if (!c) return `<div class="page-head"><div><h1>主体汇总</h1><p>离线模式不提供主体汇总。</p></div></div>`;
    return `
    <div class="page-head">
      <div><h1>主体汇总</h1><p>报告期 ${c.period} · 按功能货币折算为 ${c.groupCurrency || "CNY"}，登记合并抵销后得到净额</p></div>
      <div class="actions">
        ${canWrite() ? `<button class="btn btn-primary" data-action="add-elimination">${ICON.plus}登记合并抵销</button>` : ""}
        ${state.online ? `<details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <div class="menu-title">报表版本</div>
          <button class="btn btn-ghost" data-action="save-consolidation-report">生成报表版本</button>
          <div class="menu-title">审计包</div>
          <button class="btn btn-ghost" data-action="export-group-audit">${ICON.down}导出集团审计包</button>
          <button class="btn btn-ghost" data-action="export-group-audit-zip">${ICON.down}集团审计包 ZIP</button>
          <button class="btn btn-ghost" data-action="export-group-audit-split">${ICON.down}按主体拆分</button>
          <div class="menu-title">合并报表</div>
          <button class="btn btn-ghost" data-action="export-consolidation-xlsx">${ICON.down}合并报表 Excel</button>
          <button class="btn btn-ghost" data-action="export-consolidation-docx">${ICON.down}合并报表 Word</button>
          <button class="btn btn-ghost" data-action="export-elimination-xlsx">${ICON.down}抵销明细 Excel</button>
          <button class="btn btn-ghost" data-action="export-elimination-docx">${ICON.down}抵销明细 Word</button>
        </div></details>` : ""}
      </div>
    </div>
    <div class="grid-4">
      <div class="card kpi"><div class="label">主体</div><div class="value">${c.summary.entities}<small>个</small></div></div>
      <div class="card kpi"><div class="label">关系</div><div class="value">${c.summary.relations}<small>条</small></div></div>
      <div class="card kpi"><div class="label">抵销前储备（${c.groupCurrency || "CNY"}）</div><div class="value">¥ ${fmt0(c.grossSummary ? c.grossSummary.reserve : c.summary.reserve)}</div><div class="foot"><span>各主体直接相加</span></div></div>
      <div class="card kpi"><div class="label">抵销后储备（${c.groupCurrency || "CNY"}）</div><div class="value">¥ ${fmt0(c.netSummary ? c.netSummary.reserve : c.summary.reserve)}</div><div class="foot"><span>已扣除抵销 ${fmt0(c.eliminationSummary ? c.eliminationSummary.reserve : 0)}</span></div></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>自动抵销建议</h2><span class="sub">${(c.suggestions || []).length} 条 · 双方匹配 ${(c.suggestionSummary && c.suggestionSummary.paired) || 0} 条 · 金额不一致 ${(c.suggestionSummary && c.suggestionSummary.mismatch) || 0} 条</span>${canWrite() && (c.suggestions || []).some((x) => x.paired) ? `<button class="btn btn-primary btn-sm" data-action="accept-paired-suggestions">批量采纳双方匹配</button>` : ""}</div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>内部敞口</th><th>主体</th><th>匹配</th><th>层级关系</th><th class="num">金额</th><th>说明</th><th>操作</th></tr></thead>
        <tbody>${(c.suggestions || []).map((x) => `
          <tr class="no-hover">
            <td class="mono" style="font-size:11px">${esc(x.sourceExposureId)}</td>
            <td>${esc(x.fromEntityId)} → ${esc(x.toEntityId)}</td>
            <td>${x.matchType === "mismatch" ? '<span class="pill amber">金额不一致</span>' : x.paired ? `<span class="pill green">${x.matchType === "group" ? "多笔匹配" : "双方匹配"}</span>` : '<span class="pill gray">单边</span>'}</td>
            <td>${esc(x.relationship || "—")}</td>
            <td class="num">${fmt0(x.amount)}</td>
            <td class="muted">${esc(x.note || "")}</td>
            <td>${x.matchType === "mismatch" ? `<button class="btn btn-primary btn-sm" data-action="adjust-elimination-suggestion" data-id="${x.id}">调整并确认</button>` : `<button class="btn btn-primary btn-sm" data-action="accept-elimination-suggestion" data-id="${x.id}">采纳</button>`}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无内部交易建议；请先在敞口池设置内部对手方</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>合并抵销台账</h2><span class="sub">${(c.eliminations || []).length} 笔 · 只影响合并净额，不改变单体报表</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>主体</th><th>抵销类型</th><th class="num">金额</th><th>说明</th><th>登记人</th></tr></thead>
        <tbody>${(c.eliminations || []).map((e) => `
          <tr class="no-hover">
            <td>${esc(e.fromEntityId)} → ${esc(e.toEntityId)}</td>
            <td>${e.effect === "reserve" ? "抵销储备" : e.effect === "exposure" ? "抵销敞口" : "仅备查"}</td>
            <td class="num">${fmt0(e.groupAmount || e.amount)}</td>
            <td class="muted">${esc(e.note || e.reference || "")}</td>
            <td>${esc(e.createdBy)}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="5" class="muted">暂无合并抵销记录；登记合并抵销后显示。</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>按主体</h2><span class="sub">单体口径，未抵销内部交易</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>主体</th><th class="num">关系</th><th class="num">生效</th><th class="num">储备</th><th class="num">无效部分</th><th class="num">敞口笔数</th><th class="num">敞口金额</th><th>操作</th></tr></thead>
        <tbody>${c.entities.map((e) => `
          <tr class="no-hover">
            <td class="strong">${e.name}<div class="muted" style="font-size:11px;margin-top:2px">功能货币 ${e.currency || "CNY"} · 汇率 ${e.fxRate || 1}</div></td>
            <td class="num">${e.relations}</td><td class="num">${e.active}</td>
            <td class="num">${fmt0(e.reserve)}</td><td class="num">${fmt0(e.ineffective)}</td>
            <td class="num">${e.exposureCount}</td><td class="num">${fmt0(e.exposureAmount)}</td>
            <td><button class="btn btn-ghost btn-sm" data-action="consolidation-entity-detail" data-id="${e.id}">明细</button></td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="8" class="muted">暂无主体数据</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>集团净敞口（${(DB.consolidatedExposure && DB.consolidatedExposure.groupCurrency) || "CNY"}）</h2><span class="sub">抵销后按即期汇率折算</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>到期月</th><th>币种</th><th class="num">汇率</th><th class="num">折算收入</th><th class="num">折算支出</th><th class="num">抵销影响</th><th class="num">折算净额</th></tr></thead>
        <tbody>${((DB.consolidatedExposure && DB.consolidatedExposure.rows) || []).map((r) => `
          <tr class="no-hover">
            <td>${esc(r.bucket)}</td><td>${esc(r.currency)}</td><td class="num">${r.fxRate}</td>
            <td class="num">${fmt0(r.inflow)}</td><td class="num">${fmt0(r.outflow)}</td>
            <td class="num muted">${r.eliminated ? fmt0(r.eliminated) : "—"}</td>
            <td class="num strong">${fmt0(r.net)}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无外汇净敞口；先在敞口池设置内部交易对手方。</td></tr>'}</tbody>
      </table></div>
      ${DB.consolidatedExposure ? `<div class="card-body muted" style="font-size:12px">折算合计：收入 ${fmt0(DB.consolidatedExposure.summary.inflow)} · 支出 ${fmt0(DB.consolidatedExposure.summary.outflow)} · 抵销 ${fmt0(DB.consolidatedExposure.summary.eliminated)} · 净额 ${fmt0(DB.consolidatedExposure.summary.net)}</div>` : ""}
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>外币报表折算差额</h2><span class="sub">净投资历史汇率与期末汇率</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>关系</th><th>主体</th><th>币种</th><th class="num">期初汇率</th><th class="num">期末汇率</th><th class="num">折算差额</th><th class="num">套期储备</th></tr></thead>
        <tbody>${((DB.translationDifferences && DB.translationDifferences.rows) || []).map((r) => `
          <tr class="no-hover">
            <td>${esc(r.relationId)}<div class="muted" style="font-size:11px">${esc(r.name)}</div></td>
            <td>${esc(r.entity)}</td><td>${esc(r.currency)}</td>
            <td class="num">${r.inceptionRate}</td><td class="num">${r.currentRate}</td>
            <td class="num strong">${fmt0(r.translationDifference)}</td>
            <td class="num">${fmt0(r.hedgeReserve)}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无境外经营净投资；可通过套期核算 → 新建净投资创建。</td></tr>'}</tbody>
      </table></div>
      ${DB.translationDifferences ? `<div class="card-body muted" style="font-size:12px">折算差额合计 ${fmt0(DB.translationDifferences.summary.translationDifference)} · 套期储备 ${fmt0(DB.translationDifferences.summary.hedgeReserve)}</div>` : ""}
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>折算差额勾稽</h2><span class="sub">折算差额 + 净投资套期储备</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>关系</th><th class="num">折算差额</th><th class="num">套期储备</th><th class="num">合计影响</th><th>勾稽状态</th></tr></thead>
        <tbody>${((DB.translationReconciliation && DB.translationReconciliation.rows) || []).map((r) => `
          <tr class="no-hover">
            <td>${esc(r.relationId)}</td>
            <td class="num">${fmt0(r.translationDifference)}</td>
            <td class="num">${fmt0(r.hedgeReserve)}</td>
            <td class="num strong">${fmt0(r.netOciImpact)}</td>
            <td>${r.status === "balanced" ? '<span class="pill green">勾稽</span>' : '<span class="pill amber">待查</span>'}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="5" class="muted">暂无净投资折算差额；存在外币净投资后自动计算。</td></tr>'}</tbody>
      </table></div>
      ${DB.translationReconciliation ? `<div class="card-body muted" style="font-size:12px">勾稽 ${DB.translationReconciliation.summary.balanced} 条 · 待查 ${DB.translationReconciliation.summary.gaps} 条 · 合计影响 ${fmt0(DB.translationReconciliation.summary.netOciImpact)}</div>` : ""}
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>多币种套期成本</h2><span class="sub">远期点 / 期权时间价值折算为 CNY</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>关系</th><th>币种</th><th class="num">工具变动</th><th class="num">即期要素</th><th class="num">套期成本</th><th class="num">折算成本</th><th>来源</th></tr></thead>
        <tbody>${((DB.hedgeCosts && DB.hedgeCosts.rows) || []).map((r) => r.error ? `<tr class="no-hover"><td>${esc(r.relationId)}</td><td colspan="6" class="muted">跳过：${esc(r.error)}</td></tr>` : `
          <tr class="no-hover">
            <td>${esc(r.relationId)}<div class="muted" style="font-size:11px">${esc(r.name)}</div></td>
            <td>${esc(r.currency)}</td>
            <td class="num">${fmt0(r.instrumentFV)}</td>
            <td class="num">${fmt0(r.spotComponent)}</td>
            <td class="num">${fmt0(r.costOfHedging)}</td>
            <td class="num strong">${fmt0(r.costOfHedgingCny)}</td>
            <td class="muted">${esc(r.source)}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无拆分套期成本的关系；先为相关关系登记套期成本。</td></tr>'}</tbody>
      </table></div>
      ${DB.hedgeCosts ? `<div class="card-body muted" style="font-size:12px">套期成本合计 ${fmt0(DB.hedgeCosts.summary.costOfHedging)} · 折算合计 ${fmt0(DB.hedgeCosts.summary.costOfHedgingCny)}</div>` : ""}
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>套期成本台账</h2><span class="sub">期初 + 本期增加 − 本期转出 = 期末</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>关系</th><th>期间</th><th class="num">期初</th><th class="num">本期增加</th><th class="num">本期转出</th><th class="num">期末</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${((DB.hedgeCostLedger && DB.hedgeCostLedger.rows) || []).filter((r) => !r.error).map((r) => `
          <tr class="no-hover">
            <td>${esc(r.relationId)}</td><td>${esc(r.period)}</td>
            <td class="num">${fmt0(r.opening)}</td><td class="num">${fmt0(r.additions)}</td>
            <td class="num">${fmt0(r.reclassified)}</td><td class="num strong">${fmt0(r.closing)}</td>
            <td>${r.persisted ? '<span class="pill green">已入账</span>' : '<span class="pill amber">待生成凭证</span>'}</td>
            <td>${canWrite() && Math.abs(r.closing) > 0 ? `<button class="btn btn-ghost btn-sm" data-action="reclassify-hedge-cost" data-id="${r.relationId}">结转</button>` : "—"}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="8" class="muted">暂无套期成本台账；生成套期成本后自动汇总。</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>主体层级</h2><span class="sub">母子关系与合并范围</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>主体</th><th>上级</th><th>层级</th><th class="num">下级数</th><th>功能货币</th></tr></thead>
        <tbody>${((DB.entityHierarchy && DB.entityHierarchy.rows) || []).map((e) => `
          <tr class="no-hover">
            <td class="strong" style="padding-left:${10 + (e.level || 0) * 18}px">${esc(e.name)}</td>
            <td>${esc(e.parentName || "—")}</td><td>${e.level}</td>
            <td class="num">${e.childCount}</td><td>${esc(e.currency || "CNY")}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="5" class="muted">暂无主体</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>层级抵销规则</h2><span class="sub">按母子关系识别内部交易抵销范围</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>上级主体</th><th>下级主体</th><th>规则</th><th class="num">内部敞口</th><th>说明</th></tr></thead>
        <tbody>${((DB.consolidation && DB.consolidation.hierarchyRules) || []).map((r) => `
          <tr class="no-hover"><td>${esc(r.parentName)}</td><td>${esc(r.childName)}</td><td>${esc(r.rule)}</td>
            <td class="num">${r.internalExposureCount}</td><td class="muted">${esc(r.note)}</td></tr>`).join("") || '<tr class="no-hover"><td colspan="5" class="muted">暂无母子关系规则；在主体层级中维护。</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>合并报表版本</h2><span class="sub">${(DB.consolidationReports || []).length} 个版本</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>版本</th><th>生成时间</th><th>操作人</th><th>说明</th><th>快照哈希</th><th>操作</th></tr></thead>
        <tbody>${(DB.consolidationReports || []).map((r) => `
          <tr class="no-hover">
            <td class="strong">v${r.version}</td><td>${esc(r.generatedAt)}</td><td>${esc(r.generatedBy)}</td>
            <td class="muted">${esc(r.note || "")}</td>
            <td class="mono" style="font-size:10px">${esc((r.snapshotHash || "").slice(0, 16))}…</td>
            <td style="white-space:nowrap"><button class="btn btn-ghost btn-sm" data-action="download-consolidation-report" data-id="${r.id}">下载</button>${r.version > 1 ? `<button class="btn btn-ghost btn-sm" data-action="compare-consolidation-report" data-id="${r.id}" data-version="${r.version}">对比上一版</button>` : ""}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="6" class="muted">暂无合并报表版本；在更多操作中生成报表版本。</td></tr>'}</tbody>
      </table></div>
    </div>`;
  }

  function simplifyConsolidationView() {
    const view = $("#view");
    if (!view) return;
    const children = Array.from(view.children);
    const pageHead = children.find((el) => el.querySelector("h1"));
    const kpi = children.find((el) => el.classList && el.classList.contains("grid-4"));
    const byTitle = (prefix) => children.find((el) => {
      const h = el.querySelector && el.querySelector("h2");
      return h && h.textContent.trim().startsWith(prefix);
    });
    const byEntity = byTitle("按主体");
    const elimination = byTitle("合并抵销台账");
    const translation = byTitle("外币报表折算差额");
    const advancedTitles = ["自动抵销建议", "集团净敞口", "折算差额勾稽", "多币种套期成本", "套期成本台账", "主体层级", "层级抵销规则", "合并报表版本"];
    const advanced = advancedTitles.map(byTitle).filter(Boolean);
    if (!pageHead || !byEntity || !elimination || !translation) return;

    const banner = document.createElement("div");
    banner.className = "card mt-16";
    banner.innerHTML = `<div class="card-body"><div class="hint">${hasGroupConsolidationContext()
      ? "本页是集团合并口径的辅助视图，不是套期会计主流程。按主体、抵销台账和折算差额是核心；集团净敞口、自动匹配、层级和报表版本等放在下方更多明细。"
      : "当前账簿只有一个有套期关系的主体，也没有内部交易或净投资套期。本页是集团合并扩展，通常无需使用；主流程请继续处理套期关系、有效性、会计处理、期末关账和披露。"} <a href="#/relations" style="color:var(--teal)">返回套期关系 →</a></div></div>`;

    const details = document.createElement("details");
    details.className = "card mt-16";
    details.id = "consolidation-advanced";
    details.innerHTML = `<summary style="cursor:pointer;padding:14px 20px;font-weight:600">更多明细 · 集团合并（${advanced.length} 块）</summary><div style="padding:0 20px 16px" class="advanced-body"></div>`;
    const target = details.querySelector(".advanced-body");
    advanced.forEach((el) => target.appendChild(el));

    view.replaceChildren(...[pageHead, kpi, banner, byEntity, elimination, translation, details].filter(Boolean));
  }

  function renderDisclosure() {
    const rows = DB.disclosure
      .map(
        (d) => `
      <tr class="no-hover">
        <td><div class="strong">${d.item}</div><div class="muted" style="font-size:11px;margin-top:2px">${d.standard}</div></td>
        <td class="${d.type === "money" ? "num strong" : ""}" style="${d.type === "text" ? "max-width:420px;line-height:1.6" : ""}">${d.type === "money" ? (d.value < 0 ? "−¥ " : "¥ ") + fmt0(Math.abs(d.value)) : d.value}</td>
        <td class="muted" style="max-width:200px">${d.source}</td>
        <td>${d.check === "ok" ? '<span class="check-ok">已勾稽</span>' : '<span class="check-warn">待复核</span>'}</td>
      </tr>`
      )
      .join("");

    return `
    <div class="page-head">
      <div><h1>披露包</h1><p>按 CAS 37 金融工具列报组织，数据从关系档案、估值与分录自动取数。</p></div>
      <div class="actions">
        <button class="btn btn-primary" data-action="toast" data-msg="披露包已提交复核">提交复核</button>
        <details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <div class="menu-title">导出披露包</div>
          ${state.online ? `<button class="btn btn-ghost" data-action="export-disclosure-xlsx">${ICON.down}导出 Excel</button><button class="btn btn-ghost" data-action="export-disclosure-docx">${ICON.down}导出 Word</button>` : ""}
          <button class="btn btn-ghost" data-action="export-disclosure">${ICON.down}导出披露数据</button>
        </div></details>
      </div>
    </div>
    <div class="grid-4">
      <div class="card kpi"><div class="label">披露项</div><div class="value">${DB.disclosure.length}<small>项</small></div><div class="foot"><span>覆盖 6 类要求</span></div></div>
      <div class="card kpi"><div class="label">已勾稽</div><div class="value">${DB.disclosure.filter((d) => d.check === "ok").length}<small>项</small></div><div class="foot"><span class="delta up">100%</span><span>金额一致</span></div></div>
      <div class="card kpi"><div class="label">待复核</div><div class="value">${DB.disclosure.filter((d) => d.check !== "ok").length}<small>项</small></div><div class="foot"><span>信用风险说明</span></div></div>
      <div class="card kpi"><div class="label">储备期末余额</div><div class="value">¥ ${fmt0(reserveTotal())}</div><div class="foot"><span>与 OCI 滚动表一致</span></div></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>附注数据点</h2><span class="sub">报告期 ${DB.meta.period}</span></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>披露项</th><th>本期</th><th>数据来源</th><th>勾稽状态</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
  }

  function renderClose() {
    const c = DB.closing;
    if (!c) {
      return `<div class="page-head"><div><h1>期末关账</h1><p>离线模式不提供关账清单。</p></div></div>`;
    }
    const pill = c.status === "closed" ? ["green", "已关账"] : c.status === "blocked" ? ["red", "存在阻断"] : ["blue", "可以关账"];
    const lockedPeriods = c.lockedPeriods || [];
    const rangeValid = c.rangeValid !== false;
    const periodConfirmed = c.periodConfirmed !== false;
    const canClose = canApprove() && c.status === "ready" && rangeValid && periodConfirmed;
    const items = c.checks
      .map((item) => {
        const cls = item.passed ? "" : item.level === "block" ? "bad" : "warn";
        const icon = item.passed ? ICON.check : ICON.alert;
        const links = item.relations && item.relations.length
          ? `<div class="d">${item.relations.map((id) => `<a class="src-link" data-action="open-relation" data-id="${id}">${id}</a>`).join("、")}</div>`
          : "";
        return `<div class="cond ${cls}">
          <span class="ico">${icon}</span>
          <div><div class="t">${item.label}${item.level === "warn" ? "（仅提示）" : ""}</div>
          <div class="d">${item.detail}</div>${links}</div>
        </div>`;
      })
      .join("");

    return `
    <div class="page-head">
      <div>
        <div style="display:flex;align-items:center;gap:10px"><h1>期末关账</h1><span class="pill ${pill[0]}">${pill[1]}</span></div>
        <p>报告期 ${c.periodLabel || c.period} · ${DB.meta.entity} · 七项检查，前五项与总账对账阻断，行情仅提示</p>
        ${lockedPeriods.length ? `<p class="hint">已锁定月份：${lockedPeriods.join("、")}。当前区间检查结果见上方状态。</p>` : ""}
        ${!rangeValid ? `<p class="hint">关账必须是完整自然月区间：开始日为当月 1 日，结束日为月末。</p>` : ""}
        ${!periodConfirmed ? `<p class="hint">报告期间为系统按估值日期推定的候选范围，请管理员在系统设置中核对并确认后才能关账。</p>` : ""}
      </div>
      <div class="actions">
        ${canApprove() ? `<button class="btn btn-primary" data-action="close-period" ${canClose ? "" : "disabled"} title="${canClose ? "执行关账" : (!rangeValid ? "当前区间不是完整自然月" : (!periodConfirmed ? "报告期间尚未由管理员确认" : "存在阻断项或已关账"))}">执行关账</button>` : ""}
        <details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          ${state.online ? `<div class="menu-title">期间审计包</div><button class="btn btn-ghost" data-action="export-period-audit">${ICON.down}导出期间审计包</button><button class="btn btn-ghost" data-action="export-period-audit-zip">${ICON.down}期间审计包 ZIP</button><button class="btn btn-ghost" data-action="export-period-audit-split">${ICON.down}按主体拆分</button>` : ""}
          <div class="menu-title">期间操作</div>
          ${canWrite() ? `<button class="btn btn-ghost" data-action="export-period">导出本期凭证</button>` : ""}
          ${canApprove() && lockedPeriods.length ? `<button class="btn btn-ghost" data-action="reopen-period">重开期间</button>` : ""}
        </div></details>
      </div>
    </div>
    ${c.status === "closed" ? `<div class="verdict"><div><div class="v-main">本期已关账</div><div class="v-sub">${c.closedAt || ""} · ${c.closedBy || ""}</div></div></div>` : ""}
    ${lockedPeriods.length && c.status !== "closed" ? `<div class="verdict"><div><div class="v-main">历史锁定：${lockedPeriods.join("、")}</div><div class="v-sub">当前区间检查结果仍为“${pill[1]}”，不能只看历史锁定。</div></div></div>` : ""}
    <div class="grid-4">
      <div class="card kpi"><div class="label">检查项</div><div class="value">${c.summary.total}<small>项</small></div><div class="foot"><span>六项关账检查</span></div></div>
      <div class="card kpi"><div class="label">通过</div><div class="value">${c.summary.passed}<small>项</small></div><div class="foot"><span>满足条件</span></div></div>
      <div class="card kpi"><div class="label">阻断</div><div class="value">${c.summary.blocked}<small>项</small></div><div class="foot"><span>必须处理</span></div></div>
      <div class="card kpi"><div class="label">提示</div><div class="value">${c.summary.warned}<small>项</small></div><div class="foot"><span>不阻断关账</span></div></div>
    </div>
    ${DB.pipeline ? `
    <div class="card mt-16">
      <div class="card-head"><h2>期末流程</h2><span class="sub">${DB.pipeline.period} · 系统只补测试和凭证草稿</span></div>
      <div class="card-body">
        <div style="display:flex;gap:10px;flex-wrap:wrap">
          ${DB.pipeline.stages.map((s) => `
            <div style="flex:1;min-width:110px;border:1px solid var(--line-soft);border-radius:10px;padding:10px">
              <div class="label" style="font-size:11px;color:var(--muted)">${s.label}</div>
              <div style="font-size:18px;font-weight:600">${s.done}<small style="font-size:11px;color:var(--muted)"> / ${s.total}</small></div>
              <div style="height:4px;background:#eef1f5;border-radius:2px;margin-top:6px"><div style="height:4px;width:${s.total ? (s.done / s.total * 100) : 0}%;background:var(--teal);border-radius:2px"></div></div>
            </div>`).join("")}
        </div>
        <div style="display:flex;gap:8px;align-items:center;margin-top:12px">
          <button class="btn btn-primary btn-sm" data-action="run-period-pipeline" ${state.online && canWrite() ? "" : "disabled"}>补测试和凭证</button>
          <span class="hint">${DB.pipeline.note}</span>
        </div>
      </div>
    </div>` : ""}
    <div class="card mt-16">
      <div class="card-head"><h2>期间历史</h2><span class="sub">${DB.periods ? DB.periods.periods.length : 0} 个期间</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>期间</th><th>状态</th><th class="num">关系</th><th class="num">测试</th><th class="num">凭证</th><th class="num">总账科目</th><th>关账人</th><th>关账时间</th></tr></thead>
        <tbody>${(DB.periods ? DB.periods.periods : []).map((p) => `
          <tr class="no-hover">
            <td class="strong">${p.period}${p.isCurrent ? ' <span class="pill blue">当前</span>' : ""}</td>
            <td>${p.status === "closed" ? '<span class="pill green">已关账</span>' : '<span class="pill gray">开放</span>'}</td>
            <td class="num">${p.relations}</td><td class="num">${p.tests}</td><td class="num">${p.entries}</td><td class="num">${p.glAccounts}</td>
            <td>${p.closedBy || "—"}</td><td>${p.closedAt || "—"}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="8" class="muted">暂无期间记录；完成首次关账后显示。</td></tr>'}</tbody>
      </table></div>
    </div>

    <div class="card mt-16">
      <div class="card-head"><h2>关账检查</h2><span class="sub">${c.summary.passed} / ${c.summary.total} 通过</span></div>
      <div class="card-body"><div class="cond-list">${items}</div></div>
    </div>

    <div class="card mt-16">
      <div class="card-head">
        <h2>月末任务</h2>
        <span class="sub">${DB.lastTask ? `${DB.lastTask.status} · ${DB.lastTask.createdAt}` : "未运行"}</span>
      </div>
      <div class="card-body">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
          <button class="btn btn-primary btn-sm" data-action="run-month-end" ${state.online && canWrite() ? "" : "disabled"}>运行月末任务</button>
          <button class="btn btn-ghost btn-sm" data-action="dry-run-month-end" ${state.online && canWrite() ? "" : "disabled"}>试运行</button>
          <span class="hint">只生成草稿和待办，不自动复核、不自动关账</span>
        </div>
        ${
          DB.lastTask
            ? `<div class="table-wrap"><table class="table">
                 <thead><tr><th>步骤</th><th>工具</th><th>状态</th><th>说明</th></tr></thead>
                 <tbody>${DB.lastTask.steps.map((st) => `
                   <tr class="no-hover">
                     <td>${st.step}</td>
                     <td class="mono" style="font-size:11px">${st.tool}</td>
                     <td>${st.status === "ok" ? '<span class="check-ok">完成</span>' : st.status === "failed" ? '<span class="check-warn">失败</span>' : st.status === "planned" ? '<span class="muted">计划</span>' : '<span class="muted">跳过</span>'}</td>
                     <td class="muted">${st.detail || ""}</td>
                   </tr>`).join("")}</tbody>
               </table></div>`
            : `<div class="hint">还没有运行记录。点“试运行”看会生成什么，不会写入。</div>`
        }
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head">
        <h2>估值比对</h2>
        <span class="sub">${DB.valuationCheck && DB.valuationCheck.imported ? `${DB.valuationCheck.summary.matched} / ${DB.valuationCheck.summary.rows} 一致` : "未导入"}</span>
      </div>
      <div class="card-body">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
          <label class="btn btn-ghost btn-sm" style="cursor:pointer">导入估值 CSV<input id="val-file" type="file" accept=".csv,text/csv" hidden></label>
          <button class="btn btn-ghost btn-sm" data-action="valuation-template">下载模板</button>
          <span class="hint">导入的是本期变动额；差异只提示，不覆盖系统估值</span>
        </div>
        ${
          DB.valuationCheck && DB.valuationCheck.imported
            ? `<div class="table-wrap"><table class="table">
                 <thead><tr><th>关系</th><th>估值日</th><th>来源</th><th class="num">导入工具</th><th class="num">系统工具</th><th class="num">差异</th><th>状态</th><th>操作</th></tr></thead>
                 <tbody>${DB.valuationCheck.rows.map((r) => `
                   <tr class="no-hover">
                     <td>${r.relation_id}</td>
                     <td>${r.as_of}</td>
                     <td>${r.source}</td>
                     <td class="num">${fmt0(r.imported_fv)}</td>
                     <td class="num">${r.system_fv === null ? "—" : fmt0(r.system_fv)}</td>
                     <td class="num">${r.diff_fv === null ? "—" : fmt0(r.diff_fv)}</td>
                     <td>${r.status === "matched" ? '<span class="check-ok">一致</span>' : r.status === "diff" ? '<span class="check-warn">差异</span>' : '<span class="check-warn">不支持</span>'}</td>
                     <td>${canWrite() ? `<button class="btn btn-ghost btn-sm" data-action="adopt-valuation" data-id="${r.relation_id}" data-source="${r.source}" data-asof="${r.as_of}">采用</button>` : "—"}</td>
                   </tr>`).join("")}</tbody>
               </table></div>`
            : `<div class="hint">尚未导入估值。导出模板，填入交易对手或第三方估值后上传。</div>`
        }
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head">
        <h2>凭证过账</h2>
        <span class="sub">已复核凭证推送到总账，未配置接口时下载 CSV</span>
      </div>
      <div class="card-body">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px">
          <button class="btn btn-ghost btn-sm" data-action="create-gl-batch" ${state.online && canWrite() ? "" : "disabled"}>生成过账包</button>
          <span class="hint">配置 HAA_GL_ENDPOINT 后自动推送；否则下载 CSV，导入总账后点确认。</span>
        </div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>批次</th><th>状态</th><th class="num">凭证</th><th>操作人</th><th>说明</th><th>操作</th></tr></thead>
          <tbody>${(DB.glPostBatches || []).map((b) => `
            <tr class="no-hover">
              <td class="mono" style="font-size:11px">${b.id}</td>
              <td>${b.status === "posted" ? '<span class="check-ok">已过账</span>' : b.status === "failed" ? '<span class="check-warn">退回</span>' : '<span class="muted">待确认</span>'}</td>
              <td class="num">${b.entries}</td>
              <td>${b.createdBy}</td>
              <td class="muted" style="font-size:11px">${b.response || ""}</td>
              <td style="white-space:nowrap">
                <button class="btn btn-ghost btn-sm" data-action="download-gl-batch" data-id="${b.id}">CSV</button>
                ${b.status === "failed" && canWrite() ? `<button class="btn btn-ghost btn-sm" data-action="retry-gl-batch" data-id="${b.id}">重试</button>` : ""}
                ${b.status === "exported" && canWrite() ? `<button class="btn btn-ghost btn-sm" data-action="confirm-gl-batch" data-id="${b.id}">确认</button><button class="btn btn-ghost btn-sm" data-action="fail-gl-batch" data-id="${b.id}">退回</button>` : ""}
              </td>
            </tr>`).join("") || '<tr class="no-hover"><td colspan="6" class="muted">暂未生成过账包</td></tr>'}</tbody>
        </table></div>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-head">
        <h2>总账对账</h2>
        <span class="sub">${DB.gl && DB.gl.imported ? `${DB.gl.summary.matched} / ${DB.gl.summary.accounts} 一致` : "未导入"}</span>
      </div>
      <div class="card-body">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
          <label class="btn btn-ghost btn-sm" style="cursor:pointer">导入总账 CSV<input id="gl-file" type="file" accept=".csv,text/csv" hidden></label>
          <button class="btn btn-ghost btn-sm" data-action="gl-template">下载模板</button>
          <span class="hint">编码留空时按科目名称匹配；期初、期末按借正贷负填列</span>
        </div>
        ${
          DB.gl && DB.gl.imported
            ? `<div class="table-wrap"><table class="table">
                 <thead><tr><th>科目</th><th class="num">系统借方</th><th class="num">系统贷方</th><th class="num">总账期末</th><th class="num">差异</th><th>状态</th></tr></thead>
                 <tbody>${DB.gl.rows.map((r) => `
                   <tr class="no-hover">
                     <td>${r.account}${r.code_missing ? ' <span class="tag">编码为空</span>' : ""}</td>
                     <td class="num">${fmt0(r.system_debit)}</td>
                     <td class="num">${fmt0(r.system_credit)}</td>
                     <td class="num">${fmt0(r.gl_closing)}</td>
                     <td class="num">${r.diff === null ? "—" : fmt0(r.diff)}</td>
                     <td>${r.status === "matched" ? '<span class="check-ok">一致</span>' : r.status === "diff" ? '<span class="check-warn">差异</span>' : '<span class="check-warn">缺少总账</span>'}</td>
                   </tr>`).join("")}</tbody>
               </table></div>`
            : `<div class="hint">尚未导入本期总账。导出模板，填入总账余额后上传，系统会自动对账。</div>`
        }
      </div>
    </div>`;
  }

  function renderQuality() {
    const q = DB.quality;
    if (!q) {
      return `<div class="page-head"><div><h1>数据质量</h1><p>离线模式不提供质量报告。</p></div></div>`;
    }
    const cards = q.metrics
      .map((m) => {
        const color = m.level === "ok" ? "var(--accent-2)" : m.level === "warn" ? "#f79009" : "var(--red)";
        return `<div class="card" style="padding:16px 18px">
          <div style="display:flex;justify-content:space-between;align-items:baseline">
            <span style="font-size:12px;color:var(--muted)">${m.label}</span>
            <span style="font-size:18px;font-weight:600;font-variant-numeric:tabular-nums">${Math.round(m.rate * 100)}%</span>
          </div>
          <div class="health-bar" style="width:100%;margin:10px 0 8px"><i style="width:${Math.round(m.rate * 100)}%;background:${color}"></i></div>
          <div class="hint">${m.done} / ${m.total}</div>
        </div>`;
      })
      .join("");

    const exceptions = q.issueDetails || [];
    const ownerLabel = { accountant: "会计", reviewer: "复核", auditor: "审计", admin: "管理员" };
    const issues = exceptions.length
      ? `<div class="table-wrap"><table class="table">
           <thead><tr><th>级别</th><th>关系</th><th>异常</th><th>负责人</th><th>建议动作</th><th>处理</th></tr></thead>
           <tbody>${exceptions.map((it) => `
             <tr class="no-hover">
               <td>${it.severity === "block" ? '<span class="pill red">阻断</span>' : '<span class="pill amber">提示</span>'}</td>
               <td><a class="src-link" data-action="open-relation" data-id="${it.relationId}">${it.relationId}</a><div class="muted" style="font-size:11px">${it.relationName || ""}</div></td>
               <td>${it.label}</td>
               <td>${ownerLabel[it.owner] || it.owner}</td>
               <td class="muted">${it.action}</td>
               <td><button class="btn btn-ghost btn-sm" data-action="open-relation" data-id="${it.relationId}">去处理</button></td>
             </tr>`).join("")}</tbody>
         </table></div>`
      : `<div class="verdict"><div><div class="v-main">本期数据齐全</div><div class="v-sub">六项指标全部满足</div></div></div>`;

    return `
    <div class="page-head">
      <div><h1>数据质量</h1><p>报告期 ${q.periodLabel || q.period} · ${DB.meta.entity} · 按关系计数</p></div>
      <div class="actions">
        ${state.online && canWrite() ? `<button class="btn btn-primary" data-action="run-evaluation">运行评测</button>` : ""}
        <details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <button class="btn btn-ghost" data-action="export-quality">导出报告</button>
          <button class="btn btn-ghost" data-action="refresh-quality">刷新</button>
        </div></details>
      </div>
    </div>
    <div class="grid-3" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px">${cards}</div>
    <div class="card mt-16">
      <div class="card-head"><h2>异常队列</h2><span class="sub">${q.summary.issues} 个关系 · ${exceptions.length} 条异常（阻断 ${q.summary.blocking || 0} / 提示 ${q.summary.warnings || 0}）</span></div>
      <div class="card-body" style="padding:${exceptions.length ? "4px 0" : "18px 20px"}">${issues}</div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>总账对账</h2><span class="sub">${q.gl && q.gl.imported ? `${q.gl.summary.matched} / ${q.gl.summary.accounts} 科目一致` : "未导入总账"}</span></div>
      <div class="card-body" style="padding:${(q.glExceptions || []).length ? "4px 0" : "18px 20px"}">
        ${(q.glExceptions || []).length ? `<div class="table-wrap"><table class="table">
          <thead><tr><th>级别</th><th>异常</th><th>建议动作</th></tr></thead>
          <tbody>${q.glExceptions.map((x) => `
            <tr class="no-hover">
              <td>${x.severity === "block" ? '<span class="pill red">阻断</span>' : '<span class="pill amber">提示</span>'}</td>
              <td>${esc(x.label)}</td><td class="muted">${esc(x.action)}</td>
            </tr>`).join("")}</tbody>
        </table></div>` : `<div class="verdict"><div><div class="v-main">总账对账无异常</div><div class="v-sub">总账余额与系统汇总结转一致</div></div></div>`}
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>导入批次</h2><span class="sub">最近 20 次</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>批次</th><th>类型</th><th>操作人</th><th>时间</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${(DB.imports || []).map((b) => `
          <tr class="no-hover">
            <td class="mono" style="font-size:11px">${b.id}</td>
            <td>${b.kind}</td><td>${b.createdBy}</td><td>${b.createdAt}</td>
            <td>${b.status === "active" ? '<span class="check-ok">有效</span>' : '<span class="muted">已撤销</span>'}</td>
            <td>${b.status === "active" && canWrite() ? `<button class="btn btn-ghost btn-sm" data-action="rollback-import" data-id="${b.id}">撤销</button>` : "—"}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="6" class="muted">暂无导入记录；通过更多操作导入 CSV 或数据包。</td></tr>'}</tbody>
      </table></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>行情时效</h2></div>
      <div class="card-body"><div class="hint">最新行情 ${q.market.as_of || "—"} · ${q.market.source || "未记录来源"} · ${q.market.count || 0} 条报价 · ${q.market.ok ? "已更新到本期" : "未更新到本期"}</div>
        ${canWrite() ? `<div style="margin-top:10px"><label class="btn btn-ghost btn-sm" style="cursor:pointer">导入行情快照 JSON<input id="market-snapshot-file" type="file" accept=".json,application/json" hidden></label><span class="hint" style="margin-left:8px">估值日、来源和品种需与当前任务匹配；重复导入不会新增重复行。</span></div>` : ""}
      </div>
    </div>`;
  }

  function renderSettings() {
    if (!state.user || state.user.role !== "admin") {
      return `<div class="page-head"><div><h1>系统设置</h1><p>仅管理员可访问。</p></div></div>`;
    }
    const users = DB.users || [];
    const entities = DB.entities || [];
    const rp = DB.ratioPolicy || { floor: "0.8000", cap: "1.2500", version: 1, history: [], isDefault: true, relationCount: 0, legacyCount: 0 };
    const rpHistory = (rp.history || []).slice().reverse().slice(0, 5);
    const roleLabel = { accountant: "会计", reviewer: "复核", auditor: "审计", admin: "管理员" };
    const userRows = users.map((u) => `
      <tr class="no-hover">
        <td class="strong">${u.username}</td>
        <td>${u.name}</td>
        <td>${roleLabel[u.role] || u.role}</td>
        <td>${u.active ? '<span class="check-ok">启用</span>' : '<span class="check-warn">停用</span>'}</td>
        <td>${u.entityIds && u.entityIds.length ? u.entityIds.join("、") : "全部"}</td>
        <td style="white-space:nowrap">
          <button class="btn btn-ghost btn-sm" data-action="reset-password" data-id="${u.id}">重置密码</button>
          <button class="btn btn-ghost btn-sm" data-action="set-scope" data-id="${u.id}">数据范围</button>
          <button class="btn btn-ghost btn-sm" data-action="toggle-user" data-id="${u.id}" data-active="${u.active ? "1" : "0"}">${u.active ? "停用" : "启用"}</button>
        </td>
      </tr>`).join("");
    const entityRows = entities.map((e) => `
      <tr class="no-hover"><td class="strong">${e.id}</td><td>${e.name}</td><td>${e.currency}</td><td>${e.parentId || "—"}</td><td><button class="btn btn-ghost btn-sm" data-action="set-entity-parent" data-id="${e.id}">设置上级</button></td></tr>`).join("");

    return `
    <div class="page-head">
      <div><h1>系统设置</h1><p>用户、角色、数据范围和会计主体</p></div>
      <div class="actions">
        <button class="btn btn-ghost" data-action="new-user">新增用户</button>
        <button class="btn btn-primary" data-action="new-entity">新增主体</button>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><h2>运行模式</h2><span class="sub">当前：${DB.mode === "standalone" ? "独立运行" : "联网运行"}</span></div>
      <div class="card-body">
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn ${DB.mode === "standalone" ? "btn-primary" : "btn-ghost"}" data-action="set-mode" data-mode="standalone">独立运行</button>
          <button class="btn ${DB.mode === "connected" ? "btn-primary" : "btn-ghost"}" data-action="set-mode" data-mode="connected">联网运行</button>
        </div>
        <div class="hint" style="margin-top:10px">
          独立运行：不接上游数据包、不联网刷新行情，使用本地快照。<br>
          联网运行：允许导入上游数据包和刷新行情。切换立即生效，历史数据不变。
        </div>
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>报告期间</h2><span class="sub">${esc(DB.meta.period || "")}</span></div>
      <div class="card-body">
        <div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap">
          <label class="muted" style="font-size:12px">开始日期<input id="reporting-start" type="date" value="${esc(DB.meta.periodStart || (DB.meta.asOf ? DB.meta.asOf.slice(0, 8) + "01" : ""))}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px"></label>
          <label class="muted" style="font-size:12px">结束日期<input id="reporting-end" type="date" value="${esc(DB.meta.periodEnd || DB.meta.asOf || "")}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px"></label>
          <label class="muted" style="font-size:12px">显示名称<input id="reporting-label" type="text" value="${esc(DB.meta.period || "")}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px;width:210px"></label>
          <button class="btn btn-primary btn-sm" data-action="save-reporting-period">保存报告期间</button>
        </div>
        ${DB.meta.periodConfirmed === false ? `<div class="hint" style="margin-top:8px;color:#9a6700">当前期间是系统按估值日期范围推定的候选区间，尚未确认。请核对开始/结束日期后点击“保存报告期间”，管理员确认后才能关账。</div>` : ""}
        <div class="hint" style="margin-top:8px">数据质量、期末关账、待办和期间流水线按这个区间检查；asOf 自动取结束日期。</div>
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>套期比率内控区间</h2><span class="sub">版本 v${rp.version || 1}${rp.isDefault ? " · 系统默认" : ""} · 仅内控预警</span></div>
      <div class="card-body">
        <div class="hint">当前区间 <b>${esc(rp.floor || "0.8000")}</b> 至 <b>${esc(rp.cap || "1.2500")}</b>。该区间只用于内控预警和再平衡评估，不是 CAS 24 套期有效的法定门槛。${rp.isDefault ? "当前仍是系统默认值，建议结合企业制度补充依据。" : ""}</div>
        ${rp.reason ? `<div class="hint">当前依据：${esc(rp.reason)}</div>` : ""}
        <div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin-top:10px">
          <label class="muted" style="font-size:12px">内控下限<input id="ratio-policy-floor" type="number" min="0.0001" max="0.9999" step="0.0001" value="${esc(rp.floor || "0.8000")}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px;width:110px"></label>
          <label class="muted" style="font-size:12px">内控上限<input id="ratio-policy-cap" type="number" min="1.0001" max="5" step="0.0001" value="${esc(rp.cap || "1.2500")}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px;width:110px"></label>
          <label class="muted" style="font-size:12px">生效日期<input id="ratio-policy-effective" type="date" value="${esc(rp.effectiveFrom || "")}" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px"></label>
          <label class="muted" style="font-size:12px">设置依据 / 修改原因<input id="ratio-policy-reason" type="text" placeholder="例如：风险管理制度第 3.2 条" style="display:block;height:34px;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:0 8px;width:260px"></label>
          <button class="btn btn-primary btn-sm" data-action="save-ratio-policy">保存新版本</button>
        </div>
        <div class="hint" style="margin-top:8px">保存后修改只对新建关系生效；现有 ${rp.relationCount || 0} 条关系保留各自原区间，已关账快照和审计记录不会被改写。${rp.legacyCount ? `其中 ${rp.legacyCount} 条旧关系尚未显式保存区间，首次修改前会按旧值冻结。` : ""}</div>
        ${rpHistory.length ? `<div class="table-wrap" style="margin-top:10px"><table class="table"><thead><tr><th>版本</th><th>区间</th><th>生效日</th><th>修改人</th><th>修改时间</th><th>原因</th></tr></thead><tbody>${rpHistory.map((h) => `<tr class="no-hover"><td>v${esc(h.version)}</td><td>${esc(h.floor)}–${esc(h.cap)}</td><td>${esc(h.effectiveFrom || "—")}</td><td>${esc(h.updatedBy || "—")}</td><td>${esc(h.updatedAt || "—")}</td><td>${esc(h.reason || "")}</td></tr>`).join("")}</tbody></table></div>` : ""}
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>审批阈值</h2><span class="sub">大额关系双人审批</span></div>
      <div class="card-body">
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
          <label class="muted" style="font-size:12px">大额阈值（元）</label>
          <input id="approval-threshold" type="number" min="0" step="10000" value="${DB.approvalSettings ? DB.approvalSettings.dualThreshold : 5000000}" style="width:180px;height:34px;border:1px solid var(--line);border-radius:8px;padding:0 10px">
          <button class="btn btn-primary btn-sm" data-action="save-approval-threshold">保存</button>
          <span class="hint">达到该金额需要 2 位审批人；填 0 关闭双人审批</span>
        </div>
      </div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>审批矩阵</h2><span class="sub">角色与四眼原则</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>动作</th><th>允许角色</th><th>需要复核</th><th>四眼原则</th><th class="num">审批人数</th></tr></thead>
        <tbody>${(DB.approvalMatrix || []).map((a) => `
          <tr class="no-hover">
            <td>${a.action}</td>
            <td>${a.roles.map((x) => roleLabel[x] || x).join("、")}</td>
            <td>${a.review ? '<span class="pill amber">需要</span>' : '<span class="muted">—</span>'}</td>
            <td>${a.fourEyes ? '<span class="pill red">强制</span>' : '<span class="muted">—</span>'}</td>
            <td class="num">${a.approvals || 1}</td>
          </tr>`).join("")}</tbody>
      </table></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>用户</h2><span class="sub">${users.length} 人</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>用户名</th><th>姓名</th><th>角色</th><th>状态</th><th>数据范围</th><th>操作</th></tr></thead>
        <tbody>${userRows}</tbody>
      </table></div>
    </div>
    <div class="card mt-16">
      <div class="card-head"><h2>会计主体</h2><span class="sub">${entities.length} 个</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>编码</th><th>名称</th><th>功能货币</th><th>上级主体</th><th>操作</th></tr></thead>
        <tbody>${entityRows}</tbody>
      </table></div>
    </div>`;
  }

  function entityChecks(selected) {
    const entities = DB.entities || [];
    return entities.map((e) => `
      <label style="display:flex;align-items:center;gap:8px;margin:4px 0;font-size:13px">
        <input type="checkbox" class="scope-check" value="${e.id}" ${selected && selected.indexOf(e.id) >= 0 ? "checked" : ""}>
        ${e.name}（${e.id}）
      </label>`).join("");
  }

  function renderAudit() {
    const rows = state.logs
      .map(
        (l) => `
      <tr class="no-hover">
        <td class="mono muted">${l.time}</td>
        <td>${l.user}</td>
        <td><span class="tag">${l.action}</span></td>
        <td>${l.target}</td>
        <td class="muted">${l.detail}</td>
      </tr>`
      )
      .join("");

    return `
    <div class="page-head">
      <div><h1>审计轨迹</h1><p>记录谁在什么时候改了什么，任何数字都能回溯到来源与版本。</p></div>
      <div class="actions">
        <button class="btn btn-primary" data-action="verify-audit">校验链</button>
        <details class="action-menu"><summary class="btn btn-ghost">更多操作</summary><div class="menu-panel">
          <div class="menu-title">审计包</div>
          <label class="btn btn-ghost" style="cursor:pointer">导入审计包<input id="audit-import-file" type="file" accept=".zip,.json,application/zip,application/json" hidden></label>
          <label class="btn btn-ghost" style="cursor:pointer">验证审计包<input id="audit-verify-file" type="file" accept=".zip,.json,application/zip,application/json" hidden></label>
          <button class="btn btn-ghost" data-action="export-audit">${ICON.down}导出审计包</button>
          <div class="menu-title">恢复记录</div>
          <button class="btn btn-ghost" data-action="export-restore-records-xlsx">恢复记录 Excel</button>
          <button class="btn btn-ghost" data-action="export-restore-records-docx">恢复记录 Word</button>
        </div></details>
      </div>
    </div>
    ${state.auditArchiveResult ? `<div class="card mb-16">
      <div class="card-head"><h2>审计包导入结果</h2><span class="sub">${state.auditArchiveResult.duplicate ? "已归档" : "新归档"}</span></div>
      <div class="card-body">
        <div class="verdict"><div><div class="v-main">${state.auditArchiveResult.duplicate ? "该审计包已在归档中" : "审计包已校验并归档"}</div><div class="v-sub">${esc(state.auditArchiveResult.archiveId || "")} · ${esc(state.auditArchiveResult.packageHash || "")}</div></div></div>
      </div>
    </div>` : ""}
    ${state.auditVerify ? `<div class="card mb-16">
      <div class="card-head"><h2>审计包校验结果</h2><span class="sub">${state.auditVerify.ok ? "通过" : "未通过"}</span></div>
      <div class="card-body">
        <div class="verdict"><div><div class="v-main">${state.auditVerify.ok ? "审计包校验通过" : "审计包校验失败"}</div><div class="v-sub">${esc(state.auditVerify.message || "")}</div></div></div>
        <div class="hint" style="margin-top:10px">包哈希：${esc(state.auditVerify.packageHash || "")}<br>重算哈希：${esc(state.auditVerify.computedHash || "")}<br>关系校验数：${state.auditVerify.relationsChecked || 0}</div>
        ${state.auditVerify.errors && state.auditVerify.errors.length ? `<div class="hint" style="color:var(--red)">${state.auditVerify.errors.map((e) => esc(e)).join("；")}</div>` : ""}
      </div>
    </div>` : ""}
    <div class="card mb-16">
      <div class="card-head"><h2>恢复记录</h2><span class="sub">${(DB.restoreRecords || []).length} 条</span></div>
      <div class="card-body" style="display:flex;gap:8px;flex-wrap:wrap;align-items:end">
        <label class="modal-field" style="margin:0">归档<select id="rr-archive"><option value="">全部</option>${(DB.auditArchives || []).map((a) => `<option value="${a.id}" ${((state.restoreFilters || {}).archiveId === a.id) ? "selected" : ""}>${esc(a.id)}</option>`).join("")}</select></label>
        <label class="modal-field" style="margin:0">期间<input id="rr-period" placeholder="2026-12" value="${esc((state.restoreFilters || {}).period || "")}"></label>
        <label class="modal-field" style="margin:0">操作人<input id="rr-user" placeholder="操作人" value="${esc((state.restoreFilters || {}).createdBy || "")}"></label>
        <label class="modal-field" style="margin:0">起始日期<input id="rr-from" type="date" value="${esc((state.restoreFilters || {}).dateFrom || "")}"></label>
        <label class="modal-field" style="margin:0">结束日期<input id="rr-to" type="date" value="${esc((state.restoreFilters || {}).dateTo || "")}"></label>
        <button class="btn btn-primary btn-sm" data-action="filter-restore-records">筛选</button>
        <button class="btn btn-ghost btn-sm" data-action="reset-restore-records">重置</button>
      </div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>时间</th><th>操作人</th><th>归档</th><th>期间</th><th class="num">关系</th><th class="num">测试</th><th class="num">凭证</th><th class="num">附件</th></tr></thead>
        <tbody>${(DB.restoreRecords || []).map((r) => `
          <tr class="no-hover">
            <td class="muted">${esc(r.createdAt)}</td><td>${esc(r.createdBy)}</td><td class="mono" style="font-size:11px">${esc(r.archiveId || "")}</td>
            <td>${esc(r.period || "")}</td><td class="num">${r.relations}</td><td class="num">${r.tests}</td>
            <td class="num">${r.entries}</td><td class="num">${r.attachments}</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="8" class="muted">暂无恢复记录；导入审计包并执行恢复后显示。</td></tr>'}</tbody>
      </table></div>
    </div>
    <div class="card mb-16">
      <div class="card-head"><h2>审计包归档</h2><span class="sub">${(DB.auditArchives || []).length} 条</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>时间</th><th>类型</th><th>期间</th><th>关系</th><th>文件</th><th>操作人</th><th>操作</th></tr></thead>
        <tbody>${(DB.auditArchives || []).map((r) => `
          <tr class="no-hover">
            <td class="muted">${esc(r.importedAt)}</td><td>${esc(r.packageType)}</td><td>${esc(r.period || "")}</td>
            <td>${esc(r.relationId || "")}</td><td class="muted" style="font-size:11px">${esc(r.filename || "")}</td>
            <td>${esc(r.importedBy)}</td>
            <td style="white-space:nowrap"><button class="btn btn-ghost btn-sm" data-action="download-audit-archive" data-id="${r.id}">下载</button><button class="btn btn-ghost btn-sm" data-action="download-restore-diff-xlsx" data-id="${r.id}">差异 Excel</button><button class="btn btn-ghost btn-sm" data-action="download-restore-diff-docx" data-id="${r.id}">差异 Word</button><button class="btn btn-ghost btn-sm" data-action="download-restore-report-xlsx" data-id="${r.id}">报告 Excel</button><button class="btn btn-ghost btn-sm" data-action="download-restore-report-docx" data-id="${r.id}">报告 Word</button><button class="btn btn-primary btn-sm" data-action="restore-audit-archive" data-id="${r.id}">恢复</button></td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无审计包归档；导入并校验审计包后留下记录。</td></tr>'}</tbody>
      </table></div>
    </div>
    <div class="card mb-16">
      <div class="card-head"><h2>审计包哈希存证</h2><span class="sub">${(DB.auditRegistry || []).length} 条</span></div>
      <div class="table-wrap"><table class="table">
        <thead><tr><th>时间</th><th>类型</th><th>范围</th><th>期间</th><th>文件</th><th>操作人</th><th>哈希</th></tr></thead>
        <tbody>${(DB.auditRegistry || []).map((r) => `
          <tr class="no-hover">
            <td class="muted">${esc(r.createdAt)}</td>
            <td>${esc(r.packageType)}</td><td>${esc(r.scope || "")}</td><td>${esc(r.period || "")}</td>
            <td class="muted" style="font-size:11px">${esc(r.filename || "")}</td>
            <td>${esc(r.createdBy)}</td>
            <td class="mono" style="font-size:10px">${esc((r.packageHash || "").slice(0, 16))}…</td>
          </tr>`).join("") || '<tr class="no-hover"><td colspan="7" class="muted">暂无审计包存证；导出或导入审计包后生成存证。</td></tr>'}</tbody>
      </table></div>
    </div>
    <div class="card">
      <div class="card-head"><h2>操作日志</h2><span class="sub">${state.logs.length} 条 · 不可篡改</span></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>说明</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
  }

  /* ---------------- wizard ---------------- */

  function draftChecks() {
    const exp = DB.exposures.find((e) => e.id === state.draft.exposureId);
    const notional = Number(state.draft.notional);
    const ratio = exp && notional ? notional / exp.amount : 0;
    const items = [
      { key: "tool", label: "套期工具符合条件", ok: state.draft.type !== "签出期权", note: state.draft.type === "签出期权" ? "签出期权不得作为套期工具，仅购入期权可用于套保" : "以公允价值计量且其变动计入当期损益的衍生工具" },
      { key: "item", label: "被套期项目符合条件", ok: !!exp, note: exp ? exp.kind + "，可单独识别并可靠计量" : "尚未选择敞口" },
      { key: "doc", label: "书面指定文件", ok: !!exp, note: "提交后自动生成指定备忘录，双人复核" },
      { key: "econ", label: "经济关系成立", ok: !!exp, note: exp ? "工具与项目面临同一被套期风险，方向相反" : "待选择敞口后判断" },
      { key: "credit", label: "信用风险不占主导", ok: !!exp, note: "对手方为 AA 级以上金融机构" },
      { key: "ratio", label: "套期比率合理", ok: !!exp && ratio >= 0.8 && ratio <= 1.25, warn: !exp || ratio < 0.8, note: exp ? `当前比率 ${ratio.toFixed(2)}，内控区间 0.80–1.25` : "待选择敞口并填写名义金额 / 数量" },
    ];
    return { exp, notional, ratio, items };
  }

  function renderNew() {
    const d = state.draft;
    const { exp, ratio, items } = draftChecks();

    const steps = `
      <div class="stepper">
        <div class="step ${d.step === 1 ? "active" : "done"}"><span class="n">1</span>选择敞口</div>
        <span class="step-line"></span>
        <div class="step ${d.step === 2 ? "active" : d.step > 2 ? "done" : ""}"><span class="n">2</span>指定工具</div>
        <span class="step-line"></span>
        <div class="step ${d.step === 3 ? "active" : ""}"><span class="n">3</span>校验与提交</div>
      </div>`;

    let content = "";

    if (d.step === 1) {
      const isFV = d.hedgeType === "fair_value";
      const typeSwitch = `
        <div style="display:flex;gap:8px;margin-bottom:14px">
          <button class="chip" style="${!isFV ? "background:#0f172a;color:#fff" : ""}" data-action="pick-hedge-type" data-type="cash_flow">现金流量套期</button>
          <button class="chip" style="${isFV ? "background:#0f172a;color:#fff" : ""}" data-action="pick-hedge-type" data-type="fair_value">公允价值套期</button>
        </div>
        <div class="hint" style="margin-bottom:10px">${isFV ? "公允价值套期针对已确认资产或负债，例如存货、借款。" : "现金流量套期针对预期交易或确定承诺。"}</div>`;
      const rows = DB.exposures
        .filter((e) => {
          const open = !e.relationId || e.status === "部分套保";
          const recognized = e.kind && e.kind.indexOf("已确认") === 0;
          return open && (isFV ? recognized : !recognized);
        })
        .map(
          (e) => `
        <div class="pick-row ${d.exposureId === e.id ? "selected" : ""}" data-action="pick-exposure" data-id="${e.id}">
          <span class="radio"></span>
          <div class="main"><div class="t">${e.desc}</div><div class="s">${e.ref} · ${e.kind} · ${e.date}</div></div>
          <div class="r">${e.amountLabel}<div class="s" style="font-size:11px;color:var(--muted);margin-top:2px">已套保 ${Math.round(e.hedgedPct * 100)}%</div></div>
        </div>`
        )
        .join("");
      content = `
        ${typeSwitch}
        <div style="display:flex;flex-direction:column;gap:9px">${rows}</div>
        <div class="hint mt-16">只列出未套保或部分套保的敞口，未做内部交易抵销。</div>`;
    }

    if (d.step === 2) {
      content = `
      <div class="field">
        <label>工具类型</label>
        <select id="f-type">
          ${(d.hedgeType === "fair_value" ? ["互换", "期货", "远期", "买入期权"] : ["远期", "买入期权", "互换", "期货"]).map((t) => `<option ${d.type === t ? "selected" : ""}>${t}</option>`).join("")}
        </select>
      </div>
      <div class="field">
        <label>名义金额 / 数量（原币）</label>
        <input id="f-notional" type="number" value="${d.notional}" placeholder="例如 2400000">
      </div>
      <div class="field">
        <label>价格条款</label>
        <input id="f-rate" type="text" value="${esc(d.rate)}" placeholder="例如 7.0850 或 固定 3.20%">
      </div>
      <div class="field">
        <label>对手方</label>
        <select id="f-cp">
          ${["中国银行宁波分行", "中国工商银行", "招商银行", "国泰君安期货"].map((c) => `<option ${d.counterparty === c ? "selected" : ""}>${c}</option>`).join("")}
        </select>
      </div>
      ${
        d.hedgeType === "fair_value"
          ? `<div class="field"><label>摊销年利率（可选，5% 填 0.05）</label><input id="f-amort-rate" type="text" value="${esc(d.amortRate)}" placeholder="仅摊余成本项目填写"></div>
             <div class="field"><label>摊销月数（可选）</label><input id="f-amort-months" type="number" min="1" max="360" value="${esc(d.amortMonths)}" placeholder="例如 12"></div>`
          : ""
      }
      <div class="hint">按准则口径，指定比例应等于实际套保数量之比，不得为规避无效部分人为设定比率。</div>`;
    }

    if (d.step === 3) {
      content = `
      <dl class="def-list" style="grid-template-columns:110px 1fr">
        <dt>套期类型</dt><dd>${d.hedgeType === "fair_value" ? "公允价值套期" : "现金流量套期"}</dd>
        <dt>被套期项目</dt><dd>${exp.desc}（${exp.ref}）</dd>
        <dt>项目性质</dt><dd>${exp.kind}</dd>
        <dt>名义规模</dt><dd>${exp.amountLabel}</dd>
        <dt>套期工具</dt><dd>${d.type}，名义 ${Number(d.notional).toLocaleString("zh-CN")} ${exp.currency}</dd>
        <dt>价格条款</dt><dd>${esc(d.rate) || "—"}</dd>
        <dt>对手方</dt><dd>${d.counterparty}</dd>
        <dt>套期比率</dt><dd>${ratio.toFixed(2)}</dd>
        <dt>被套期风险</dt><dd>${exp.risk}</dd>
      </dl>
      <div class="divider"></div>
      <div class="hint">提交后系统生成关系档案与指定备忘录草稿，状态为待复核；复核通过前不生成会计分录。</div>`;
    }

    const checkItems = items
      .map(
        (c) => `
      <div class="check ${c.ok ? "ok" : c.warn ? "warn" : "no"}">
        <span class="dot">${c.ok ? ICON.check : c.warn ? ICON.alert : ICON.x}</span>
        <div><div class="t">${c.label}</div><div class="d">${c.note}</div></div>
      </div>`
      )
      .join("");

    const canNext = d.step === 1 ? !!d.exposureId : true;

    return `
    <div class="page-head">
      <div><h1>新建套期关系</h1><p>按准则四道门逐项校验，提交即生成档案与备忘录。</p></div>
      <div class="actions"><button class="btn btn-ghost" data-action="back-relations">取消</button></div>
    </div>
    ${steps}
    <div class="grid-2">
      <div class="card">
        <div class="card-head"><h2>${d.step === 1 ? "选择被套期敞口" : d.step === 2 ? "指定套期工具" : "确认并提交"}</h2></div>
        <div class="card-body">${content}</div>
        <div style="display:flex;justify-content:space-between;padding:14px 20px;border-top:1px solid var(--line-soft)">
          <button class="btn btn-ghost" data-action="prev-step" ${d.step === 1 ? "disabled" : ""}>上一步</button>
          ${
            d.step < 3
              ? `<button class="btn btn-primary" data-action="next-step" ${canNext ? "" : "disabled"}>下一步</button>`
              : `<button class="btn btn-primary" data-action="submit-relation">提交待复核</button>`
          }
        </div>
      </div>
      <div class="card" style="align-self:start">
        <div class="card-head"><h2>准则校验</h2><span class="sub">CAS 24 第十五、十六条</span></div>
        <div class="card-body">
          ${d.recommend ? `<div class="check ok" style="margin-bottom:10px">
            <span class="dot">${ICON.check}</span>
            <div><div class="t">系统建议：${d.recommend.hedgeTypeLabel} · ${d.recommend.methodLabel}</div>
            <div class="d">${d.recommend.rationale.join("；")}${d.recommend.cautions.length ? "；注意：" + d.recommend.cautions.join("；") : ""}</div></div>
          </div>` : ""}
          <div class="check-list">${checkItems}</div>
        </div>
      </div>
    </div>`;
  }

  /* ---------------- chat ---------------- */

  function pushBot(html, tool, cite) {
    state.chat.push({ role: "bot", html, tool, cite });
  }

  function renderChat() {
    const body = $("#chat-body");
    if (!body) return;
    const html = state.chat
      .map((m) => {
        if (m.role === "user") return `<div class="msg user">${esc(m.text)}</div>`;
        if (m.role === "typing") return `<div class="msg bot" style="color:var(--muted)">正在查询账簿或生成解读…</div>`;
        return `<div class="msg bot">${m.html}${m.tool ? `<div class="tool">${m.tool}</div>` : ""}${m.cite ? `<div class="cite">${m.cite}</div>` : ""}</div>`;
      })
      .join("");
    body.innerHTML = html;
    body.scrollTop = body.scrollHeight;
  }

  const topics = [
    ["memo", /备忘|底稿|文档|复核说明/, "起草复核备忘录"],
    ["disclosure", /披露|附注/, "起草披露说明"],
    ["journal", /凭证|分录|借贷|借方|贷方|做账|记账/, "核对凭证"],
    ["reserve", /储备|准备金|综合收益|无效|损益/, "储备与无效部分"],
    ["alerts", /预警|风险提示|异常|诊断|到期/, "检查预警"],
    ["test", /关系|有效|测试|终止|再平衡|抵销|抵消|比率|复核/, "解释有效性"]
  ];
  function sourceLink(id,tab,label) {
    return `<a class="assistant-source" data-action="close-assistant" href="#/relation/${encodeURIComponent(id)}/${tab}">${esc(label)} ↗</a>`;
  }
  function showAnswer(row) {
    const title = topics.find(t=>t[0]===row.topic)[2];
    const ai = row.analysis;
    const u = ai?.usage;
    const note = ai ? `<p class="assistant-prose"><b>${u.test?"本机接口测试":"AI · 待复核"}</b><br>${esc(ai.text)}</p>` : "";
    const evidence = row.lines.map(x=>`<li>${esc(x.label)}　${sourceLink(row.id,x.tab,x.value)}</li>`).join("");
    const guide = row.topic==="memo" || row.topic==="disclosure"
      ? `<p>${ai?"本段供人工修改，未写入账簿。":"已列出本机底稿。勾选 AI 解读可起草文字。"} ${sourceLink(row.id,"docs","打开指定文件")}</p>` : "";
    const trace = u ? ` · ${esc(u.model)} · ${u.attempts} 次 · ${u.tokens??"未返回"} Token · ${(u.elapsed_ms/1000).toFixed(1)} 秒` : " · 本机查询";
    pushBot(`<strong>${title}</strong><p>${esc(row.title)} · ${esc(row.id)}</p><p>本机测试结论　${sourceLink(row.id,"effectiveness",row.conclusion)}</p>${note}<ul>${evidence}</ul>${guide}`,
      esc(row.tools.join(" + "))+trace, u ? "响应编号 "+esc(u.calls.map(c=>c.id||"未返回").join("、")) : "");
  }

  async function sendMessage(text,localOnly=false) {
    const msg = text.trim();
    if (!msg || state.thinking) return;
    const selector = $("#assistant-relation");
    const explicit = state.relations.find(r=>msg.includes(r.id));
    const id = explicit?.id || selector.value;
    const topic = topics.find(t=>t[1].test(msg));
    const online = !localOnly && $("#assistant-ai").checked;
    state.chat.push({role:"user",text:msg});
    const help = html=>{pushBot(html);renderChat();};
    if (/过账|执行|批准|驳回|直接终止|代我|删除|代办/.test(msg)) return help("助手只读。请在对应业务页面按权限操作。");
    if (/新建|如何指定/.test(msg)) return help('在「套期关系」新建关系，选择敞口、填写工具条款，校验后再提交人工复核。');
    if (/准则|条款/.test(msg)) return help("请在对应关系的档案核实适用准则及指定文件。助手不提供独立准则认定。"+(id?sourceLink(id,"archive","查看关系档案"):""));
    if (!topic) return help("请按下方主题提问。系统只处理本页套期关系的查询与复核。");
    if (!id || (!explicit && /H-[A-Z0-9_]+-/i.test(msg))) return help("请先在上方选择可见的套期关系。");
    if (explicit) selector.value=id;
    if (!state.online) {
      const r=byId(id);
      if (!r) return help("当前未连接账簿。");
      return help(`静态样例 · ${esc(r.id)}<p>${esc(r.tests?.[0]?.conclusion||"暂无测试")} · ${sourceLink(id,"effectiveness","查看测试")}</p><p>${sourceLink(id,"accounting","查看计量和凭证")}</p>`);
    }
    if (online && !window.confirm("向 DeepSeek 发送预设任务「"+topic[2]+"」、工具类别、测试状态和诊断类别，按调用计费。问题原文、企业名、编号、金额与凭证留在本机。继续吗？")) return help("已取消，未调用模型。");
    state.thinking=true;
    state.chat.push({role:"typing"});
    renderChat();
    const controls=$$("#drawer select, #drawer input, #drawer button:not([data-action='close-assistant'])");
    controls.forEach(el=>el.disabled=true);
    try {
      const row=await window.HAAApi.post("/api/assistant",{id,topic:topic[0],online});
      if (row.id!==id || Boolean(row.analysis)!==online) throw Error("答复与本次请求不匹配");
      showAnswer(row);
    } catch(err) {
      pushBot(esc(err.message||"查询失败")+"。未执行账务操作。");
    } finally {
      state.chat=state.chat.filter(m=>m.role!=="typing");
      controls.forEach(el=>el.disabled=false);
      state.thinking=false;
      renderChat();
    }
  }

  function openAssistant(prefill) {
    const sel=$("#assistant-relation");
    if (!state.thinking) {
      const id=state.relId || sel.value;
      sel.replaceChildren(...state.relations.map(r=>new Option((r.instrument?.desc||r.name)+" · "+r.id,r.id)));
      if (byId(id)) sel.value=id;
      if (state.relations.length>1 && !byId(id)) sel.add(new Option("请选择要复核的关系","",true,true),0);
    }
    state.chatOpen = true;
    $("#drawer").classList.add("is-open");
    $("#drawer").setAttribute("aria-hidden", "false");
    $("#scrim").classList.add("is-open");
    if (prefill) sendMessage(prefill,true);
    setTimeout(() => $("#chat-input") && $("#chat-input").focus(), 260);
  }

  function closeAssistant() {
    state.chatOpen = false;
    $("#drawer").classList.remove("is-open");
    $("#drawer").setAttribute("aria-hidden", "true");
    $("#scrim").classList.remove("is-open");
  }

  /* ---------------- helpers ---------------- */

  let toastTimer = null;
  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
  }

  function download(name, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast("已导出 " + name);
  }

  function addLog(action, target, detail) {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    state.logs.unshift({
      time: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`,
      user: "陈可",
      action,
      target,
      detail,
    });
  }

  /* ---------------- router ---------------- */

  function parseHash() {
    const raw = location.hash.replace(/^#\/?/, "");
    if (!raw) return { view: "dashboard", id: null };
    const parts = raw.split("/");
    return { view: parts[0] || "dashboard", id: parts[1] ? decodeURIComponent(parts[1]) : null, tab: parts[2] || null };
  }

  function setCrumbs(view, id) {
    const map = {
      dashboard: ["工作台"],
      inbox: ["工作台", "待办"],
      exposures: ["工作台", "敞口池"],
      relations: ["工作台", "套期关系"],
      consolidation: ["工作台", "主体汇总"],
      disclosure: ["工作台", "披露包"],
      close: ["工作台", "期末关账"],
      quality: ["工作台", "数据质量"],
      settings: ["工作台", "系统设置"],
      audit: ["工作台", "审计轨迹"],
      new: ["工作台", "套期关系", "新建关系"],
      relation: ["工作台", "套期关系", id],
    };
    const parts = map[view] || ["工作台"];
    $("#crumbs").innerHTML = parts
      .map((p, i) => (i === parts.length - 1 ? `<strong>${esc(p)}</strong>` : `<span class="crumb-root">${esc(p)}</span><span class="sep">/</span>`))
      .join("");
  }

  function render() {
    const { view, id, tab } = parseHash();
    if (view === "scenarios" || view === "group-scenarios") {
      location.replace("#/dashboard");
      return;
    }
    state.view = view;
    state.relId = id;
    if (view === "relation" && tab) state.tab = tab;

    let html = "";
    if (view === "dashboard") html = renderDashboard();
    else if (view === "inbox") html = renderInbox();
    else if (view === "exposures") html = renderExposures();
    else if (view === "relations") html = renderRelations();
    else if (view === "relation") html = renderRelation(id);
    else if (view === "scenarios") html = renderScenarios();
    else if (view === "group-scenarios") html = renderGroupScenarios();
    else if (view === "consolidation") html = renderConsolidation();
    else if (view === "disclosure") html = renderDisclosure();
    else if (view === "close") html = renderClose();
    else if (view === "quality") html = renderQuality();
    else if (view === "settings") html = renderSettings();
    else if (view === "audit") html = renderAudit();
    else if (view === "new") html = renderNew();
    else html = renderDashboard();

    $("#view").innerHTML = html;
    if (view === "consolidation") simplifyConsolidationView();
    if (view === "dashboard" && !hasGroupConsolidationContext()) {
      $$("#view .card").filter((el) => (el.querySelector("h2")?.textContent || "").trim() === "主体汇总").forEach((el) => el.remove());
    }
    syncGroupConsolidationNav();

    const routeKey = view + "/" + (id || "");
    if (state.routeKey !== routeKey) {
      state.routeKey = routeKey;
      window.scrollTo(0, 0);
    }

    const navView = view === "relation" ? "relations" : view;
    $$(".nav-item").forEach((a) => a.classList.toggle("active", a.dataset.view === navView));
    $$(".topbar-link").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
    setCrumbs(view, id);
    if (DB.meta) {
      const info = $(".period-card");
      if (info) {
        info.querySelector("strong").textContent = DB.meta.period || "—";
        info.querySelector("em").textContent = DB.meta.asOf ? "截至 " + DB.meta.asOf : "";
      }
    }
  }

  /* ---------------- actions ---------------- */

  document.addEventListener("click", function (e) {
    if (e.target && e.target.id === "modal") {
      closeModal();
      return;
    }
    const t = e.target.closest("[data-action]");
    if (!t) return;
    const action = t.dataset.action;

    if (action === "open-relation") {
      const id = t.dataset.id;
      if (!id) return;
      state.tab = "archive";
      location.hash = "#/relation/" + id;
    } else if (action === "new-relation") {
      state.draft = { step: 1, exposureId: null, type: "远期", notional: "", rate: "", counterparty: "中国银行宁波分行" };
      if (t.dataset.id) state.draft.exposureId = t.dataset.id;
      location.hash = "#/new";
    } else if (action === "back-relations") {
      location.hash = "#/relations";
    } else if (action === "tab") {
      state.tab = t.dataset.tab;
      if (state.tab === "lineage" && state.online) {
        state.lineage = null; state.lineageFor = null; state.lineageError = null;
      }
      render();
    } else if (action === "filter") {
      state.filter = t.dataset.filter;
      render();
    } else if (action === "clear-relation-filters") {
      state.filter = "all";
      state.entityFilter = "";
      state.search = "";
      const search = $("#global-search");
      if (search) search.value = "";
      render();
    } else if (action === "save-ineffective-analysis") {
      const rid = t.dataset.id;
      const causeCodes = $$(".ineff-cause:checked").map((el) => el.value);
      const note = ($("#ineffective-note")?.value || "").trim();
      const decision = $("#ineffective-decision")?.value || "";
      const evidence = ($("#ineffective-evidence")?.value || "").trim();
      if (!causeCodes.length) { toast("请至少选择一项无效原因"); return; }
      if (!note) { toast("请填写无效原因分析说明"); return; }
      window.HAAApi.post(`/api/relations/${rid}/ineffective-analysis`, { causeCodes, note, decision, evidence })
        .then(() => refreshFromApi().then(() => toast("无效原因分析已保存")))
        .catch((err) => toast(err.message));
    } else if (action === "save-effectiveness-method") {
      const rid = t.dataset.id;
      const method = $("#effectiveness-method")?.value || "";
      const reason = ($("#effectiveness-method-reason")?.value || "").trim();
      if (!reason) { toast("请填写选择或调整方法的依据"); return; }
      window.HAAApi.post(`/api/relations/${rid}/effectiveness-method`, { method, reason })
        .then(() => refreshFromApi().then(() => toast("有效性评估方法已保存，请重新运行测试")))
        .catch((err) => toast(err.message));
    } else if (action === "run-test") {
      const rid = t.dataset.id;
      if (state.online) {
        window.HAAApi.post(`/api/relations/${rid}/test`)
          .then(() => refreshFromApi())
          .then(() => toast("测试完成，结论已写入底稿"))
          .catch((err) => toast("测试失败：" + err.message));
        return;
      }
      const r = byId(rid);
      if (!r) return;
      r.tests.unshift({
        date: "2026-12-31",
        method: r.method.split(" + ")[0],
        offset: r.valuation.offset,
        r2: 0.98,
        conclusion: r.status === "warning" ? "需再平衡" : "有效",
      });
      addLog("运行有效性测试", r.id, `抵销比率 ${pct(r.valuation.offset)}，结论${r.status === "warning" ? "需再平衡" : "有效"}`);
      toast("测试完成，结论已记录到底稿");
      render();
    } else if (action === "refresh-market") {
      window.HAAApi.post("/api/market/refresh")
        .then((res) => refreshFromApi().then(() => toast(`行情已更新：${res.market.source} ${res.market.as_of}`)))
        .catch((err) => toast(err.message));
    } else if (action === "revalue") {
      const id = t.dataset.id;
      window.HAAApi.post(`/api/relations/${id}/revalue`)
        .then(() => refreshFromApi())
        .then(() => toast("已按市场数据重估"))
        .catch((err) => toast(err.message));
    } else if (action === "export-entries") {
      const id = t.dataset.id;
      window.HAAApi.download(`/api/relations/${id}/entries/export`, `凭证_${id}.csv`)
        .then((res) => toast(res.warnings ? `已导出，${res.warnings} 行科目编码为空` : "已导出凭证"))
        .catch((err) => toast(err.message));
    } else if (action === "rebalance") {
      const r = byId(t.dataset.id);
      const side = window.confirm("调整套期工具数量？\n确定 = 调工具，取消 = 调被套期项目") ? "instrument" : "hedged";
      const current = side === "instrument" ? r.instrument.notional : r.hedged.amount;
      const value = window.prompt("输入新的名义金额", String(current));
      if (!value) return;
      const reason = window.prompt("再平衡原因", "比率失衡") || "";
      window.HAAApi.post(`/api/relations/${r.id}/rebalance`, { side: side, newNotional: Number(value), reason: reason })
        .then(() => refreshFromApi())
        .then(() => toast("再平衡已完成，备忘录待复核"))
        .catch((err) => toast(err.message));
    } else if (action === "terminate") {
      openTerminate(byId(t.dataset.id));
    } else if (action === "custom-scenario") {
      openCustomScenario();
    } else if (action === "run-scenario") {
      window.HAAApi.post("/api/scenarios", { code: t.dataset.code })
        .then((data) => { state.scenario = data; render(); })
        .catch((err) => toast(err.message));
    } else if (action === "run-group-scenario") {
      window.HAAApi.post("/api/scenarios/group", { code: t.dataset.code })
        .then((data) => { state.groupScenario = data; render(); })
        .catch((err) => toast(err.message));
    } else if (action === "save-scenario-settings") {
      window.HAAApi.post("/api/settings/scenario", {
        reservePct: Number($("#sc-reserve").value) / 100,
        exposurePct: Number($("#sc-exposure").value) / 100,
        translationAbs: Number($("#sc-translation").value),
      })
        .then(() => refreshFromApi().then(() => toast("情景阈值已保存")))
        .catch((err) => toast(err.message));
    } else if (action === "save-reporting-period") {
      const periodStart = $("#reporting-start").value;
      const periodEnd = $("#reporting-end").value;
      const period = $("#reporting-label").value.trim();
      window.HAAApi.post("/api/settings/period", { periodStart, periodEnd, period })
        .then(() => refreshFromApi().then(() => toast("报告期间已保存")))
        .catch((err) => toast(err.message));
    } else if (action === "save-ratio-policy") {
      const floor = Number($("#ratio-policy-floor").value);
      const cap = Number($("#ratio-policy-cap").value);
      const effectiveFrom = $("#ratio-policy-effective").value || "";
      const reason = $("#ratio-policy-reason").value.trim();
      if (!Number.isFinite(floor) || !Number.isFinite(cap)) { toast("内控下限和上限必须是数字"); return; }
      if (!(floor > 0 && floor < 1 && cap > 1 && cap > floor)) { toast("内控区间应满足 0 < 下限 < 1 < 上限"); return; }
      if (!reason) { toast("请填写设置依据或修改原因"); return; }
      window.HAAApi.post("/api/settings/ratio-policy", { floor, cap, effectiveFrom, reason })
        .then(() => refreshFromApi().then(() => toast("套期比率内控区间已保存，新版本已生效")))
        .catch((err) => toast(err.message));
    } else if (action === "save-approval-threshold") {
      const value = Number($("#approval-threshold").value);
      window.HAAApi.post("/api/settings/approval", { dualThreshold: value })
        .then(() => refreshFromApi().then(() => toast("审批阈值已保存")))
        .catch((err) => toast(err.message));
    } else if (action === "set-mode") {
      const target = t.dataset.mode;
      if (target === DB.mode) return;
      const targetLabel = target === "standalone" ? "独立运行" : "联网运行";
      openFormModal("切换运行模式", `当前：${DB.mode === "standalone" ? "独立运行" : "联网运行"}`, `
        <p style="margin:6px 0;line-height:1.7">切换到<b>${targetLabel}</b>后立即生效，历史数据不变。</p>
        <p class="hint">${target === "standalone"
          ? "切换后：上游数据包导入会关闭，联网刷新行情会关闭，页面使用本地行情快照。"
          : "切换后：允许导入上游数据包，允许联网刷新行情；需要网络可用。"}</p>
      `, "确认切换", function (button) {
        button.disabled = true;
        window.HAAApi.post("/api/mode", { mode: target })
          .then((res) => refreshFromApi().then(() => { closeModal(); toast(`已切换为${res.label}`); }))
          .catch((err) => { button.disabled = false; toast(err.message); });
      });
    } else if (action === "new-user") {
      openFormModal("新增用户", "创建账号并分配角色和数据范围", `
        <label class="modal-field">用户名<input id="nu-username" type="text" placeholder="例如 lisi"></label>
        <label class="modal-field">姓名<input id="nu-name" type="text" placeholder="例如 李四"></label>
        <label class="modal-field">角色<select id="nu-role">
          <option value="accountant">会计</option><option value="reviewer">复核</option>
          <option value="auditor">审计</option><option value="admin">管理员</option>
        </select></label>
        <label class="modal-field">初始密码（至少 8 位）<input id="nu-password" type="password"></label>
        <div class="modal-field">数据范围（不选表示全部）${entityChecks([])}</div>
      `, "创建", function (button) {
        button.disabled = true;
        window.HAAApi.post("/api/users", {
          username: $("#nu-username").value.trim(),
          name: $("#nu-name").value.trim(),
          role: $("#nu-role").value,
          password: $("#nu-password").value,
          entityIds: Array.from(document.querySelectorAll(".scope-check:checked")).map((x) => x.value),
        })
          .then(() => refreshFromApi().then(() => { closeModal(); toast("用户已创建"); }))
          .catch((err) => { button.disabled = false; toast(err.message); });
      });
    } else if (action === "new-entity") {
      openFormModal("新增会计主体", "主体编码自动生成，功能货币默认人民币", `
        <label class="modal-field">主体名称<input id="ne-name" type="text" placeholder="例如 华南子公司"></label>
        <label class="modal-field">功能货币<input id="ne-currency" type="text" value="CNY" maxlength="3"></label>
      `, "创建", function (button) {
        button.disabled = true;
        window.HAAApi.post("/api/entities", {
          name: $("#ne-name").value.trim(), currency: $("#ne-currency").value.trim().toUpperCase(),
        })
          .then(() => refreshFromApi().then(() => { closeModal(); toast("主体已创建"); }))
          .catch((err) => { button.disabled = false; toast(err.message); });
      });
    } else if (action === "reset-password") {
      const id = t.dataset.id;
      openFormModal("重置密码", "重置后该用户所有会话立即失效", `
        <label class="modal-field">新密码（至少 8 位）<input id="rp-password" type="password"></label>
      `, "重置", function (button) {
        button.disabled = true;
        window.HAAApi.post(`/api/users/${id}/password`, { password: $("#rp-password").value })
          .then(() => { closeModal(); toast("密码已重置"); })
          .catch((err) => { button.disabled = false; toast(err.message); });
      });
    } else if (action === "set-scope") {
      const id = t.dataset.id;
      const user = (DB.users || []).find((u) => u.id === id);
      openFormModal("设置数据范围", `${user ? user.name : id} · 不选表示全部主体`, `
        <div class="modal-field">${entityChecks(user ? user.entityIds : [])}</div>
      `, "保存", function (button) {
        button.disabled = true;
        window.HAAApi.post(`/api/users/${id}/entities`, {
          entityIds: Array.from(document.querySelectorAll(".scope-check:checked")).map((x) => x.value),
        })
          .then(() => refreshFromApi().then(() => { closeModal(); toast("数据范围已更新"); }))
          .catch((err) => { button.disabled = false; toast(err.message); });
      });
    } else if (action === "toggle-user") {
      const id = t.dataset.id;
      const activate = t.dataset.active !== "1";
      window.HAAApi.post(`/api/users/${id}/active`, { active: activate })
        .then(() => refreshFromApi().then(() => toast(activate ? "用户已启用" : "用户已停用")))
        .catch((err) => toast(err.message));
    } else if (action === "new-net-investment") {
      openNetInvestment();
    } else if (action === "dispose") {
      openDispose(byId(t.dataset.id));
    } else if (action === "open-amortization") {
      openAmortization(byId(t.dataset.id));
    } else if (action === "edit-relation") {
      openEdit(byId(t.dataset.id));
    } else if (action === "close-modal") {
      closeModal();
    } else if (action === "run-month-end" || action === "dry-run-month-end") {
      const dry = action === "dry-run-month-end";
      window.HAAApi.post("/api/tasks/month-end", { dryRun: dry })
        .then((res) => refreshFromApi().then(() =>
          toast(dry ? `试运行完成：将生成 ${res.steps.filter((s) => s.status === "planned").length} 份草稿` : `任务完成：生成 ${res.summary.generated} 份草稿，${res.summary.blockers} 项阻断`)))
        .catch((err) => toast(err.message));
    } else if (action === "run-evaluation") {
      window.HAAApi.post("/api/evaluation/run")
        .then((res) => toast(`评测通过 ${res.passed}/${res.total}，通过率 ${Math.round(res.rate * 100)}%`))
        .catch((err) => toast(err.message));
    } else if (action === "refresh-quality") {
      refreshFromApi().then(() => toast("数据质量已刷新"));
    } else if (action === "valuation-template") {
      window.HAAApi.download("/api/valuations/template", "估值导入模板.csv").catch((err) => toast(err.message));
    } else if (action === "export-all-bundles") {
      window.HAAApi.post("/api/bundles/export", {})
        .then((data) => { downloadJson(data, "HEDGE-ALL.json"); toast("会计包已导出"); })
        .catch((err) => toast(err.message));
    } else if (action === "bundle-sample") {
      window.HAAApi.download("/api/bundles/sample", "upstream-package.synthetic.json").catch((err) => toast(err.message));
    } else if (action === "export-bundle") {
      window.HAAApi.post("/api/bundles/export", { relationIds: [t.dataset.id] })
        .then((data) => { downloadJson(data, `HEDGE-${t.dataset.id}.json`); toast("会计包已导出"); })
        .catch((err) => toast(err.message));
    } else if (action === "instrument-template") {
      window.HAAApi.download("/api/instruments/template", "合约导入模板.csv").catch((err) => toast(err.message));
    } else if (action === "exposure-template") {
      window.HAAApi.download("/api/exposures/template", "敞口导入模板.csv").catch((err) => toast(err.message));
    } else if (action === "gl-template") {
      window.HAAApi.download("/api/gl/template", "总账导入模板.csv").catch((err) => toast(err.message));
    } else if (action === "export-memo-batch") {
      window.HAAApi.download("/api/memos/batch.zip", "指定备忘录批量.zip")
        .then(() => toast("批量备忘录已导出"))
        .catch((err) => toast(err.message));
    } else if (action === "export-period-audit-split") {
      window.HAAApi.download("/api/audit/period-package-by-entity.zip", `期间审计包_按主体_${DB.closing ? DB.closing.period : ""}.zip`)
        .catch((err) => toast(err.message));
    } else if (action === "export-group-audit-split") {
      window.HAAApi.download("/api/audit/group-package-by-entity.zip", `集团审计包_按主体_${DB.consolidation ? DB.consolidation.period : ""}.zip`)
        .catch((err) => toast(err.message));
    } else if (action === "export-period-audit-zip") {
      window.HAAApi.download("/api/audit/period-package.zip", `期间审计包_${DB.closing ? DB.closing.period : ""}.zip`)
        .catch((err) => toast(err.message));
    } else if (action === "compare-consolidation-report") {
      const reports = DB.consolidationReports || [];
      const right = reports.find((r) => r.id === t.dataset.id);
      const left = reports.find((r) => r.version === (right ? right.version - 1 : -1));
      if (!left) return;
      window.HAAApi.post("/api/consolidation/reports/compare", { leftId: left.id, rightId: right.id })
        .then((res) => {
          const metrics = (res.metrics || []).map((m) => `<tr><td>${esc(m.label)}</td><td class="num">${fmt0(m.left)}</td><td class="num">${fmt0(m.right)}</td><td class="num">${fmt0(m.delta)}</td></tr>`).join("");
          const entities = (res.entities || []).map((e) => `<tr><td>${esc(e.name)}</td><td class="num">${fmt0(e.reserveLeft)}</td><td class="num">${fmt0(e.reserveRight)}</td><td class="num">${fmt0(e.reserveDelta)}</td></tr>`).join("");
          openFormModal("合并报表版本对比", `v${res.left.version} → v${res.right.version}`, `
            <div class="table-wrap"><table class="table"><thead><tr><th>指标</th><th class="num">基准</th><th class="num">对比</th><th class="num">变动</th></tr></thead><tbody>${metrics}</tbody></table></div>
            <div class="hint" style="margin-top:12px">按主体储备变动</div>
            <div class="table-wrap"><table class="table"><thead><tr><th>主体</th><th class="num">基准</th><th class="num">对比</th><th class="num">变动</th></tr></thead><tbody>${entities}</tbody></table></div>
            <div style="display:flex;gap:8px;margin-top:12px"><button class="btn btn-ghost btn-sm" data-action="download-consolidation-compare-xlsx" data-left="${left.id}" data-right="${right.id}">导出差异 Excel</button><button class="btn btn-ghost btn-sm" data-action="download-consolidation-compare-docx" data-left="${left.id}" data-right="${right.id}">导出差异 Word</button></div>
          `, "关闭", function () { closeModal(); });
        })
        .catch((err) => toast(err.message));
    } else if (action === "download-consolidation-compare-xlsx" || action === "download-consolidation-compare-docx") {
      const suffix = action.endsWith("docx") ? "docx" : "xlsx";
      window.HAAApi.download(`/api/consolidation/reports/compare/${t.dataset.left}/${t.dataset.right}/export.${suffix}`, `合并报表版本差异.${suffix}`)
        .catch((err) => toast(err.message));
    } else if (action === "save-consolidation-report") {
      const note = window.prompt("版本说明", "月度合并报表") || "";
      window.HAAApi.post("/api/consolidation/reports", { note: note })
        .then((res) => refreshFromApi().then(() => toast(`已生成合并报表版本 v${res.version}`)))
        .catch((err) => toast(err.message));
    } else if (action === "download-consolidation-report") {
      window.HAAApi.download(`/api/consolidation/reports/${t.dataset.id}/download`, `合并报表版本_${t.dataset.id}.json`)
        .catch((err) => toast(err.message));
    } else if (action === "export-elimination-xlsx") {
      window.HAAApi.download("/api/consolidation/eliminations/export.xlsx", "多币种合并抵销明细.xlsx")
        .catch((err) => toast(err.message));
    } else if (action === "export-elimination-docx") {
      window.HAAApi.download("/api/consolidation/eliminations/export.docx", "多币种合并抵销明细.docx")
        .catch((err) => toast(err.message));
    } else if (action === "export-consolidation-xlsx") {
      window.HAAApi.download("/api/consolidation/export.xlsx", "合并报表.xlsx")
        .catch((err) => toast(err.message));
    } else if (action === "export-consolidation-docx") {
      window.HAAApi.download("/api/consolidation/export.docx", "合并报表.docx")
        .catch((err) => toast(err.message));
    } else if (action === "export-group-audit-zip") {
      window.HAAApi.download("/api/audit/group-package.zip", `集团审计包_${DB.consolidation ? DB.consolidation.period : ""}.zip`)
        .catch((err) => toast(err.message));
    } else if (action === "export-lineage-zip") {
      window.HAAApi.download(`/api/relations/${t.dataset.id}/audit-package.zip`, `审计包_${t.dataset.id}.zip`)
        .then(() => toast("审计包 ZIP 已导出"))
        .catch((err) => toast(err.message));
    } else if (action === "download-restore-diff-xlsx" || action === "download-restore-diff-docx") {
      const suffix = action.endsWith("docx") ? "docx" : "xlsx";
      window.HAAApi.download(`/api/audit/archives/${t.dataset.id}/restore-diff.${suffix}`, `恢复差异_${t.dataset.id}.${suffix}`)
        .catch((err) => toast(err.message));
    } else if (action === "download-restore-report-xlsx" || action === "download-restore-report-docx") {
      const suffix = action.endsWith("docx") ? "docx" : "xlsx";
      window.HAAApi.download(`/api/audit/archives/${t.dataset.id}/restore-report.${suffix}`, `审计包恢复报告_${t.dataset.id}.${suffix}`)
        .catch((err) => toast(err.message));
    } else if (action === "restore-audit-archive") {
      const archiveId = t.dataset.id;
      window.HAAApi.post(`/api/audit/archives/${archiveId}/restore`, { apply: false })
        .then((preview) => {
          const rows = (preview.items || []).map((x) => `<tr><td>${x.action === "create" ? `<input type="checkbox" class="restore-rel" value="${esc(x.relationId)}" checked>` : ""}</td><td>${esc(x.relationId)}</td><td>${esc(x.action)}</td><td>${esc(x.entity || "")}</td><td>${(x.differences || []).length ? `<span class="pill amber">${x.differences.length} 项</span>` : (x.action === "skip" ? '<span class="check-ok">一致</span>' : "—")}</td></tr>`).join("");
          const diffRows = (preview.items || []).flatMap((x) => (x.differences || []).map((d) => `<tr><td>${esc(x.relationId)}</td><td>${esc(d.field)}</td><td>${esc(d.current)}</td><td>${esc(d.package)}</td></tr>`)).join("");
          openFormModal("审计包恢复业务数据", `仅创建缺失关系，不覆盖现有数据 · 可恢复 ${preview.summary.create} 条 · 有差异 ${preview.summary.withDifferences || 0} 条`, `
            <div class="table-wrap"><table class="table"><thead><tr><th>选择</th><th>关系</th><th>动作</th><th>主体</th><th>差异</th></tr></thead><tbody>${rows}</tbody></table></div>
            <div class="hint" style="margin-top:8px">跳过 ${preview.summary.skip} 条 · 不支持 ${preview.summary.unsupported} 条</div>
            ${diffRows ? `<div class="hint" style="margin-top:12px">差异明细（当前值 / 审计包值）</div><div class="table-wrap"><table class="table"><thead><tr><th>关系</th><th>字段</th><th>当前值</th><th>审计包值</th></tr></thead><tbody>${diffRows}</tbody></table></div>` : ""}
          `, "确认恢复", function (button) {
            const ids = $$(".restore-rel:checked").map((x) => x.value);
            if (!ids.length) { toast("请至少选择一条关系"); return; }
            button.disabled = true;
            window.HAAApi.post(`/api/audit/archives/${archiveId}/restore`, { apply: true, relationIds: ids })
              .then((res) => refreshFromApi().then(() => { closeModal(); toast(`已恢复 ${res.summary.created} 条关系，测试 ${res.summary.tests} 条，凭证 ${res.summary.entries} 张，储备 ${res.summary.reserveRows} 行，附件 ${res.summary.attachments} 个，审批 ${res.summary.approvals} 条`); }))
              .catch((err) => { button.disabled = false; toast(err.message); });
          });
        })
        .catch((err) => toast(err.message));
    } else if (action === "filter-restore-records") {
      const filters = { archiveId: $("#rr-archive").value, period: $("#rr-period").value.trim(),
        createdBy: $("#rr-user").value.trim(), dateFrom: $("#rr-from").value, dateTo: $("#rr-to").value };
      state.restoreFilters = filters;
      const query = Object.entries(filters).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
      window.HAAApi.get(`/api/audit/restore-records${query ? "?" + query : ""}`)
        .then((rows) => { DB.restoreRecords = rows; render(); toast(`已筛选 ${rows.length} 条恢复记录`); })
        .catch((err) => toast(err.message));
    } else if (action === "reset-restore-records") {
      state.restoreFilters = {};
      window.HAAApi.get("/api/audit/restore-records")
        .then((rows) => { DB.restoreRecords = rows; render(); toast("已重置恢复记录筛选"); })
        .catch((err) => toast(err.message));
    } else if (action === "export-restore-records-xlsx" || action === "export-restore-records-docx") {
      const suffix = action.endsWith("docx") ? "docx" : "xlsx";
      const filters = state.restoreFilters || {};
      const query = Object.entries(filters).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
      window.HAAApi.download(`/api/audit/restore-records/export.${suffix}${query ? "?" + query : ""}`, `审计包恢复记录.${suffix}`)
        .catch((err) => toast(err.message));
    } else if (action === "download-audit-archive") {
      window.HAAApi.download(`/api/audit/archives/${t.dataset.id}/download`, `审计包归档_${t.dataset.id}.json`)
        .catch((err) => toast(err.message));
    } else if (action === "export-period-audit") {
      window.HAAApi.download("/api/audit/period-package", `期间审计包_${DB.closing ? DB.closing.period : ""}.json`)
        .catch((err) => toast(err.message));
    } else if (action === "export-group-audit") {
      window.HAAApi.download("/api/audit/group-package", `集团审计包_${DB.consolidation ? DB.consolidation.period : ""}.json`)
        .catch((err) => toast(err.message));
    } else if (action === "export-period") {
      const period = DB.closing ? DB.closing.period : "";
      window.HAAApi.download(`/api/exports/entries?period=${encodeURIComponent(period)}`, `凭证_${period}.csv`)
        .then((res) => toast(res.warnings ? `已导出，${res.warnings} 行科目编码为空` : "已导出本期凭证"))
        .catch((err) => toast(err.message));
    } else if (action === "reopen-period") {
      const months = (DB.closing && DB.closing.lockedPeriods) || [];
      const label = months.length ? months.join("、") : (DB.closing && DB.closing.period) || "";
      const reason = window.prompt(`将重开已锁定月份：${label}\n请输入重开原因（留空使用默认原因）`, "期末调整");
      if (reason === null) return;
      window.HAAApi.post("/api/closing/reopen", { reason: reason.trim() })
        .then(() => refreshFromApi().then(() => toast("期间已重开")))
        .catch((err) => toast(err.message));
    } else if (action === "close-period") {
      window.HAAApi.post("/api/closing/close")
        .then(() => refreshFromApi())
        .then(() => toast("本期已关账"))
        .catch((err) => toast(err.message));
    } else if (action === "review-document") {
      const id = t.dataset.id;
      window.HAAApi.post(`/api/relations/${id}/document/review`)
        .then(() => refreshFromApi())
        .then(() => toast("文档已复核"))
        .catch((err) => toast(err.message));
    } else if (action === "generate-entries") {
      const id = t.dataset.id;
      window.HAAApi.post(`/api/relations/${id}/entries`)
        .then(() => refreshFromApi())
        .then(() => toast("凭证已生成，状态为草稿"))
        .catch((err) => toast(err.message));
    } else if (action === "review-entries") {
      const id = t.dataset.id;
      window.HAAApi.post(`/api/relations/${id}/entries/review`)
        .then(() => refreshFromApi())
        .then(() => toast("凭证已复核"))
        .catch((err) => toast(err.message));
    } else if (action === "regen-entries") {
      if (state.online) {
        refreshFromApi().then(() => toast("已按最新估值重算"));
        return;
      }
      addLog("重新生成分录", t.dataset.id, "按最新估值重算，借贷平衡");
      toast("已按最新估值重算");
      render();
    } else if (action === "export-memo") {
      window.HAAApi.download(`/api/relations/${t.dataset.id}/memo.docx`, `备忘录_${t.dataset.id}.docx`)
        .then(() => toast("备忘录已导出"))
        .catch((err) => toast(err.message));
    } else if (action === "export-reserve") {
      window.HAAApi.download(`/api/relations/${t.dataset.id}/reserve.csv`, `储备台账_${t.dataset.id}.csv`)
        .then(() => toast("储备台账已导出"))
        .catch((err) => toast(err.message));
    } else if (action === "export-quality") {
      window.HAAApi.download("/api/data-quality/export", "数据质量报告.json")
        .then(() => toast("质量报告已导出"))
        .catch((err) => toast(err.message));
    } else if (action === "create-gl-batch") {
      const period = DB.closing ? DB.closing.period : "";
      window.HAAApi.post("/api/gl/post-batches", { period: period })
        .then((res) => refreshFromApi().then(() =>
          toast(res.status === "posted" ? "已推送到总账" : "过账包已生成，下载 CSV 导入总账后点确认")))
        .catch((err) => toast(err.message));
    } else if (action === "download-gl-batch") {
      window.HAAApi.download(`/api/gl/post-batches/${t.dataset.id}/csv`, `过账包_${t.dataset.id}.csv`)
        .catch((err) => toast(err.message));
    } else if (action === "confirm-gl-batch") {
      window.HAAApi.post(`/api/gl/post-batches/${t.dataset.id}/confirm`)
        .then(() => refreshFromApi().then(() => toast("已确认过账")))
        .catch((err) => toast(err.message));
    } else if (action === "retry-gl-batch") {
      window.HAAApi.post(`/api/gl/post-batches/${t.dataset.id}/retry`)
        .then((res) => refreshFromApi().then(() => toast(res.status === "posted" ? "已重试并推送总账" : "已重试，等待人工确认")))
        .catch((err) => toast(err.message));
    } else if (action === "fail-gl-batch") {
      const reason = window.prompt("总账退回原因", "科目或金额不符") || "";
      window.HAAApi.post(`/api/gl/post-batches/${t.dataset.id}/fail`, { reason: reason })
        .then(() => refreshFromApi().then(() => toast("已标记退回，可重新生成")))
        .catch((err) => toast(err.message));
    } else if (action === "run-period-pipeline") {
      window.HAAApi.post("/api/period/pipeline", {})
        .then((res) => refreshFromApi().then(() =>
          toast(res.executed.length ? `已补 ${res.executed.length} 项测试或凭证` : "没有需要补的测试或凭证")))
        .catch((err) => toast(err.message));
    } else if (action === "reclassify-hedge-cost") {
      const row = ((DB.hedgeCostLedger && DB.hedgeCostLedger.rows) || []).find((x) => x.relationId === t.dataset.id);
      if (row) openHedgeCostReclassify(row);
    } else if (action === "reclassify-reserve") {
      openReclassify(byId(t.dataset.id));
    } else if (action === "set-final-attachment") {
      window.HAAApi.post(`/api/attachments/${t.dataset.id}/final`)
        .then(() => refreshFromApi().then(() => toast("已标记为最终版")))
        .catch((err) => toast(err.message));
    } else if (action === "download-attachment") {
      window.HAAApi.download(`/api/attachments/${t.dataset.id}`, t.dataset.filename || "附件")
        .catch((err) => toast(err.message));
    } else if (action === "rollback-import") {
      if (!window.confirm("确认撤销这次导入？恢复导入前的数据。")) return;
      window.HAAApi.post(`/api/imports/${t.dataset.id}/rollback`)
        .then(() => refreshFromApi().then(() => toast("已撤销该批次")))
        .catch((err) => toast(err.message));
    } else if (action === "adopt-valuation") {
      window.HAAApi.post(`/api/relations/${t.dataset.id}/valuation/adopt`, {
        source: t.dataset.source, asOf: t.dataset.asof,
      })
        .then(() => refreshFromApi())
        .then(() => toast("已采用为计量估值"))
        .catch((err) => toast(err.message));
    } else if (action === "verify-audit") {
      window.HAAApi.get("/api/audit/verify")
        .then((res) => toast(res.ok ? `链路完整，共 ${res.total} 条` : `断裂位置 ${res.brokenAt}`))
        .catch((err) => toast(err.message));
    } else if (action === "export-audit") {
      download(`审计包_${DB.meta.asOf}.json`, { meta: DB.meta, relations: state.relations, alerts: DB.alerts, disclosure: DB.disclosure, logs: state.logs });
    } else if (action === "export-lineage") {
      window.HAAApi.download(`/api/relations/${t.dataset.id}/audit-package`, `审计包_${t.dataset.id}.json`)
        .then(() => toast("审计包已导出"))
        .catch((err) => toast("审计包导出失败：" + err.message));
    } else if (action === "export-relation") {
      download(`档案_${t.dataset.id}.json`, byId(t.dataset.id));
    } else if (action === "export-disclosure-xlsx") {
      window.HAAApi.download("/api/disclosure/export.xlsx", `披露报告_${DB.meta.period.replace(/[^0-9]/g, "-")}.xlsx`)
        .catch((err) => toast(err.message));
    } else if (action === "export-disclosure-docx") {
      window.HAAApi.download("/api/disclosure/export.docx", `披露报告_${DB.meta.period.replace(/[^0-9]/g, "-")}.docx`)
        .catch((err) => toast(err.message));
    } else if (action === "export-disclosure") {
      download("披露数据_2026-12.json", { meta: DB.meta, items: DB.disclosure });
    } else if (action === "pick-hedge-type") {
      state.draft.hedgeType = t.dataset.type;
      state.draft.exposureId = null;
      render();
    } else if (action === "pick-exposure") {
      state.draft.exposureId = t.dataset.id;
      state.draft.recommend = null;
      const kindMap = { "远期": "forward", "互换": "swap", "期货": "futures", "买入期权": "option" };
      const kind = kindMap[state.draft.type] || "";
      window.HAAApi.get(`/api/designation/recommend?exposureId=${encodeURIComponent(t.dataset.id)}&instrumentKind=${kind}`)
        .then((rec) => { state.draft.recommend = rec; render(); })
        .catch(() => render());
      render();
    } else if (action === "next-step") {
      if (state.draft.step === 1) {
        if (!state.draft.exposureId) return;
        const exp = DB.exposures.find((x) => x.id === state.draft.exposureId);
        state.draft.notional = String(exp.amount);
        state.draft.step = 2;
        render();
      } else if (state.draft.step === 2) {
        const type = $("#f-type").value;
        const notional = $("#f-notional").value;
        const rate = $("#f-rate").value;
        const cp = $("#f-cp").value;
        if (!notional || Number(notional) <= 0) {
          toast("请填写有效的名义金额");
          return;
        }
        state.draft.type = type;
        state.draft.notional = notional;
        state.draft.rate = rate;
        state.draft.amortRate = $("#f-amort-rate") ? $("#f-amort-rate").value : "";
        state.draft.amortMonths = $("#f-amort-months") ? $("#f-amort-months").value : "";
        state.draft.counterparty = cp;
        state.draft.step = 3;
        render();
      }
    } else if (action === "prev-step") {
      state.draft.step = Math.max(1, state.draft.step - 1);
      render();
    } else if (action === "submit-relation") {
      submitRelation();
    } else if (action === "open-assistant") {
      openAssistant();
    } else if (action === "close-assistant") {
      closeAssistant();
    } else if (action === "ask") {
      sendMessage(t.dataset.q);
    } else if (action === "approve") {
      const id = t.dataset.id;
      const decision = t.dataset.decision;
      window.HAAApi.post(`/api/relations/${id}/approve`, { decision })
        .then(() => refreshFromApi())
        .then(() => toast(decision === "approved" ? "审批通过，关系已生效" : "已退回修改"))
        .catch((err) => toast(err.message));
    } else if (action === "retry-connect") {
      const gate = $("#connect-gate");
      if (gate) gate.hidden = true;
      boot();
    } else if (action === "offline-mode") {
      state.allowOffline = true;
      const gate = $("#connect-gate");
      if (gate) gate.hidden = true;
      boot();
    } else if (action === "logout") {
      if (window.HAAApi) window.HAAApi.logout().then(() => location.reload());
    } else if (action === "toast") {
      toast(t.dataset.msg);
    } else if (action === "reset-demo") {
      if (state.online) {
        refreshFromApi().then(() => toast("已从内核重新加载"));
        return;
      }
      state.relations = clone(DB.relations);
      state.logs = clone(DB.logs);
      DB.exposures = clone(BASE_EXPOSURES);
      toast("演示数据已重置");
      render();
    }
  });

  function submitRelation() {
    if (state.online) {
      submitOnline();
      return;
    }
    const d = state.draft;
    const exp = DB.exposures.find((x) => x.id === d.exposureId);
    if (!exp) {
      toast("请先选择敞口");
      return;
    }
    const { items } = draftChecks();
    if (items.some((c) => !c.ok && !c.warn)) {
      toast("准则校验未通过，请检查左侧清单");
      return;
    }
    const seq = String(50 + state.relations.length).padStart(3, "0");
    const id = `H-2026-${seq}`;
    const rel = {
      id,
      name: `${exp.desc}${d.type === "互换" ? "利率互换" : "套期"}`,
      entity: "华东制造有限公司",
      type: "cashflow",
      typeLabel: "现金流量套期",
      risk: exp.risk,
      pair: exp.pair,
      status: "active",
      hedged: {
        desc: exp.desc,
        ref: exp.ref,
        kind: exp.kind,
        amountLabel: exp.amountLabel,
        amount: exp.amount,
        currency: exp.currency,
        period: exp.date,
      },
      instrument: {
        desc: `${d.type}合约`,
        ref: `NEW-2026-${seq}`,
        kind: d.type,
        notionalLabel: `${Number(d.notional).toLocaleString("zh-CN")} ${exp.currency}`,
        notional: Number(d.notional),
        rate: d.rate || "—",
        start: "2026-12-31",
        end: exp.date,
        counterparty: d.counterparty,
        creditRating: "AA+",
      },
      ratio: Number((Number(d.notional) / exp.amount).toFixed(2)),
      designatedAt: "2026-12-31",
      method: "定性经济关系分析 + 美元抵销法",
      objective: `对冲${exp.desc}的${exp.risk}，降低报表波动。`,
      strategy: `按敞口名义规模 ${d.notional} 指定${d.type}，期限与敞口到期日匹配。`,
      ineffectiveReason: "工具与项目的期限或点数存在小幅差异。",
      ratioBasis: `工具名义金额 ${d.notional} 与敞口 ${exp.amountLabel} 之比。`,
      valuation: { instrumentFV: 0, hedgedPV: 0, effective: 0, ineffective: 0, offset: 1, reserve: 0 },
      tests: [],
      docStatus: "待复核",
    };
    state.relations.unshift(rel);
    exp.hedgedPct = Math.min(1, Number(d.notional) / exp.amount);
    exp.relationId = id;
    exp.status = exp.hedgedPct >= 0.999 ? "已套保" : "部分套保";
    addLog("指定套期关系", id, `新建于 2026-12-31，待复核`);
    state.tab = "archive";
    location.hash = "#/relation/" + id;
    toast("关系已生效，备忘录草稿已生成");
  }

  async function submitOnline() {
    const d = state.draft;
    const exp = DB.exposures.find((x) => x.id === d.exposureId);
    if (!exp) {
      toast("请先选择敞口");
      return;
    }
    try {
      const rel = await window.HAAApi.post("/api/relations", {
        exposureId: d.exposureId,
        hedgeType: d.hedgeType,
        type: d.type,
        notional: Number(d.notional) || exp.amount,
        rate: d.rate,
        amortRate: d.amortRate,
        amortMonths: d.amortMonths,
        counterparty: d.counterparty,
      });
      await refreshFromApi();
      state.tab = "archive";
      location.hash = "#/relation/" + rel.id;
      toast("关系已生效，备忘录草稿已生成");
    } catch (err) {
      toast("提交失败：" + err.message);
    }
  }

  function updateModeBadge() {
    const badge = $(".demo-badge");
    if (!badge || !window.DB) return;
    badge.textContent = DB.mode === "standalone" ? "独立运行" : "联网运行";
    badge.classList.add("online");
    badge.title = DB.mode === "standalone"
      ? "使用内置数据与本地行情快照，不依赖外部"
      : "已接入上游数据包与外部行情";
  }

  async function refreshFromApi() {
    if (!state.online || !window.HAAApi) return;
    const data = await window.HAAApi.loadBootstrap();
    if (!data) return;
    window.DB = data;
    state.relations = clone(data.relations);
    state.logs = clone(data.logs);
    BASE_EXPOSURES = clone(data.exposures);
    updateModeBadge();
    render();
  }

  function showLogin(message) {
    const gate = $("#login-gate");
    if (!gate) return;
    gate.hidden = false;
    const err = $("#login-error");
    if (err && message) err.textContent = message;
  }

  function hideLogin() {
    const gate = $("#login-gate");
    if (gate) gate.hidden = true;
  }

  function showConnectError() {
    const gate = $("#connect-gate");
    if (gate) gate.hidden = false;
  }

  async function doLogin(username, password) {
    const err = $("#login-error");
    if (err) err.textContent = "";
    try {
      const data = await window.HAAApi.login(username, password);
      state.user = data.user;
      hideLogin();
      await boot();
    } catch (e) {
      if (err) err.textContent = e.message || "登录失败";
    }
  }

  function applyUser() {
    if (!state.user) return;
    const name = $("#user-name");
    const role = $("#user-role");
    const avatar = $("#user-avatar");
    const out = $("#logout-btn");
    if (name) name.textContent = state.user.name;
    if (role) role.textContent = ROLE_LABEL[state.user.role] || state.user.role;
    if (avatar) avatar.textContent = state.user.name.slice(0, 1);
    if (out) out.hidden = false;
    const topUser = $("#topbar-user");
    const topName = $("#topbar-name");
    if (topUser) topUser.hidden = false;
    if (topName) topName.textContent = state.user.name + (integrated ? " · " + (ROLE_LABEL[state.user.role] || state.user.role) : "");
  }

  /* ---------------- boot ---------------- */
  const workbenchCopy = /^\d{8}-\d{6}-\d{6}$/.test(new URLSearchParams(location.search).get("workbench") || "");
  const integrated = window.parent !== window && /^riskdesk:(book|accounting):/.test(window.name);
  if (integrated) {
    document.documentElement.classList.add("desk-ledger");
    $(".topbar-actions").prepend($(".reset-btn"));
    for (const brand of $$(".login-brand strong")) brand.textContent = workbenchCopy ? "登录本轮账簿" : "登录独立演示库";
    const stamp = new URLSearchParams(location.search).get("workbench");
    window.addEventListener("message", ({source,origin,data}) => {
      if (source !== parent || origin !== "http://127.0.0.1:8790" || data?.type !== "desk-activate" ||
          !workbenchCopy || data.stamp !== stamp || !data.returning || typeof data.target !== "string" || !data.target) return;
      const assistant=data.target.startsWith("assistant:");
      const target=assistant ? data.target.slice(10) : data.target;
      if (state.relations.some(row => row.id === target)) {
        location.hash = "#/relation/" + encodeURIComponent(target) + "/effectiveness";
        render();
        if (assistant) openAssistant();
        else closeAssistant();
      }
    });
  }
  let presetRole = null;
  if (workbenchCopy) {
    const username = $("#login-user"), password = $("#login-pass");
    username.value = password.value = "";
    const field = document.createElement("label");
    field.className = "login-field";
    field.textContent = "本机仿真账号";
    presetRole = document.createElement("select");
    for (const [role, label] of [["accountant","会计 · accountant"], ["reviewer","复核员 · reviewer"],
                                ["auditor","审计员 · auditor"], ["","手动登录（含管理员）"]]) {
      presetRole.add(new Option(label, role));
    }
    field.appendChild(presetRole);
    username.parentElement.before(field);
    const updateLogin = () => {
      $(".login-hint").textContent = presetRole.value
        ? "任务账簿副本 · 已配置本机凭据，直接点击登录即可。"
        : "请输入用户名和密码。";
      $("#login-error").textContent = "";
      username.parentElement.style.display = password.parentElement.style.display = presetRole.value ? "none" : "";
      username.disabled = password.disabled = Boolean(presetRole.value);
      password.value = "";
    };
    presetRole.addEventListener("change", updateLogin);
    updateLogin();
    $(".login-quick").style.display = "none";
  }

  pushBot("<p>选择要复核的套期关系，查看测试结论、储备和凭证。点选回答中的数据可回到对应档案。</p><p>本机按主题匹配问题。开启 AI 解读后，模型根据脱敏分类提供说明或文字草稿。助手没有过账和审批权限。</p>");
  $("#chat-quick").innerHTML = ["解释有效性","储备与无效部分","核对凭证","检查预警","起草复核备忘录","起草披露说明"]
    .map(q=>`<button class="chip" data-action="ask" data-q="${q}">${q}</button>`).join("");
  renderChat();

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && state.chatOpen) closeAssistant();
  });

  $("#global-search").addEventListener("input", function (e) {
    state.search = e.target.value;
    if (state.view !== "relations") {
      location.hash = "#/relations";
    } else {
      render();
    }
  });

  document.addEventListener("change", function (e) {
    if (e.target && e.target.id === "entity-filter") {
      state.entityFilter = e.target.value;
      render();
      return;
    }
    const input = e.target;
    if (!input || !input.files || !input.files[0]) return;
    if (input.id === "market-snapshot-file") {
      const file = input.files[0];
      const reader = new FileReader();
      reader.onload = function () {
        let payload;
        try { payload = JSON.parse(String(reader.result || "")); }
        catch (err) { toast("行情快照 JSON 格式不正确"); input.value = ""; return; }
        if (!window.confirm("导入行情快照将替换当前任务的全部行情快照，是否继续？")) { input.value = ""; return; }
        window.HAAApi.post("/api/market/snapshot", payload)
          .then((res) => refreshFromApi().then(() =>
            toast(`行情快照已导入：${res.market.source}，${res.market.as_of}，${res.count} 条`)))
          .catch((err) => toast(err.message));
        input.value = "";
      };
      reader.readAsText(file, "utf-8");
      return;
    }
    if (input.id === "audit-import-file") {
      const file = input.files[0];
      const reader = new FileReader();
      reader.onload = function () {
        const base64 = String(reader.result || "").split(",")[1] || "";
        window.HAAApi.post("/api/audit/import-package", { filename: file.name, contentBase64: base64 })
          .then((res) => refreshFromApi().then(() => { state.auditArchiveResult = res; render(); toast(res.duplicate ? "审计包已归档" : "审计包已导入归档"); }))
          .catch((err) => toast(err.message));
      };
      reader.readAsDataURL(file);
      return;
    }
    if (input.id === "audit-verify-file") {
      const file = input.files[0];
      const reader = new FileReader();
      reader.onload = function () {
        const base64 = String(reader.result || "").split(",")[1] || "";
        window.HAAApi.post("/api/audit/verify-package", { filename: file.name, contentBase64: base64 })
          .then((res) => { state.auditVerify = res; render(); toast(res.ok ? "审计包校验通过" : "审计包校验失败"); })
          .catch((err) => toast(err.message));
      };
      reader.readAsDataURL(file);
      return;
    }
    if (input.id === "att-file") {
      const relationId = input.dataset.id;
      const file = input.files[0];
      const reader = new FileReader();
      reader.onload = function () {
        const dataUrl = String(reader.result || "");
        const base64 = dataUrl.split(",")[1] || "";
        window.HAAApi.post("/api/attachments", {
          objectType: "relation", objectId: relationId,
          filename: file.name, contentType: file.type, contentBase64: base64,
          category: $("#att-category") ? $("#att-category").value : "other",
          isFinal: !!(document.querySelector("#att-final") && document.querySelector("#att-final").checked),
        })
          .then(() => refreshFromApi().then(() => toast("附件已上传")))
          .catch((err) => toast(err.message));
      };
      reader.readAsDataURL(file);
      return;
    }
    if (input.id === "bundle-file") {
      const reader = new FileReader();
      reader.onload = function () {
        try {
          const pkg = JSON.parse(String(reader.result || "{}"));
          window.HAAApi.post("/api/bundles/import", pkg)
            .then((res) => refreshFromApi().then(() => toast(
              res.status === "UPDATED_FOR_REVIEW"
                ? `上游变更已自动同步：${res.relations.length} 条关系，需重新复核`
                : `数据包已接入：${res.relations.length} 条关系，${res.gaps.length} 个缺口`)))
            .catch((err) => toast(err.message));
        } catch (err) {
          toast("JSON 解析失败：" + err.message);
        }
      };
      reader.readAsText(input.files[0], "utf-8");
      return;
    }
    if (input.id !== "gl-file" && input.id !== "exp-file" && input.id !== "ins-file" && input.id !== "val-file") return;

    const reader = new FileReader();
    reader.onload = function () { previewImport(input, String(reader.result || "")); };
    reader.readAsText(input.files[0], "utf-8");
  });

  $("#chat-form").addEventListener("submit", function (e) {
    e.preventDefault();
    const input = $("#chat-input");
    const v = input.value;
    input.value = "";
    sendMessage(v);
  });

  window.addEventListener("hashchange", render);

  async function boot() {
    let remote = null;
    try {
      remote = window.HAAApi ? await window.HAAApi.loadBootstrap() : null;
    } catch (err) {
      if (err && err.authRequired) {
        showLogin();
        return;
      }
    }
    const httpMode = location.protocol === "http:" || location.protocol === "https:";
    if (!remote && httpMode && !state.allowOffline) {
      showConnectError();
      return;
    }
    if (remote) {
      window.DB = remote;
      state.online = true;
      state.user = remote.user || state.user;
      updateModeBadge();
      if (state.user) applyUser();
    }
    state.relations = clone(DB.relations);
    state.logs = clone(DB.logs);
    BASE_EXPOSURES = clone(DB.exposures);
    if (remote) {
      state.chat[0].tool = "当前账簿 · " + state.relations.length + " 条可见关系";
      renderChat();
      window.HAAApi.get("/api/assistant").then(info=>{
        if (!info.enabled) return;
        $("#assistant-status").textContent = !info.configured ? "本机查询 · 未配置模型密钥" :
          (info.test ? "本机接口测试" : "可选在线解读 · "+info.model);
        $("#assistant-ai").parentElement.hidden=!info.configured;
      }).catch(()=>{ $("#assistant-status").textContent="在线配置读取失败"; });
    }
    render();

    const params = new URLSearchParams(location.search);
    if (params.get("assistant") === "1" || (workbenchCopy && location.hash.endsWith("/assistant"))) {
      openAssistant(params.get("q") || null);
    }
  }

  fetch("/api/sso/config")
    .then(function (r) { return r.json(); })
    .then(function (cfg) {
      if (!cfg || !cfg.enabled || !cfg.loginUrl) return;
      const btn = $("#sso-btn");
      if (!btn) return;
      btn.hidden = false;
      btn.addEventListener("click", function () { window.location.href = cfg.loginUrl; });
    })
    .catch(function () {});

  $("#login-form").addEventListener("submit", function (e) {
    e.preventDefault();
    if (presetRole?.value) doLogin(presetRole.value, null);
    else doLogin($("#login-user").value.trim(), $("#login-pass").value);
  });

  $$(".login-quick [data-user]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      $("#login-user").value = btn.dataset.user;
      $("#login-pass").value = "demo1234";
      doLogin(btn.dataset.user, "demo1234");
    });
  });

  boot();
})();
