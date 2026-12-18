"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Markdown from "@/components/markdown";
import SimilarityScatter, { type ScatterDot } from "@/components/similarity-scatter";
import { API_BASE, apiFetch, useRequireAuth } from "@/lib/auth-client";

// 表单字段定义（与引擎 CompanyForm 一致；demo: true 的字段常用仿真值占位）
type FieldDef = {
  name: string;
  label: string;
  type: "text" | "number" | "select";
  options?: string[];
  group: string;
  demo?: boolean;
  placeholder?: string;
};

const FIELDS: FieldDef[] = [
  { name: "company_id", label: "证券代码", type: "text", group: "基本信息" },
  { name: "company_name", label: "企业全称", type: "text", group: "基本信息" },
  { name: "commodity", label: "商品品种", type: "text", group: "基本信息", placeholder: "留空默认碳酸锂" },
  { name: "main_business", label: "主营业务", type: "text", group: "基本信息" },
  { name: "as_of", label: "基准日", type: "text", group: "基本信息", placeholder: "留空默认 2025（最近完整年度）" },
  { name: "direction", label: "敞口方向", type: "select", options: ["买入", "卖出"], group: "经营与敞口" },
  { name: "lithium_dependence", label: "商品依赖程度", type: "select", options: ["主原料", "辅料之一", "边缘"], group: "经营与敞口" },
  { name: "lithium_cost_ratio", label: "商品成本占比（0-1）", type: "number", group: "经营与敞口" },
  { name: "revenue_100m", label: "年营收（亿元）", type: "number", group: "经营与敞口" },
  { name: "cost_total_100m", label: "营业成本（亿元）", type: "number", group: "经营与敞口" },
  { name: "procurement_mode", label: "采购模式", type: "select", options: ["长协为主", "混合", "散单为主"], group: "经营与敞口" },
  { name: "notional_end_100m", label: "期末名义金额（亿元）", type: "number", group: "套保情况", demo: true },
  { name: "notional_purchased_100m", label: "本期购入名义金额（亿元）", type: "number", group: "套保情况", demo: true },
  { name: "futures_ratio", label: "期货占衍生品比例（0-1）", type: "number", group: "套保情况", demo: true },
  { name: "hedge_years_disclosed", label: "已披露套保年数", type: "number", group: "套保情况", demo: true },
  { name: "hedge_years_required", label: "应披露套保年数", type: "number", group: "套保情况" },
  { name: "debt_ratio", label: "资产负债率（0-1）", type: "number", group: "财务韧性" },
  { name: "gross_margin", label: "毛利率（0-1）", type: "number", group: "财务韧性" },
  { name: "ocf_to_revenue", label: "经营现金流/营收（0-1）", type: "number", group: "财务韧性" },
];

const GROUPS = ["基本信息", "经营与敞口", "套保情况", "财务韧性"];
const API = "http://localhost:8000";

type UploadedDoc = { filename: string; chars: number; scanned: boolean };

type AnalysisResult = {
  report_analyst: string;
  report_boss: string;
  scatter?: ScatterDot[];
  [key: string]: unknown;
};

// 报告文本（引擎终端排版）→ 网页呈现：首行拆为标题+元信息徽章，
// 【小节】转 ## 标题，去掉 ==== / ---- 分隔线，普通行尾双空格强制换行。
// 仅呈现层转换，引擎输出与 CLI 排版不变。
function prettifyReport(text: string): { title: string; chips: string[]; notes: string[]; bodyMd: string } {
  const lines = text.split("\n");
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
      body.push(`## ${head[1]}`);
      if (head[2].trim()) body.push(`${head[2].trim()}  `);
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
  return { title, chips, notes, bodyMd: body.join("\n") };
}

export default function AnalyzePage() {
  const router = useRouter();
  // 认证守卫：/api/me 服务器侧验证会话（token 存在不等于有效），未登录/失效回登录页
  const ready = useRequireAuth();
  const [values, setValues] = useState<Record<string, string>>({
    direction: "买入",
    lithium_dependence: "主原料",
    procurement_mode: "混合",
    hedge_years_required: "3",
  });
  const [audience, setAudience] = useState<"analyst" | "boss">("analyst");
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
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
      for (const [k, v] of Object.entries(values)) {
        if (v === "") continue;
        fields[k] = numeric.has(k) ? Number(v) : v;
      }
      const resp = await apiFetch(`${API_BASE}/api/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ audience, fields, uploaded: uploaded.map((u) => u.filename) }),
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

  const report = result
    ? audience === "boss"
      ? result.report_boss
      : result.report_analyst
    : "";
  const pretty = prettifyReport(report);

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
        <p className="mt-1 text-xs text-slate-500">
          年报、套保公告等——文本将作为用户上传资料进入当次分析，并标注来源出处。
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
                <label key={f.name} className="block text-sm">
                  <span className="text-slate-700">
                    {f.label}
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
                      onChange={(e) => setField(f.name, e.target.value)}
                      placeholder={f.placeholder}
                      className={inputCls}
                    />
                  )}
                </label>
              ))}
            </div>
          </fieldset>
        ))}

        <div className="flex flex-wrap items-center gap-4 border-t border-slate-200 pt-4">
          <span className="text-sm text-slate-700">报告读者：</span>
          {([["analyst", "专业金融分析师"], ["boss", "企业管理者"]] as const).map(([v, label]) => (
            <label key={v} className="flex cursor-pointer items-center gap-1.5 text-sm">
              <input
                type="radio"
                name="audience"
                checked={audience === v}
                onChange={() => setAudience(v)}
                className="accent-cyan-600"
              />
              {label}
            </label>
          ))}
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

      {result && (result.scatter?.length ?? 0) > 0 && (
        <div className="mt-8 rounded-lg border border-slate-200 bg-white p-6">
          <h2 className="text-lg font-semibold">相似企业点阵图</h2>
          <p className="mt-1 text-sm text-slate-600">
            相似度带上每个圆点 = 一家案例企业（按相似度定位、错行避让重叠），下方按得分排序成卡；悬停看明细，点击进企业档案页（Wiki）。红色小点 = 已触红线，橙星 = 本企业基准。
          </p>
          <div className="mt-3">
            <SimilarityScatter dots={result.scatter ?? []} />
          </div>
        </div>
      )}

      {result && (
        <div className="mt-8">
          <div className="rounded-lg border border-slate-200 bg-white p-6">
            <h2 className="text-lg font-semibold text-slate-900">{pretty.title}</h2>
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
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
