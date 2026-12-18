"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { API_BASE, apiFetch, getRole, useRequireAuth } from "@/lib/auth-client";

type Detail = {
  company_id: string;
  company_name: string;
  commodity: string;
  direction_code: string;
  main_business: string;
  period: string;
  source_type: string;
  coverage_simulated?: boolean;
  a4_dependence?: string | null;
  overview?: string | null;
  overview_source?: string | null;
  overview_image?: string | null;
  hedge_registration?: Record<string, unknown> | null;
  hedging_verified?: Record<string, unknown> | null;
  metrics: Record<string, number | string | null>;
  data_gaps: string[];
  similar: {
    company_id: string; company_name: string; source_type: string;
    score: number | null; band: string | null; red_line_status: string | null;
    action: string | null;
  }[];
};

const pct = (v: number | string | null) =>
  v == null ? "未披露" : `${Math.round(Number(v) * 10000) / 100}%`;

const METRIC_LABELS: [string, string, "pct" | "yi" | "year" | "raw"][] = [
  ["c1", "年末套保覆盖率 C1", "pct"],
  ["c2", "换手覆盖率 C2", "pct"],
  ["gross_margin", "毛利率", "pct"],
  ["debt_ratio", "资产负债率", "pct"],
  ["ocf_to_revenue", "经营现金流/营收", "pct"],
  ["revenue_100m", "年营收", "yi"],
  ["cost_total_100m", "营业成本", "yi"],
  ["commodity_cost_ratio", "商品成本占比", "pct"],
  ["procurement_mode", "采购模式", "raw"],
  ["futures_ratio", "期货占衍生品比例", "pct"],
  ["hedge_years_disclosed", "已披露套保年数", "year"],
  ["hedge_years_required", "应披露套保年数", "year"],
  ["e1_price_percentile", "E1 价格历史分位", "pct"],
  ["e2_vol_percentile", "E2 波动历史分位", "pct"],
  ["e3_basis_rate", "E3 基差率", "pct"],
];

const fmtMetric = (v: number | string | null, kind: string) => {
  if (v == null) return null;
  if (typeof v === "string") return v;
  if (kind === "yi") return `${Math.round(v * 10) / 10} 亿元`;
  if (kind === "year") return `${v} 年`;
  return `${Math.round(v * 10000) / 100}%`;
};

