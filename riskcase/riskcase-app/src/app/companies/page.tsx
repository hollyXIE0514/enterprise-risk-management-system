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

// v37：统一工作台嵌入形态（sessionStorage 由 AppChrome 按 ?embed=1 写入）
function useEmbed(): boolean {
  const [embed, setEmbed] = useState(false);
  useEffect(() => { setEmbed(sessionStorage.getItem("rc_embed") === "1"); }, []);
  return embed;
}

// 配备分期仿真台账、可在统一工作台里跑完整测算流程的预设案例（与工作台口径一致）
const WORKBENCH_RUNNABLE = new Set(["301358.SZ"]);

export default function CompaniesPage() {
  const ready = useRequireAuth();
  const embed = useEmbed();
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

  // 嵌入态：通知统一工作台以预设案例新建仿真任务（湖南裕能多方案仿真）
  const newWorkbenchTask = (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    window.parent.postMessage({ type: "riskcase-new" }, "*");
  };

  if (!ready) return null;

  return (
    <div className={embed ? "" : ""}>
      <h1 className="text-2xl font-semibold">案例库</h1>
      <p className="mt-2 text-slate-600">
        案例库全部企业档案——点击企业卡片进入 Wiki 详情页；企业之间可互相跳转。
        {embed && <span className="ml-1">标有「可测算」的案例可在工作台里跑完整仿真流程。</span>}
      </p>
      {error && <p className="mt-4 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {!companies && !error && <p className="mt-6 text-sm text-slate-500">读取中…</p>}
      {companies && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          {companies.map((c) => {
            const runnable = WORKBENCH_RUNNABLE.has(c.company_id);
            return (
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
                {embed && runnable && (
                  <div className="mt-3 flex items-center gap-2">
                    <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-medium text-teal-700">可测算</span>
                    <button
                      type="button"
                      onClick={newWorkbenchTask}
                      className="cursor-pointer rounded-md bg-teal-600 px-3 py-1 text-xs font-medium text-white
                                 transition-colors hover:bg-teal-700"
                    >
                      用此案例新建仿真 →
                    </button>
                  </div>
                )}
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
