"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { API_BASE, apiFetch, useRequireAuth } from "@/lib/auth-client";

type Card = {
  company_id: string;
  company_name: string;
  commodity: string;
  direction_code: string;
  period: string;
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
              className="group cursor-pointer rounded-xl border border-ink/10 bg-white p-5
                         shadow-[0_1px_2px_rgba(11,27,43,0.05)] transition-all duration-200
                         hover:-translate-y-0.5 hover:border-petrol/50 hover:shadow-lg"
            >
              <div className="flex items-center justify-between">
                <div className="font-display text-lg font-semibold tracking-wide text-ink">
                  {c.company_name}
                </div>
                <span aria-hidden className="text-slate-300 transition-all group-hover:translate-x-0.5 group-hover:text-petrol">
                  →
                </span>
              </div>
              <div className="mt-1.5 text-xs tabular-nums tracking-wide text-slate-400">{c.company_id}</div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
