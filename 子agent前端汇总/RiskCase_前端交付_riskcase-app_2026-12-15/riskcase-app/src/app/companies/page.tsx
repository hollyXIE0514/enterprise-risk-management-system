"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { API_BASE, apiFetch, useRequireAuth } from "@/lib/auth-client";
import { pct, redLabel, redCls, sourceLabel, sourceCls } from "@/lib/format";

type Card = {
  company_id: string;
  company_name: string;
  commodity: string;
  direction_code: string;
  main_business: string;
  period: string;
  source_type: string;
  c1: number | null;
  c2: number | null;
  coverage_simulated: boolean;
  red_line_status: string;
};

export default function CompaniesPage() {
  const ready = useRequireAuth();
  const [companies, setCompanies] = useState<Card[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch(`${API_BASE}/api/companies`)
      .then(async (r) => {
        if (r.status === 401) { window.location.href = "/login"; return; }
        if (!r.ok) throw new Error(`读取失败（HTTP ${r.status}）`);
        setCompanies((await r.json()).companies);
      })
      .catch(() => setError("无法连接引擎 API——请确认后端已启动：python -m uvicorn src.lib.api:app --port 8000"));
  }, []);

  if (!ready) return null;

  return (
    <div>
      <h1 className="text-2xl font-semibold">案例库</h1>
      <p className="mt-2 text-slate-600">
        案例库全部企业档案——点击企业卡片进入 Wiki 详情页；企业之间可互相跳转。
      </p>
      {error && <p className="mt-4 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {!companies && !error && <p className="mt-6 text-sm text-slate-500">读取中…</p>}
      {companies && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          {companies.map((c) => (
            <Link
              key={c.company_id}
              href={`/company/${encodeURIComponent(c.company_id)}`}
              className="cursor-pointer rounded-lg border border-slate-200 bg-white p-5 transition-colors hover:border-cyan-600"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium text-slate-900">{c.company_name}</div>
                  <div className="mt-0.5 text-xs text-slate-500">{c.company_id} · {c.period}</div>
                </div>
                <span className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-xs ${sourceCls(c.source_type)}`}>
                  {sourceLabel(c.source_type)}
                </span>
              </div>
              <p className="mt-2 line-clamp-2 text-sm text-slate-600">{c.main_business}</p>
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">
                  C1 {pct(c.c1)}{c.coverage_simulated && "（仿真）"}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">
                  C2 {pct(c.c2)}
                </span>
                <span className={`rounded border px-2 py-0.5 ${redCls(c.red_line_status)}`}>
                  {redLabel(c.red_line_status)}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">
                  {c.direction_code === "INPUT_COST" ? "成本端" : "收入端"}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