export default function CompanyDetailPage() {
  const ready = useRequireAuth();
  const params = useParams<{ code: string }>();
  const code = decodeURIComponent(params.code);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");
  const [isAdmin, setIsAdmin] = useState(false);
  const [imgError, setImgError] = useState(false);

  useEffect(() => {
    setIsAdmin(getRole() === "admin");
    apiFetch(`${API_BASE}/api/company/${encodeURIComponent(code)}`)
      .then(async (r) => {
        if (r.status === 401) { window.location.href = "/login"; return; }
        if (r.status === 404) { setNotFound(true); return; }
        if (!r.ok) throw new Error(`读取失败（HTTP ${r.status}）`);
        setDetail(await r.json());
      })
      .catch(() => setError("无法连接引擎 API——请确认后端已启动：python -m uvicorn src.lib.api:app --port 8000"));
  }, [code]);

  if (!ready) return null;
  if (notFound) {
    return (
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-6 text-sm text-amber-800">
        案例库中不存在企业 <span className="font-medium">{code}</span>。
        <Link href="/companies" className="ml-2 text-cyan-700 underline">返回案例库</Link>
      </div>
    );
  }
  if (error) {
    return <p className="mt-6 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>;
  }
  if (!detail) {
    return <p className="mt-6 text-sm text-slate-500">读取中…</p>;
  }

  const demo = detail.source_type !== "REAL";
  const dirWord = detail.direction_code === "INPUT_COST" ? "成本端" : "产品端";
  const hv = (detail.hedging_verified ?? null) as {
    gates: string; announcements: string[]; venue_gfex: boolean; note?: string;
  } | null;
  const reg = (detail.hedge_registration ?? null) as {
    announcements_2023_2025?: number; venue?: string; note?: string;
  } | null;
  return (
    <div>
      {/* Wiki 面包屑 */}
      <div className="text-sm text-slate-500">
        <Link href="/companies" className="text-cyan-700 hover:underline">案例库</Link>
        <span className="mx-1">/</span>
        <span className="text-slate-700">{detail.company_name}</span>
      </div>

      <div className="mt-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{detail.company_name}</h1>
          <p className="mt-1 text-sm text-slate-500">
            {detail.company_id} · {detail.commodity} ·
            {dirWord} ·
            基准期 {detail.period}
          </p>
        </div>
        <span className={`rounded border px-2 py-1 text-xs ${demo ? "bg-amber-50 text-amber-700 border-amber-200" : "bg-emerald-50 text-emerald-700 border-emerald-200"}`}>
          {demo ? "仿真档案（演示数据）" : "真实转录（引文可溯）"}
        </span>
      </div>
      <p className="mt-2 text-sm text-slate-600">{detail.main_business}</p>
      {demo && (
        <p className="mt-3 rounded-md bg-amber-50 p-3 text-sm text-amber-800">
          本企业档案为仿真数据（DEMO_ASSUMPTION），数值仅作演示对照，不得作为真实结论引用。
        </p>
      )}

      {/* ── 企业概况：介绍 + 覆盖率图 ─────────────────────────── */}
      <h2 className="mt-8 text-base font-semibold">企业概况</h2>
      <div className="mt-3 grid gap-4 lg:grid-cols-3">
        <div className="flex items-center justify-center rounded-lg border border-slate-200 bg-white p-4">
          {detail.overview_image && !imgError ? (
            <img
              src={detail.overview_image}
              alt={`${detail.company_name} 标识`}
              className="max-h-32 w-full object-contain"
              onError={() => setImgError(true)}
            />
          ) : (
            <div className="flex h-24 w-24 items-center justify-center rounded-full bg-cyan-100 text-3xl font-semibold text-cyan-800">
              {(detail.company_name || "?").replace(/^深圳市|^湖北|^湖南|^四川|^山东|^江苏|^宁德时代/, "").slice(0, 1)}
            </div>
          )}
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-5 text-sm leading-relaxed text-slate-700 lg:col-span-2">
          {detail.overview ? (
            <p>
              {detail.overview}
              {detail.overview_source && (
                <span className="mt-1 block text-xs text-slate-400">来源：{detail.overview_source}</span>
              )}
            </p>
          ) : (
            <p>
              {detail.company_name}（{detail.company_id}）的{detail.main_business}
              为其主营业务；基准期 {detail.period}，碳酸锂为其
              {detail.a4_dependence ?? "原材料"}，敞口位于{dirWord}。
            </p>
          )}
          {hv && (
            <p className="mt-3">
              <span className="font-medium text-slate-900">套保概况（真实核验）：</span>
              公告 {hv.announcements.length} 份（{(hv.announcements as string[]).join("、")}）；
              交易场所{hv.venue_gfex ? "含广州期货交易所" : "未点名广期所"}；{hv.gates}。
            </p>
          )}
          {hv && (hv.note as string) && (
            <p className="mt-2 rounded-md bg-slate-50 p-2.5 text-xs text-slate-500">{hv.note}</p>
          )}
          {!hv && reg && (
            <p className="mt-3">
              <span className="font-medium text-slate-900">套保登记（演示口径）：</span>
              年度公告 {(reg.announcements_2023_2025 as number) ?? "—"} 份；
              场所：{(reg.venue as string) ?? "未披露"}
              {reg.note ? `；${reg.note}` : ""}。
            </p>
          )}
          <p className="mt-3 text-xs text-slate-500">
            {demo
              ? "本档案为仿真演示口径：除主营业务与真实核验块外，财务与覆盖率为演示值。"
              : "本档案数值为真实年报/公告转录，每条数值附引文与页码、可回溯核对。"}
          </p>
        </div>
      </div>

      <h2 className="mt-8 text-base font-semibold">关键指标</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {METRIC_LABELS.map(([key, label, kind]) => {
          const v = fmtMetric(detail.metrics[key], kind);
          const sim = detail.coverage_simulated && (key === "c1" || key === "c2") && v !== null;
          return (
            <div key={key} className="rounded-lg border border-slate-200 bg-white p-4">
              <div className="text-xs text-slate-500">{label}{sim ? "（仿真替代值）" : ""}</div>
              <div className={`mt-1 text-lg font-medium ${v === null ? "text-slate-400" : "text-slate-900"}`}>
                {v ?? "未披露"}
              </div>
              {v === null && <div className="mt-0.5 text-xs text-slate-400">资料未披露，未插补</div>}
            </div>
          );
        })}
      </div>

      <h2 className="mt-8 text-base font-semibold">相似企业</h2>
      <div className="mt-3 space-y-2">
        {detail.similar.map((s) => (
          <Link
            key={s.company_id}
            href={`/company/${encodeURIComponent(s.company_id)}`}
            className="block cursor-pointer rounded-lg border border-slate-200 bg-white p-4 transition-colors hover:border-cyan-600"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="font-medium text-slate-900">{s.company_name}</div>
              <div className="text-sm font-medium text-cyan-700">
                相似度 {s.score == null ? "未定级" : `${Math.round(s.score * 100)}%`}
              </div>
            </div>
            <div className="mt-2 h-1.5 w-full overflow-hidden rounded bg-slate-100">
              <div className="h-full rounded bg-cyan-500"
                   style={{ width: `${Math.round((s.score ?? 0) * 100)}%` }} />
            </div>
            <div className="mt-2 text-xs text-slate-500">
              {s.band ?? "—"} · {s.action ?? ""}
            </div>
          </Link>
        ))}
      </div>

      {isAdmin && detail.data_gaps.length > 0 && (
        <>
          <h2 className="mt-8 text-base font-semibold">数据缺口（管理员可见）</h2>
          <ul className="mt-3 space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
            {detail.data_gaps.map((g, i) => <li key={i}>· {g}</li>)}
          </ul>
        </>
      )}
    </div>
  );
}

