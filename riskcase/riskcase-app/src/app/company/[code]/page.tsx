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
  hedging_info?: { system: string; system_points?: string[];
                   process: string; ops_detail?: string[];
                   experience: string; experience_items?: string[] };
  hedging_notices?: { year: number; notice_date?: string; file?: string;
                      varieties?: string; instruments?: string[];
                      margin_cap_yi?: number | null; contract_cap_yi?: number | null;
                      rolling?: boolean; authorization_period?: string;
                      funding_source?: string; review_process?: string }[];
  strategy?: {
    strategy_label: string; good_or_bad: string; why: string;
    operations?: string[];
    operation_params?: string[];
    cov_explain?: string;
    structure: { system_disclosure: string; authorized_ratio_pct: number | null;
                 consecutive_years: number; instruments: string[];
                 effect_score_pct: number | null; real_position_evidence: boolean };
    practices: string[];
  };
  effect_verification?: {
    metric?: string;
    gm_volatility_pp?: number | null;
    negative_gm_years?: number;
    years_covered?: number[];
    classification?: string;
    classification_note?: string;
    lithium_vol_benchmark?: number;
    registered_param?: string;
  } | null;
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
            <p>{detail.overview}</p>
          ) : (
            <p>企业简介待补充。</p>
          )}
        </div>
      </div>

      {/* ── 套期保值信息：制度 / 流程 / 管理经验与成效 ──────────── */}
      <h2 className="mt-8 text-base font-semibold">套期保值信息</h2>
      <div className="mt-3 grid gap-4 lg:grid-cols-3">
        <div className="rounded-xl border border-ink/10 bg-white p-5 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
          <div className="text-xs font-medium tracking-wide text-brass">套期保值制度</div>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">
            {detail.hedging_info?.system || (hv ? hv.gates : "暂未收录该企业的套保制度公开信息")}
          </p>
          {(detail.hedging_info?.system_points?.length ?? 0) > 0 && (
            <ul className="mt-2 space-y-1 text-xs leading-relaxed text-slate-600">
              {(detail.hedging_info?.system_points ?? []).map((x, i) => (
                <li key={i}>· {x}</li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-xl border border-ink/10 bg-white p-5 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
          <div className="text-xs font-medium tracking-wide text-brass">套期保值流程</div>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">
            {detail.hedging_info?.process ||
              (hv && hv.announcements.length > 0
                ? `年度公告披露轨迹：${(hv.announcements as string[]).join(" → ")}`
                : reg ? `年度公告 ${(reg.announcements_2023_2025 as number) ?? "—"} 份（登记口径）` : "暂未收录披露记录")}
          </p>
          {(detail.hedging_info?.ops_detail?.length ?? 0) > 0 && (
            <ul className="mt-2 space-y-1 text-xs leading-relaxed text-slate-600">
              {(detail.hedging_info?.ops_detail ?? []).map((x, i) => (
                <li key={i}>· {x}</li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-xl border border-ink/10 bg-white p-5 shadow-[0_1px_2px_rgba(11,27,43,0.05)]">
          <div className="text-xs font-medium tracking-wide text-brass">管理经验与教训</div>
          {(detail.hedging_info?.experience_items?.length ?? 0) > 0 ? (
            <ul className="mt-2 space-y-1.5 text-sm leading-relaxed text-slate-700">
              {(detail.hedging_info?.experience_items ?? []).map((x, i) => (
                <li key={i} className="whitespace-normal">· {x}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm leading-relaxed text-slate-700">
              {detail.hedging_info?.experience ||
                (hv ? (hv.venue_gfex ? "交易场所含广州期货交易所，交易所连接深度领先同业。" : "交易场所未点名广期所。") : "暂未收录")}
            </p>
          )}
        </div>
      </div>

      {(detail.hedging_notices?.length ?? 0) > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 text-slate-500">
                <th className="px-3 py-2 text-left font-medium">授权年度</th>
                <th className="px-3 py-2 text-left font-medium">保证金及权利金上限</th>
                <th className="px-3 py-2 text-left font-medium">最高合约价值上限</th>
                <th className="px-3 py-2 text-left font-medium">交易工具</th>
                <th className="px-3 py-2 text-left font-medium" title="可循环滚动 = 额度为任一时点的占用上限，平仓释放后可再次开仓，无需重新审议；它不是全年累计发生额">额度规则（可循环滚动 = 任一时点占用上限，平仓释放后可再开仓）</th>
                <th className="px-3 py-2 text-left font-medium">公告出处</th>
              </tr>
            </thead>
            <tbody>
              {detail.hedging_notices!.map((n) => (
                <tr key={String(n.year) + String(n.notice_date)} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium text-slate-800">{n.year} 年度</td>
                  <td className="px-3 py-2 tabular-nums">{n.margin_cap_yi != null ? n.margin_cap_yi + " 亿元" : "—"}</td>
                  <td className="px-3 py-2 tabular-nums">{n.contract_cap_yi != null ? n.contract_cap_yi + " 亿元" : "—"}</td>
                  <td className="px-3 py-2">{n.instruments?.join("、") || "—"}</td>
                  <td className="px-3 py-2">{n.rolling ? "额度可循环滚动使用" : "—"}</td>
                  <td className="px-3 py-2 text-slate-400">{n.file?.slice(0, 40)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {detail.effect_verification && (() => {
        const ev = detail.effect_verification;
        const cls = ev.classification ?? "INSUFFICIENT_DATA";
        const stable = cls === "STABLE_EFFECTIVE";
        const badge = stable ? "效果验证：利润平稳"
          : cls === "VOLATILE_UNVERIFIED" ? "效果存疑：利润波动剧烈"
          : "样本不足：效果未验证";
        const cls2 = stable ? "bg-emerald-50 text-emerald-700 border-emerald-200"
          : cls === "VOLATILE_UNVERIFIED" ? "bg-red-50 text-red-700 border-red-200"
          : "bg-slate-50 text-slate-500 border-slate-200";
        return (
          <>
            <h2 className="mt-8 text-base font-semibold">套保效果验证</h2>
            <div className={`mt-3 rounded-lg border p-5 text-sm ${cls2}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-base font-semibold">{badge}</span>
                <span className="text-xs opacity-80">数据区间 {ev.years_covered?.join(" / ")}</span>
              </div>
              <div className="mt-3 grid gap-2 text-xs sm:grid-cols-3">
                <div>毛利率年度波动：<span className="font-semibold">{ev.gm_volatility_pp ?? "—"} pp</span></div>
                <div>负毛利年度：<span className="font-semibold">{ev.negative_gm_years ?? 0} 年</span></div>
                <div>对照基准：碳酸锂年化波动 {ev.lithium_vol_benchmark ? Math.round(ev.lithium_vol_benchmark * 100) : "—"}%</div>
              </div>
              <p className="mt-2 text-xs opacity-80">{ev.classification_note}</p>
            </div>
          </>
        );
      })()}

      {detail.strategy && (() => {
        const sp = detail.strategy;
        const good = sp.good_or_bad === "好同学";
        const bad = sp.good_or_bad === "坏同学";
        const cls = good ? "bg-emerald-50 text-emerald-700 border-emerald-200"
          : bad ? "bg-red-50 text-red-700 border-red-200"
          : "bg-slate-50 text-slate-500 border-slate-200";
        return (
          <>
            <h2 className="mt-8 text-base font-semibold">套保策略画像</h2>
            <div className={"mt-3 rounded-lg border p-5 text-sm " + cls}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-base font-semibold">{sp.strategy_label}</span>
              </div>
              <p className="mt-2 text-xs leading-relaxed opacity-90">{sp.why}</p>
              {(sp.operation_params?.length ?? 0) > 0 && (
                <div className="mt-2 border-t border-current/10 pt-2">
                  <div className="text-xs font-medium opacity-90">套保策略推演：</div>
                  <ul className="mt-1 list-inside list-decimal space-y-0.5 text-xs leading-relaxed opacity-90">
                    {(sp.operation_params ?? []).map((x, i) => <li key={i}>{x}</li>)}
                  </ul>
                </div>
              )}
              <div className="mt-3 grid gap-2 text-xs sm:grid-cols-4">
                <div>制度：{sp.structure.system_disclosure}</div>
                <div>套保额度占年成本：{sp.structure.authorized_ratio_pct != null ? sp.structure.authorized_ratio_pct + "%" : "未披露"}</div>
                <div>连续披露：{sp.structure.consecutive_years} 年</div>
                <div>工具组合：{sp.structure.instruments?.join("、") || "未披露"}</div>
              </div>
            </div>
          </>
        );
      })()}

      {isAdmin && detail.data_gaps.length > 0 && (
        <>
          <h2 className="mt-8 text-base font-semibold">数据缺口（管理员可见）</h2>
          <ul className="mt-3 space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
            {detail.data_gaps.map((g, i) => <li key={i}>· {g}</li>)}
          </ul>
        </>
      )}

      {demo && (
        <p className="mt-8 rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs leading-relaxed text-amber-800">
          本企业档案部分内容为仿真数据，若需应用到实际分析中，请慎重考虑。
        </p>
      )}
    </div>
  );
}

