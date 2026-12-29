"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Markdown from "@/components/markdown";
import { type ScatterDot } from "@/components/similarity-scatter";
import { API_BASE, apiFetch, getRole, useRequireAuth } from "@/lib/auth-client";

// 表单字段定义（与引擎 CompanyForm 一致；demo: true 的字段常用仿真值占位）
type FieldDef = {
  name: string;
  label: string;
  type: "text" | "number" | "select" | "chips";
  options?: string[];
  group: string;
  demo?: boolean;
  placeholder?: string;
  list?: string;
  hint?: string;
};

const FIELDS: FieldDef[] = [
  { name: "company_id", label: "证券代码", type: "text", group: "基本信息", list: "company-list" },
  { name: "company_name", label: "企业全称", type: "text", group: "基本信息" },
  { name: "commodity", label: "商品品种", type: "select", options: ["碳酸锂", "黄金"], group: "基本信息" },
  { name: "main_business", label: "主营业务", type: "text", group: "基本信息" },
  { name: "as_of", label: "基准日（年度）", type: "select",
    options: ["2015", "2016", "2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025"], group: "基本信息" },
  { name: "business_scenario", label: "经营情景（决定判定线值，系统会给出建议）", type: "select",
    options: ["经营悲观", "经营正常", "经营乐观"], group: "基本信息" },
  { name: "hedging_started", label: "套保业务状态（未开展只需填基本信息即可分析）", type: "select",
    options: ["已开展", "未开展"], group: "基本信息" },
  { name: "direction", label: "敞口方向", type: "select", options: ["买入", "卖出"], group: "经营与敞口" },
  { name: "lithium_dependence", label: "商品依赖程度", type: "select", options: ["主原料", "辅料之一", "边缘"], group: "经营与敞口", hint: "主原料=该商品成本占营业成本高、直接影响利润；辅料之一=有一定影响；边缘=影响很小" },
  { name: "lithium_cost_ratio", label: "商品成本占比（0-1）", type: "number", group: "经营与敞口", hint: "该商品的采购成本占总营业成本的份额。例如：全年营业成本 100 亿元，其中碳酸锂采购 30 亿元，则填 0.30" },
  { name: "revenue_100m", label: "年营收（亿元）", type: "number", group: "经营与敞口" },
  { name: "cost_total_100m", label: "营业成本（亿元）", type: "number", group: "经营与敞口" },
  { name: "procurement_mode", label: "采购模式", type: "select", options: ["长协为主", "混合", "散单为主"], group: "经营与敞口", hint: "长协为主=以长期协议锁价采购为主；混合=长协与现货市价采购并存；散单为主=按市价逐单采购" },
  { name: "authorized_notional_100m", label: "最高合约价值上限（亿元）", type: "number", group: "套保情况" },
  { name: "authorized_margin_cap_100m", label: "保证金及权利金上限（亿元）", type: "number", group: "套保情况" },
  { name: "hedge_system_disclosed", label: "套保制度披露", type: "select", options: ["无", "仅提及", "齐备"], group: "套保情况", hint: "齐备 = 公告披露了正式制度文件（如《套期保值业务管理制度》）；仅提及 = 公告提到开展套保但未见制度文件；无 = 未披露任何制度信息" },
  { name: "hedge_instruments", label: "套保工具", type: "chips", group: "套保情况" },
  { name: "hedge_years_disclosed", label: "已披露套保年数", type: "number", group: "套保情况" },
  { name: "hedge_years_required", label: "应披露套保年数（建议按监管口径填写）", type: "number", group: "套保情况" },
  { name: "notional_end_100m", label: "期末持仓名义金额（亿元）", type: "number", group: "套保情况", demo: true },
  { name: "notional_purchased_100m", label: "本期购入名义金额（亿元）", type: "number", group: "套保情况", demo: true },
  { name: "futures_ratio", label: "期货占衍生品比例（0-1）", type: "number", group: "套保情况", demo: true },
  { name: "margin_used_100m", label: "实际占用保证金（亿元，可选）", type: "number", group: "套保情况", demo: true },
  { name: "target_coverage_ratio", label: "目标覆盖率（0-1，可选）", type: "number", group: "套保情况", demo: true },
  { name: "debt_ratio", label: "资产负债率（0-1）", type: "number", group: "财务韧性" },
  { name: "gross_margin", label: "毛利率（0-1）", type: "number", group: "财务韧性" },
  { name: "ocf_to_revenue", label: "经营现金流净额 ÷ 营业收入", type: "number", group: "财务韧性" },
  { name: "net_profit_100m", label: "净利润（亿元，可选）", type: "number", group: "财务数据" },
  { name: "revenue_growth", label: "营收同比增速（可选）", type: "number", group: "财务数据" },
  { name: "inventory_days", label: "存货周转天数（可选）", type: "number", group: "财务数据" },
  { name: "current_ratio", label: "流动比率（可选）", type: "number", group: "财务数据" },
];

const COMPANY_LIST = [
  { code: "300750.SZ", name: "宁德时代新能源科技股份有限公司", py: "NDSD", short: "宁德时代" },
  { code: "300014.SZ", name: "惠州亿纬锂能股份有限公司", py: "YWLN", short: "亿纬锂能" },
  { code: "300207.SZ", name: "欣旺达电子股份有限公司", py: "XWD", short: "欣旺达" },
  { code: "300769.SZ", name: "深圳市德方纳米科技股份有限公司", py: "DFNM", short: "德方纳米" },
  { code: "301358.SZ", name: "湖南裕能新能源电池材料股份有限公司", py: "HNYN", short: "湖南裕能" },
  { code: "688275.SH", name: "湖北万润新能源科技股份有限公司", py: "HBWR", short: "万润新能" },
  { code: "002805.SZ", name: "山东丰元化学股份有限公司", py: "SDFY", short: "丰元化学" },
  { code: "603906.SH", name: "江苏龙蟠科技股份有限公司", py: "JSKP", short: "龙蟠科技" },
  { code: "300432.SZ", name: "四川富临精工股份有限公司", py: "SCLJ", short: "富临精工" },
  { code: "300037.SZ", name: "深圳新宙邦科技股份有限公司", py: "SZXB", short: "新宙邦" },
  { code: "002407.SZ", name: "多氟多新材料股份有限公司", py: "DFD", short: "多氟多" },
  { code: "002074.SZ", name: "国轩高科股份有限公司", py: "GXGK", short: "国轩高科" },
  { code: "300919.SZ", name: "中伟新材料股份有限公司", py: "ZWXCL", short: "中伟股份" },
  { code: "002709.SZ", name: "广州天赐高新材料股份有限公司", py: "GZTC", short: "天赐材料" },
  { code: "002738.SZ", name: "中矿资源集团股份有限公司", py: "ZKZY", short: "中矿资源" },
];

const GROUPS = ["基本信息", "经营与敞口", "套保情况", "财务韧性", "财务数据"];
const API = "http://localhost:8000";

type UploadedDoc = { filename: string; chars: number; scanned: boolean };

// v36：分析历史条目（data/analysis_history/ 索引行）
type HistoryEntry = {
  report_no: string; saved_at: string; company_name: string;
  company_id: string; commodity: string; as_of: string;
  form?: Record<string, unknown>;
};

type AnalysisFlow = {
  company_profile: {
    identity: { company_name: string; company_id: string; commodity: string; period: string;
                overview?: string; lead?: string };
    business: { main_business: string; commodity_dependence: string; procurement_mode: string;
                hedging_status: { c1: number | null; c2: number | null; red_line_status: string };
                hedging_status_plain?: string; started_plain?: string };
    financial: { item: string; value: string | null; source: string }[];
    conclusion: string;
  };
  risk_paths: { path_id: string; order: number; severity: string; name: string;
                description: string; transmission: string; support: string; allowed_wording: string }[];
  risk_management_requirement: { requirement: string; priority: string; basis: string; addresses_path?: string }[];
  risk_quant?: RiskQuant;
  logic_chain?: { steps: { layer: string; question: string; answer: string }[]; chain_note?: string };
};

type RiskQuant = {
  available: boolean;
  price_meta?: { instrument?: string; indicator?: string; source?: string; days?: number };
  b1?: number; revenue_yi?: number; lithium_cost_yi?: number;
  lc_vol_annual?: number | null;
  net_ratio?: number | null;
  sensitivity?: { price_change: number; label: string; cost_impact_yi: number; gm_impact_pp: number | null;
                  net_cost_impact_yi?: number | null; net_gm_impact_pp?: number | null }[];
  scenario_replay?: { year: string; price_change: number; label: string; window: string;
                      cost_impact_yi: number; gm_impact_pp: number | null;
                      net_cost_impact_yi?: number | null; net_gm_impact_pp?: number | null }[];
  annual_changes?: { year: string; chg: number; partial: boolean }[];
  note?: string;
  notes?: string[];
  // v39：VaR 块 + 量化与案例对比的关系说明
  var?: { method: string; sample_days: number;
         rows: { direction: string; conf: string; label: string; cost_impact_yi: number;
                 gm_impact_pp: number | null; net_gm_impact_pp: number | null }[];
         note?: string };
  relation_note?: string;
  framing?: { conclusion?: string; positioning?: string; headline?: string };
};

type AnalysisResult = {
  report_analyst: string;
  report_boss: string;
  scatter?: ScatterDot[];
  analysis_flow?: AnalysisFlow;
  bundle?: Record<string, unknown>;
  [key: string]: unknown;
};

// 报告文本（引擎终端排版）→ 网页呈现：首行拆为标题+元信息徽章，
// 【小节】转 ## 标题，去掉 ==== / ---- 分隔线，普通行尾双空格强制换行。
// 仅呈现层转换，引擎输出与 CLI 排版不变。
function prettifyReport(text: string): { title: string; chips: string[]; notes: string[];
  bodyMd: string; gapFold?: { summary: string; body: string } } {
  const lines = text.split("\n");
  let inGapFold = false;
  let gapFold: { summary: string; body: string } | undefined;
  const isSep = (s: string) => /^[=\-]{6,}\s*$/.test(s.trim());
  let i = 0;
  while (i < lines.length && (isSep(lines[i]) || !lines[i].trim())) i += 1;
  const parts: string[] = [(lines[i] ?? "").trim()];
  i += 1;
  // 跳过分隔线/空行，收集到第一个【小节】为止（至多标题+两行元信息）
  while (i < lines.length && !lines[i].trim().startsWith("【") && parts.length < 3) {
    const t = lines[i].trim();
    if (t && !isSep(lines[i])) parts.push(t);
    i += 1;
  }
  const flat = parts
    .join("｜")
    .split("｜")
    .map((s) => {
      // 只剥"不成对"的括号（boss 版元信息行整体被（…）包裹；成对括号如企业代码保留）
      let t = s.trim();
      if (t.startsWith("（") && !t.includes("）")) t = t.slice(1);
      if (t.endsWith("）") && !t.includes("（")) t = t.slice(0, -1);
      return t;
    })
    .filter(Boolean);
  const title = flat[0] ?? "分析报告";
  const rest = flat.slice(1);
  const chips = rest.filter((p) => p.length <= 20);
  const notes = rest.filter((p) => p.length > 20);
  const body: string[] = [];
  for (const raw of lines.slice(i)) {
    const t = raw.trim();
    if (isSep(raw)) continue;
    const head = t.match(/^【([^】]+)】\s*(.*)$/);
    if (head) {
      // 任何新节头 → 关闭缺口 fold（v31 边界修复：此前后续节被误吞）
      if (inGapFold) inGapFold = false;
      // v30：缺口声明节折叠——单独收集，渲染层用 JSX details（想看才展开）
      if (head[1].includes("缺口声明") || head[1].includes("数据说明")) {
        if (!gapFold) {
          gapFold = { summary: "数据说明（缺口清单 · 真实与仿真数据分类）", body: "" };
        }
        inGapFold = true;
        gapFold.summary = "数据说明（缺口清单 · 真实与仿真数据分类）";
        if (head[2].trim()) gapFold.body += (gapFold.body ? "\n" : "") + `**${head[1]} ${head[2].trim()}**`;
        continue;
      }
      body.push(`## ${head[1]}`);
      if (head[2].trim()) body.push(`${head[2].trim()}  `);
      continue;
    }
    if (inGapFold && gapFold) {
      // fold 内行：格式化收集（列表保持、普通行强制换行）
      if (!t || isSep(raw)) continue;
      if (/^([-*+]|\d+[.、]|>|#|\|)/.test(t)) {
        gapFold.body += (gapFold.body ? "\n" : "") + t;
      } else {
        gapFold.body += (gapFold.body ? "\n" : "") + t + "  ";
      }
      continue;
    }
    if (!t) {
      body.push("");
      continue;
    }
    // 列表 / 表格 / 引用 / 标题保持原样；其余普通文本行去缩进并强制换行
    if (/^([-*+]|\d+[.、]|>|#|\|)/.test(t)) {
      body.push(t);
    } else {
      body.push(`${t}  `);
    }
  }
  return { title, chips, notes, bodyMd: body.join("\n"), gapFold };
}

export default function AnalyzePage() {
  const router = useRouter();
  // 认证守卫：/api/me 服务器侧验证会话（token 存在不等于有效），未登录/失效回登录页
  const ready = useRequireAuth();
  const [isAdmin, setIsAdmin] = useState(false);
  useEffect(() => { setIsAdmin(getRole() === "admin"); }, []);
  // v36：登录态就绪后拉取历史存档列表
  useEffect(() => {
    if (!ready) return;
    (async () => {
      try {
        const resp = await apiFetch(`${API_BASE}/api/history`);
        if (resp.ok) setHistory((await resp.json()).items ?? []);
      } catch { /* 历史拉取失败不打断页面 */ }
    })();
  }, [ready]);
  const [values, setValues] = useState<Record<string, string>>({
    direction: "买入",
    lithium_dependence: "主原料",
    procurement_mode: "混合",
  });
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // v36：分析历史——每次运行完整存档，可打开回看 / 复用表单参数（免重填）
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [viewingHistory, setViewingHistory] = useState<
    { report_no: string; saved_at: string } | null>(null);
  const [uploaded, setUploaded] = useState<UploadedDoc[]>([]);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const setField = (name: string, value: string) =>
    setValues((v) => ({ ...v, [name]: value }));

  const uploadFiles = async (files: FileList) => {
    if (!files.length) return;
    setUploading(true);
    setError("");
    try {
      const fd = new FormData();
      for (const f of files) fd.append("files", f);
      const resp = await apiFetch(`${API_BASE}/api/upload`, { method: "POST", body: fd });
      if (resp.status === 401) {
        router.replace("/login");
        return;
      }
      if (!resp.ok) throw new Error(`上传失败（HTTP ${resp.status}）`);
      const body = await resp.json();
      setUploaded((u) => [...u, ...body.saved]);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "上传失败");
    } finally {
      setUploading(false);
    }
  };

  const submit = async () => {
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const numeric = new Set(FIELDS.filter((f) => f.type === "number").map((f) => f.name));
      const fields: Record<string, string | number> = {};
      const SCENARIO_MAP: Record<string, string> = {
        "经营悲观": "pessimistic", "经营正常": "normal", "经营乐观": "optimistic",
      };
      for (const [k, v] of Object.entries(values)) {
        if (v === "") continue;
        fields[k] = numeric.has(k) ? Number(v) : (k === "business_scenario" ? (SCENARIO_MAP[v] ?? "normal") : v);
      }
      const resp = await apiFetch(`${API_BASE}/api/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fields, uploaded: uploaded.map((u) => u.filename) }),
      });
      if (resp.status === 401) {
        router.replace("/login");
        return;
      }
      if (!resp.ok) {
        const detail = (await resp.json().catch(() => null))?.detail;
        throw new Error(detail ?? `HTTP ${resp.status}`);
      }
      setResult(await resp.json());
      setViewingHistory(null);
      // v36：新报告已自动存档——刷新历史列表
      try {
        const hr = await apiFetch(`${API_BASE}/api/history`);
        if (hr.ok) setHistory((await hr.json()).items ?? []);
      } catch { /* 列表刷新失败不打断 */ }
    } catch (exc) {
      if (exc instanceof TypeError) {
        // fetch 网络层失败（后端没启动/CORS）——只有这种情况才报"无法连接"
        setError("无法连接引擎 API——请确认后端已启动：uvicorn src.lib.api:app --port 8000");
      } else {
        setError(exc instanceof Error ? exc.message : "分析失败");
      }
    } finally {
      setLoading(false);
    }
  };

  // v36：打开历史报告——取回完整存档直接渲染（与在线分析同一渲染链路）
  const openHistory = async (h: HistoryEntry) => {
    setError("");
    try {
      const resp = await apiFetch(`${API_BASE}/api/history/${encodeURIComponent(h.report_no)}`);
      if (!resp.ok) {
        const detail = (await resp.json().catch(() => null))?.detail;
        throw new Error(detail ?? `HTTP ${resp.status}`);
      }
      setResult(await resp.json());
      setViewingHistory({ report_no: h.report_no, saved_at: h.saved_at });
      document.getElementById("report-area")?.scrollIntoView({ behavior: "smooth" });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "历史报告打开失败");
    }
  };

  // v36：复用参数——把存档表单回填进当前表单（免重填，回填后自行调整提交）
  const reuseParams = (h: HistoryEntry) => {
    const f = h.form ?? {};
    const next: Record<string, string> = {};
    const SCN: Record<string, string> = {
      pessimistic: "经营悲观", normal: "经营正常", optimistic: "经营乐观",
    };
    for (const fd of FIELDS) {
      const v = f[fd.name];
      if (v === null || v === undefined || v === "") continue;
      next[fd.name] = fd.name === "business_scenario"
        ? (SCN[String(v)] ?? "经营正常")
        : String(v);
    }
    setValues((prev) => ({ ...prev, ...next }));
    setViewingHistory(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const deleteHistory = async (reportNo: string) => {
    if (!window.confirm(`删除历史报告 ${reportNo}？此操作不可恢复。`)) return;
    try {
      const resp = await apiFetch(`${API_BASE}/api/history/${encodeURIComponent(reportNo)}`,
                                  { method: "DELETE" });
      if (resp.ok) setHistory((h) => h.filter((x) => x.report_no !== reportNo));
    } catch { /* 删除失败静默（列表下次刷新会纠正） */ }
  };

  // v35：报告读者选择移除——固定产出稳定的分析师版报告（audience 参数保留在
  // 引擎/CLI 层，前端不再切换）
  const report = result ? result.report_analyst : "";
  const pretty = prettifyReport(report);

  // v35b：下载统一走"一次性令牌 + 浏览器原生下载"——先（带登录态）向引擎换
  // 令牌，再 GET /api/download?dl= 触发原生下载。文件名完全由服务端
  // Content-Disposition 决定；不再使用 blob+anchor.download（用户 Edge 实测
  // 文件名退化为 blob GUID，该属性在此环境不可靠）。
  const nativeDownload = async (body: Record<string, unknown>) => {
    const resp = await apiFetch(`${API_BASE}/api/download/token`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (resp.status === 401) {
      router.replace("/login");
      return;
    }
    if (!resp.ok) {
      const detail = (await resp.json().catch(() => null))?.detail;
      throw new Error(detail ?? `HTTP ${resp.status}`);
    }
    const { url } = await resp.json();
    const a = document.createElement("a");
    a.href = `${API_BASE}${url}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  const downloadPdf = async () => {
    if (!report) return;
    setError("");
    try {
      const no = (report.match(/编号 (RC\d+)/) || [])[1];
      await nativeDownload({
        kind: "pdf",
        report,
        filename: `RiskCase_套保风险分析报告_${no ?? Date.now()}.pdf`,
      });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "PDF 下载失败");
    }
  };

  const downloadBundle = async () => {
    if (!result?.bundle) return;
    setError("");
    try {
      await nativeDownload({
        kind: "bundle_json",
        bundle_json: JSON.stringify(result.bundle, null, 2),
        filename: `CaseAnalysisBundle_${(result.bundle as Record<string, string>).generation_id ?? "web"}.json`,
      });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "JSON 下载失败");
    }
  };

  const inputCls =
    "mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-cyan-600 focus:outline-none focus:ring-1 focus:ring-cyan-600";

  // 会话校验通过前不渲染页面内容（避免受保护表单闪现）
  if (!ready) return null;

  return (
    <div>
      <h1 className="text-2xl font-semibold">风险分析</h1>
      <p className="mt-2 text-slate-600">
        填写企业资料生成风险快报；结论由确定性规则计算，大模型仅负责解读。
      </p>

      {/* 用户上传自己企业的 PDF（年报/公告等）——仅本页可传，案例库上传为管理员专属 */}
      <div className="mt-6 rounded-lg border border-slate-200 bg-white p-6">
        <div className="text-sm font-medium text-slate-900">上传企业资料（PDF）</div>
        <p className="mt-1 text-xs text-slate-500">建议上传以下资料（可多选，均用于本次分析并标注来源出处）：</p>
        <ul className="mt-1.5 list-inside list-decimal space-y-0.5 text-xs leading-relaxed text-slate-500">
          <li>最近两个年度的年度报告——用于营业成本构成、衍生品投资情况表、主要客户与供应商</li>
          <li>套期保值业务管理制度（如有）或其董事会/股东大会审议公告</li>
          <li>年度套期保值业务额度授权公告（即"不超过 XX 亿元"的授权公告）</li>
          <li>投资者关系活动记录表（如有，用于佐证采购模式与套保策略）</li>
          <li>其他企业财务数据（如内部管理报表、成本明细表，可选）</li>
        </ul>
        <p className="mt-1.5 text-xs text-slate-400">
          说明：上传资料视为已核实的企业自报数据；与下方表单填写不一致时，以资料为准并在报告中注明。
        </p>
        <div className="mt-3 flex items-center gap-3">
          <input
            ref={fileRef}
            type="file"
            accept=".pdf"
            multiple
            className="hidden"
            onChange={(e) => e.target.files && uploadFiles(e.target.files)}
          />
          <button
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
            className="cursor-pointer rounded-md border border-slate-300 px-4 py-2 text-sm text-slate-700 transition-colors hover:border-cyan-600 disabled:opacity-60"
          >
            {uploading ? "上传中…" : "选择 PDF 文件"}
          </button>
          {uploaded.length > 0 && (
            <span className="text-sm text-emerald-700">
              已上传 {uploaded.length} 份
              {uploaded.some((u) => u.scanned) && "（含扫描件，已登记不参与分析）"}
            </span>
          )}
        </div>
        {uploaded.length > 0 && (
          <ul className="mt-2 text-xs text-slate-500">
            {uploaded.map((u) => (
              <li key={u.filename}>
                {u.filename}（{u.chars} 字符{u.scanned ? "，扫描件" : ""}）
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mt-6 rounded-lg border border-slate-200 bg-white p-6">
        {GROUPS.map((group) => (
          <fieldset key={group} className="mb-6 last:mb-0">
            <legend className="mb-3 text-sm font-medium text-slate-900">{group}</legend>
            <div className="grid gap-4 sm:grid-cols-2">
              {FIELDS.filter((f) => f.group === group).map((f) => (
                f.type === "chips" ? (
                  // v33 修复：chips 按钮不得嵌在 <label> 里——浏览器会把点击
                  // 隐式转发给 label 关联控件（第一个按钮），造成连点错乱
                  // （点"掉期"实际把"期货"也切了）。改用 div + functional
                  // setState（连点也按最新值计算，不再读旧闭包）。
                  <div key={f.name} className="block text-sm">
                    <span className="text-slate-700" title={f.hint ?? ""}>
                      {f.label}
                      {f.hint && (
                        <span aria-hidden="true" className="ml-1 cursor-help text-cyan-600" title={f.hint}>?</span>
                      )}
                    </span>
                    <div className="mt-1 flex flex-wrap gap-2">
                      {["期货", "期权", "掉期", "远期", "其他衍生品"].map((tool) => {
                        const cur = (values[f.name] ?? "").split(",").filter(Boolean);
                        const selected = cur.includes(tool);
                        const cls = selected
                          ? "border-cyan-600 bg-cyan-50 text-cyan-700"
                          : "border-slate-300 text-slate-500 hover:border-cyan-400";
                        return (
                          <button
                            key={tool}
                            type="button"
                            onClick={() => setValues((v) => {
                              const list = ((v[f.name] ?? "") as string).split(",").filter(Boolean);
                              const next = list.includes(tool)
                                ? list.filter((x) => x !== tool)
                                : [...list, tool];
                              return { ...v, [f.name]: next.join(",") };
                            })}
                            className={"cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors " + cls}
                          >
                            {tool}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                <label key={f.name} className="block text-sm">
                  <span className="text-slate-700" title={f.hint ?? ""}>
                    {f.label}
                    {f.hint && (
                      <span aria-hidden="true" className="ml-1 cursor-help text-cyan-600" title={f.hint}>?</span>
                    )}
                  </span>
                  {f.type === "select" ? (
                    <select
                      value={values[f.name] ?? ""}
                      onChange={(e) => setField(f.name, e.target.value)}
                      className={inputCls}
                    >
                      <option value="">请选择</option>
                      {f.options!.map((opt) => (
                        <option key={opt} value={opt}>{opt}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={f.type === "number" ? "number" : "text"}
                      step="any"
                      value={values[f.name] ?? ""}
                      onChange={(e) => {
                        setField(f.name, e.target.value);
                        if (f.name === "company_id") {
                          const hit = COMPANY_LIST.find(
                            (x) => x.code === e.target.value.trim());
                          if (hit) setField("company_name", hit.name);
                        }
                      }}
                      placeholder={f.placeholder}
                      list={f.list}
                      className={inputCls}
                    />
                  )}
                </label>
                )
              ))}
            </div>
          </fieldset>
        ))}

        <datalist id="company-list">
          {COMPANY_LIST.map((x) => (
            <option key={x.code} value={x.code}>
              {x.short}（{x.name}｜首字母 {x.py}）
            </option>
          ))}
        </datalist>

        <div className="flex flex-wrap items-center gap-4 border-t border-slate-200 pt-4">
          <button
            onClick={submit}
            disabled={loading}
            className="ml-auto cursor-pointer rounded-md bg-cyan-600 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-cyan-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? "分析中…" : "生成风险报告"}
          </button>
        </div>
        {error && <p className="mt-3 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      </div>

      {/* ── v36 历史报告：每次分析自动存档，可打开回看 / 复用参数 ── */}
      <details className="mt-6 rounded-lg border border-slate-200 bg-white p-6" open={history.length > 0}>
        <summary className="cursor-pointer text-sm font-medium text-slate-900">
          历史报告（{history.length}）
          <span className="ml-2 text-xs font-normal text-slate-400">
            每次分析自动存档完整结果——随时打开查看，或复用参数免重填
          </span>
        </summary>
        <div className="mt-3 divide-y divide-slate-100">
          {history.map((h) => (
            <div key={h.report_no} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-sm">
              <span className="w-40 shrink-0 text-xs tabular-nums text-slate-500">{h.saved_at}</span>
              <span className="font-medium text-slate-800">{h.company_name}</span>
              <span className="text-xs text-slate-400">{h.commodity} · 基准日 {h.as_of}</span>
              <span className="text-xs tabular-nums text-slate-400">{h.report_no}</span>
              <span className="ml-auto flex items-center gap-1.5">
                <button type="button" onClick={() => openHistory(h)}
                        className="cursor-pointer rounded border border-cyan-600/40 px-2 py-0.5 text-xs font-medium text-cyan-700 transition-colors hover:bg-cyan-50">
                  打开查看
                </button>
                <button type="button" onClick={() => reuseParams(h)}
                        className="cursor-pointer rounded border border-slate-300 px-2 py-0.5 text-xs font-medium text-slate-600 transition-colors hover:border-slate-500">
                  复用参数
                </button>
                <button type="button" onClick={() => deleteHistory(h.report_no)}
                        className="cursor-pointer rounded border border-transparent px-2 py-0.5 text-xs text-slate-400 transition-colors hover:border-red-200 hover:text-red-600">
                  删除
                </button>
              </span>
            </div>
          ))}
          {history.length === 0 && (
            <p className="py-2 text-xs text-slate-400">
              暂无历史报告——生成一次分析后，完整结果自动存档在这里。
            </p>
          )}
        </div>
      </details>

      {viewingHistory && (
        <div className="mt-6 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          正在查看历史报告 <b>{viewingHistory.report_no}</b>（存档时间 {viewingHistory.saved_at}）
          ——下方内容为该次存档的完整结果；如需重新分析，可点上方"复用参数"取回表单后再生成。
        </div>
      )}

      {result?.analysis_flow && (() => {
        const f = result.analysis_flow;
        const sevCls = (sv: string) =>
          sv === "高" ? "bg-red-50 text-red-700 border-red-200"
          : sv === "中" ? "bg-amber-50 text-amber-700 border-amber-200"
          : "bg-slate-50 text-slate-500 border-slate-200";
        return (
          <>
            {/* ── 分析逻辑总览（v14 C3）── */}
            {f.logic_chain && (() => {
              const lc = f.logic_chain;
              return (
              <div className="mt-8 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
                <div className="flex items-center gap-2.5">
                  <span className="rounded bg-brass px-2 py-0.5 text-[11px] font-bold text-white">总览</span>
                  <h2 className="text-base font-semibold text-ink">分析逻辑总览</h2>
                  <span className="text-xs text-slate-400">画像 → 路径 → 需求 → 量化，四层闭环</span>
                </div>
                <div className="mt-4 flex items-stretch gap-2">
                  {lc.steps.map((s, i) => (
                    <div key={i} className="flex flex-1 items-stretch gap-2">
                      <div className="flex-1 rounded-lg bg-paper/80 p-4">
                        <div className="flex items-center gap-1.5">
                          <span className="flex h-5 w-5 items-center justify-center rounded bg-ink text-[10px] font-bold text-white">{i + 1}</span>
                          <div className="text-xs font-semibold text-brass">{s.layer}</div>
                        </div>
                        <div className="mt-1.5 text-xs font-medium text-slate-700">{s.question}</div>
                        <div className="mt-1 text-xs leading-relaxed text-slate-500">{s.answer}</div>
                      </div>
                      {i < lc.steps.length - 1 && (
                        <div className="flex items-center" aria-hidden="true">
                          <span className="text-3xl font-bold text-brass">→</span>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                <p className="mt-3 text-xs leading-relaxed text-slate-400">{lc.chain_note}</p>
              </div>
              );
            })()}

            {/* ── 第二步：企业画像 ── */}
            <div className="mt-8 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
              <div className="flex items-center gap-2.5">
                <span className="flex h-6 w-6 items-center justify-center rounded bg-ink text-[11px] font-bold text-white">1</span>
                <h2 className="text-base font-semibold text-ink">企业画像</h2>
              </div>
              <div className="mt-4 grid gap-4 lg:grid-cols-3">
                <div className="rounded-lg bg-paper/80 p-4">
                  <div className="text-xs font-medium text-brass">主体身份</div>
                  <div className="mt-1.5 text-sm font-medium text-slate-900">{f.company_profile.identity.company_name}</div>
                  <div className="mt-0.5 text-xs text-slate-500">{f.company_profile.identity.company_id} · {f.company_profile.identity.commodity} · 基准期 {f.company_profile.identity.period}</div>
                </div>
                <div className="rounded-lg bg-paper/80 p-4">
                  <div className="text-xs font-medium text-brass">业务与模式</div>
                  <div className="mt-1.5 space-y-0.5 text-xs text-slate-600">
                    <div>商品依赖：{f.company_profile.business.commodity_dependence ?? "—"}</div>
                    <div>采购模式：{f.company_profile.business.procurement_mode ?? "—"}</div>
                  </div>
                </div>
                <div className="rounded-lg bg-paper/80 p-4">
                  <div className="text-xs font-medium text-brass">套保现状</div>
                  <div className="mt-1.5 space-y-1 text-xs text-slate-600">
                    <div className="font-medium text-slate-800">{f.company_profile.business.started_plain ?? "已开展套保业务"}</div>
                    <div className="leading-relaxed">{f.company_profile.business.hedging_status_plain ?? "套保覆盖程度未知"}</div>
                  </div>
                </div>
              </div>
              {(f.company_profile.identity.lead || f.company_profile.identity.overview) && (
                <div className="mt-4 rounded-lg border border-cyan-100 bg-cyan-50/40 p-4">
                  <div className="text-xs font-medium text-cyan-700">企业是谁</div>
                  {f.company_profile.identity.lead && (
                    <p className="mt-1 text-sm leading-relaxed text-slate-800">
                      {f.company_profile.identity.lead}
                    </p>
                  )}
                  {f.company_profile.identity.overview && (
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
                      {f.company_profile.identity.overview}
                    </p>
                  )}
                </div>
              )}
              <div className="mt-4 rounded-lg bg-slate-50 p-3.5">
                <div className="text-xs font-medium text-brass">画像结论</div>
                <p className="mt-1 text-sm leading-relaxed text-slate-700">{f.company_profile.conclusion}</p>
              </div>
            </div>

            {/* ── 第二步：风险传导路径 ── */}
            <div className="mt-6 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
              <div className="flex items-center gap-2.5">
                <span className="flex h-6 w-6 items-center justify-center rounded bg-ink text-[11px] font-bold text-white">2</span>
                <h2 className="text-base font-semibold text-ink">风险传导路径</h2>
                <span className="text-xs text-slate-400">主到次排列 · 确定性推导</span>
              </div>
              <div className="mt-4 space-y-3">
                {f.risk_paths.map((rp) => (
                  <div key={rp.path_id} className="rounded-lg border border-slate-200 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-sm font-semibold text-slate-900">{rp.name}</div>
                      <span className={`rounded border px-2 py-0.5 text-xs ${sevCls(rp.severity)}`}>
                        严重度：{rp.severity}
                      </span>
                    </div>
                    <div className="mt-1.5 text-xs text-slate-400">{rp.transmission}</div>
                    <div className="mt-1.5 text-xs text-slate-500">依据：{rp.support}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* ── 第二步：风险管理需求 ── */}
            <div className="mt-6 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
              <div className="flex items-center gap-2.5">
                <span className="flex h-6 w-6 items-center justify-center rounded bg-ink text-[11px] font-bold text-white">3</span>
                <h2 className="text-base font-semibold text-ink">风险管理需求</h2>
                <span className="text-xs text-slate-400">按优先级排列</span>
              </div>
              <div className="mt-4 space-y-2">
                {f.risk_management_requirement.map((q, i) => (
                  <div key={i} className="flex items-start gap-3 rounded-lg border border-slate-200 p-3.5">
                    <span className={`shrink-0 rounded px-2 py-0.5 text-xs font-medium
                                      ${q.priority === "高" ? "bg-red-50 text-red-700"
                                        : q.priority === "中" ? "bg-amber-50 text-amber-700"
                                        : "bg-slate-100 text-slate-500"}`}>
                      {q.priority}
                    </span>
                    <div>
                      <div className="text-sm font-medium text-slate-900">{q.requirement}</div>
                      <div className="mt-0.5 text-xs text-slate-500">依据：{q.basis}</div>
                      {q.addresses_path && (
                        <div className="mt-0.5 text-xs text-slate-400">针对传导路径：{q.addresses_path}</div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            {/* ── 第二步：风险量化（敏感性 + 历史情景重放）── */}
            {f.risk_quant && (() => {
              const q = f.risk_quant;
              const impCls = (v: number) =>
                v > 0 ? "text-red-600" : v < 0 ? "text-emerald-600" : "text-slate-500";
              // 毛利率 Δ 列反向：负=压缩=红、正=改善=绿
              const impClsGm = (v: number) =>
                v < 0 ? "text-red-600" : v > 0 ? "text-emerald-600" : "text-slate-500";
              return (
                <div className="mt-6 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-6 w-6 items-center justify-center rounded bg-ink text-[11px] font-bold text-white">4</span>
                    <h2 className="text-base font-semibold text-ink">风险量化</h2>
                    <span className="text-xs text-slate-400">价格敏感性 · 历史情景重放 · VaR 在险值 · 确定性计算</span>
                  </div>
                  {!q.available ? (
                    <div className="mt-4 rounded-lg bg-amber-50 p-4 text-sm leading-relaxed text-amber-800">
                      {q.note}
                      {typeof q.lc_vol_annual === "number" && (
                        <div className="mt-2 text-xs text-amber-700">
                          行情侧可算项：LC 主力连续年化波动率
                          {" "}{(q.lc_vol_annual * 100).toFixed(1)}%（近 {q.price_meta?.days ?? "—"} 个交易日，
                          来源 {q.price_meta?.source ?? "—"}）。
                        </div>
                      )}
                    </div>
                  ) : (
                    <>
                      {q.framing?.conclusion && (
                        <div className="mt-4 rounded-lg border-l-4 border-cyan-600 bg-cyan-50/70 p-4 text-sm leading-relaxed text-cyan-950">
                          <b>量化结论——面临什么风险、敞口多大：</b>{q.framing.conclusion}
                        </div>
                      )}
                      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                        <div className="rounded-lg bg-paper/80 p-4">
                          <div className="text-xs font-medium text-brass">LC 年化波动率</div>
                          <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                            {(q.lc_vol_annual ?? 0) * 100 >= 0 ? `${((q.lc_vol_annual ?? 0) * 100).toFixed(1)}%` : "—"}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-500">近 {q.price_meta?.days ?? "—"} 个交易日结算价，来源 {q.price_meta?.source ?? "—"}</div>
                        </div>
                        <div className="rounded-lg bg-paper/80 p-4">
                          <div className="text-xs font-medium text-brass">碳酸锂年采购成本</div>
                          <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{q.lithium_cost_yi} 亿元</div>
                          <div className="mt-0.5 text-xs text-slate-500">成本占比 B1 {(q.b1 ?? 0) * 100 >= 0 ? `${Math.round((q.b1 ?? 0) * 10000) / 100}%` : "—"} × 营业成本</div>
                        </div>
                        <div className="rounded-lg bg-paper/80 p-4">
                          <div className="text-xs font-medium text-brass">测算基数</div>
                          <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">收入 {q.revenue_yi} 亿元</div>
                          <div className="mt-0.5 text-xs text-slate-500">毛利率影响（pp）= 成本影响 ÷ 营业总收入</div>
                        </div>
                        <div className="rounded-lg bg-paper/80 p-4">
                          <div className="text-xs font-medium text-brass">套保剩余裸露</div>
                          <div className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                            {q.net_ratio == null ? "未知"
                              : q.net_ratio >= 0 ? `${(q.net_ratio * 100).toFixed(1)}%`
                              : `超配 ${(Math.abs(q.net_ratio) * 100).toFixed(1)}%`}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-500">
                            {q.net_ratio == null ? "覆盖率不可算，净列不折算"
                              : q.net_ratio >= 0 ? "1 - 年末覆盖率 C1 线性折算"
                              : "超出部分为投机敞口（净列反号）"}
                          </div>
                        </div>
                      </div>
                      <div className="mt-5">
                        <div className="text-sm font-semibold text-slate-900">价格敏感性表</div>
                        <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
                          <table className="w-full text-left text-sm">
                            <thead>
                              <tr className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                                <th className="px-4 py-2.5 font-medium">碳酸锂价格变动</th>
                                <th className="px-4 py-2.5 font-medium">营业成本影响</th>
                                <th className="px-4 py-2.5 font-medium">毛利率影响</th>
                                <th className="px-4 py-2.5 font-medium">套保后净毛利率影响</th>
                              </tr>
                            </thead>
                            <tbody className="tabular-nums">
                              {(q.sensitivity ?? []).map((r) => (
                                <tr key={r.label} className="border-b border-slate-100 last:border-0">
                                  <td className="px-4 py-2.5 font-medium text-slate-900">{r.label}</td>
                                  <td className={`px-4 py-2.5 ${impCls(r.cost_impact_yi)}`}>
                                    {r.cost_impact_yi > 0 ? "+" : ""}{r.cost_impact_yi} 亿元
                                  </td>
                                  <td className={`px-4 py-2.5 ${impClsGm(r.gm_impact_pp ?? 0)}`}>
                                    {r.gm_impact_pp == null ? "—" : `${r.gm_impact_pp > 0 ? "+" : ""}${r.gm_impact_pp} pp`}
                                  </td>
                                  <td className={`px-4 py-2.5 ${impClsGm(r.net_gm_impact_pp ?? 0)}`}>
                                    {r.net_gm_impact_pp == null ? "—" : `${r.net_gm_impact_pp > 0 ? "+" : ""}${r.net_gm_impact_pp} pp`}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                      <div className="mt-5">
                        <div className="text-sm font-semibold text-slate-900">历史情景重放</div>
                        <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
                          <table className="w-full text-left text-sm">
                            <thead>
                              <tr className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                                <th className="px-4 py-2.5 font-medium">情景</th>
                                <th className="px-4 py-2.5 font-medium">年度涨跌幅</th>
                                <th className="px-4 py-2.5 font-medium">营业成本影响</th>
                                <th className="px-4 py-2.5 font-medium">毛利率影响</th>
                                <th className="px-4 py-2.5 font-medium">套保后净毛利率影响</th>
                              </tr>
                            </thead>
                            <tbody className="tabular-nums">
                              {(q.scenario_replay ?? []).map((r) => (
                                <tr key={r.year} className="border-b border-slate-100 last:border-0">
                                  <td className="px-4 py-2.5 font-medium text-slate-900">
                                    {r.year} 年
                                    <span className="ml-2 text-xs font-normal text-slate-400">{r.window}</span>
                                  </td>
                                  <td className={`px-4 py-2.5 ${impCls(r.price_change)}`}>{r.label}</td>
                                  <td className={`px-4 py-2.5 ${impCls(r.cost_impact_yi)}`}>
                                    {r.cost_impact_yi > 0 ? "+" : ""}{r.cost_impact_yi} 亿元
                                  </td>
                                  <td className={`px-4 py-2.5 ${impClsGm(r.gm_impact_pp ?? 0)}`}>
                                    {r.gm_impact_pp == null ? "—" : `${r.gm_impact_pp > 0 ? "+" : ""}${r.gm_impact_pp} pp`}
                                  </td>
                                  <td className={`px-4 py-2.5 ${impClsGm(r.net_gm_impact_pp ?? 0)}`}>
                                    {r.net_gm_impact_pp == null ? "—" : `${r.net_gm_impact_pp > 0 ? "+" : ""}${r.net_gm_impact_pp} pp`}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                      {q.var && (
                        <div className="mt-5">
                          <div className="text-sm font-semibold text-slate-900">
                            风险在险值（VaR）
                            <span className="ml-2 text-xs font-normal text-slate-400">{q.var.method} · 日度 · 样本 {q.var.sample_days} 个交易日</span>
                          </div>
                          <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
                            <table className="w-full text-left text-sm">
                              <thead>
                                <tr className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                                  <th className="px-4 py-2.5 font-medium">方向</th>
                                  <th className="px-4 py-2.5 font-medium">置信</th>
                                  <th className="px-4 py-2.5 font-medium">单日价格变动</th>
                                  <th className="px-4 py-2.5 font-medium">成本端影响</th>
                                  <th className="px-4 py-2.5 font-medium">毛利率影响</th>
                                  <th className="px-4 py-2.5 font-medium">套保后净影响</th>
                                </tr>
                              </thead>
                              <tbody className="tabular-nums">
                                {(q.var.rows ?? []).map((r, i) => (
                                  <tr key={i} className="border-b border-slate-100 last:border-0">
                                    <td className="px-4 py-2.5 font-medium text-slate-900">{r.direction}</td>
                                    <td className="px-4 py-2.5 text-slate-500">{r.conf}</td>
                                    <td className={`px-4 py-2.5 ${impCls(r.gm_impact_pp ?? 0)}`}>{r.label}</td>
                                    <td className={`px-4 py-2.5 ${impCls(r.cost_impact_yi)}`}>{r.cost_impact_yi > 0 ? "+" : ""}{r.cost_impact_yi} 亿元</td>
                                    <td className={`px-4 py-2.5 ${impClsGm(r.gm_impact_pp ?? 0)}`}>{r.gm_impact_pp == null ? "—" : `${r.gm_impact_pp > 0 ? "+" : ""}${r.gm_impact_pp} pp`}</td>
                                    <td className={`px-4 py-2.5 ${impClsGm(r.net_gm_impact_pp ?? 0)}`}>{r.net_gm_impact_pp == null ? "—" : `${r.net_gm_impact_pp > 0 ? "+" : ""}${r.net_gm_impact_pp} pp`}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                          <p className="mt-1.5 text-xs text-slate-400">{q.var.note}</p>
                        </div>
                      )}
                      {q.relation_note && (
                        <div className="mt-4 rounded-lg border border-cyan-200 bg-cyan-50/60 p-3.5 text-xs leading-relaxed text-cyan-900">
                          <b>与案例对比的关系：</b>{q.relation_note}
                        </div>
                      )}
                      <div className="mt-4 space-y-1 rounded-lg bg-slate-50 p-3.5">
                        {(q.notes ?? []).map((n, i) => (
                          <p key={i} className="text-xs leading-relaxed text-slate-500">{n}</p>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              );
            })()}
          </>
        );
      })()}

      {result && (result.scatter?.length ?? 0) > 0 && (() => {
        const top3 = [...(result.scatter ?? [])]
          .filter((d) => d.adoption !== "target")
          .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
          .slice(0, 3);
        return (
        <div className="mt-6 rounded-xl border border-ink/10 bg-white p-6 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
          <div className="flex items-center gap-2.5">
            <span className="flex h-6 w-6 items-center justify-center rounded bg-ink text-[11px] font-bold text-white">5</span>
            <h2 className="text-base font-semibold text-ink">与本企业风险最相近的案例企业</h2>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            下方列出案例库中与本企业风险结构最相近的三家企业。横轴为相似水平（0–100%，越长越相近）；
            纵轴为案例企业（按相似度从高到低排列）。点击条形可进入对应企业档案页，查看其套保策略与经验教训。
            <span className="mt-2 block text-cyan-900">与上方「风险量化」的关系：量化测<b>本企业敞口有多大</b>（价格到利润的数学映射），
            这里给出<b>同结构企业在此覆盖水平上的实证经验</b>——两者共用覆盖率口径互相校验：一个是测量，一个是证据。</span>
          </p>
          <div className="mt-5 space-y-4">
            {top3.map((d, i) => (
              <div
                key={d.company_id}
                className="cursor-pointer"
                onClick={() => router.push(`/company/${encodeURIComponent(d.company_id)}`)}
                role="link"
                tabIndex={0}
                onKeyDown={(e) => { if (e.key === "Enter") router.push(`/company/${encodeURIComponent(d.company_id)}`); }}
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-800">
                    <span className="mr-1.5 inline-flex h-4 w-4 items-center justify-center rounded bg-ink text-[10px] font-bold text-white">{i + 1}</span>
                    {d.company_name}
                  </span>
                  <span className="tabular-nums font-semibold text-cyan-700">{Math.round((d.score ?? 0) * 100)}% 相似</span>
                </div>
                <div className="mt-1 h-5 w-full overflow-hidden rounded bg-slate-100">
                  <div
                    className="h-full rounded bg-gradient-to-r from-cyan-600 to-cyan-400 transition-all"
                    style={{ width: `${Math.round((d.score ?? 0) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-400">
            相似度度量的是风险结构（行业、敞口方向、成本结构）的相近程度——结构越相近，该企业的套保经验与教训对贵司越有参照价值；
            榜单按风险结构相近度排序，好案例与反面教材同榜——学习标杆只在治理与结果双优的好同学中选取（选择理由见下方"套保策略"的"标杆选择"）。
          </p>
        </div>
        );
      })()}

      {result && (
        <div className="mt-8" id="report-area">
          <div className="rounded-lg border border-slate-200 bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold text-slate-900">{pretty.title}</h2>
              <div className="flex flex-col items-end gap-1.5">
                {isAdmin && result?.bundle && (
                  <button type="button" onClick={downloadBundle}
                          className="cursor-pointer rounded-lg border border-ink/20 px-3 py-1.5
                                     text-xs font-medium text-ink transition-colors hover:border-brass hover:text-brass">
                    下载 JSON（CaseAnalysisBundle）
                  </button>
                )}
                <button type="button" onClick={downloadPdf}
                        className="cursor-pointer rounded-lg border border-ink/20 px-3 py-1.5
                                   text-xs font-medium text-ink transition-colors hover:border-brass hover:text-brass">
                  下载报告 PDF
                </button>
              </div>
            </div>
            {pretty.chips.length > 0 && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                {pretty.chips.map((c) => (
                  <span
                    key={c}
                    className="rounded-full bg-cyan-50 px-2.5 py-0.5 text-xs text-cyan-800"
                  >
                    {c}
                  </span>
                ))}
              </div>
            )}
            {pretty.notes.length > 0 && (
              <p className="mt-2 text-xs text-slate-400">{pretty.notes.join("；")}</p>
            )}
            <div className="mt-4 border-t border-slate-100 pt-4 text-sm leading-relaxed [&_h2]:mt-5 [&_h2]:text-base [&_h2]:font-semibold [&_h2]:text-slate-900 [&_h3]:mt-3 [&_h3]:font-semibold [&_strong]:font-semibold [&_strong]:text-red-600 [&_table]:my-2 [&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:border-slate-300 [&_th]:bg-slate-100 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_td]:border [&_td]:border-slate-300 [&_td]:px-2 [&_td]:py-1">
              <Markdown text={pretty.bodyMd} />
              {pretty.gapFold && (
                <details className="my-3 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
                  <summary className="cursor-pointer text-sm font-medium text-slate-600 hover:text-slate-900">
                    {pretty.gapFold.summary}（点击展开）
                  </summary>
                  <div className="mt-2 text-sm leading-relaxed text-slate-700">
                    <Markdown text={pretty.gapFold.body} />
                  </div>
                </details>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
