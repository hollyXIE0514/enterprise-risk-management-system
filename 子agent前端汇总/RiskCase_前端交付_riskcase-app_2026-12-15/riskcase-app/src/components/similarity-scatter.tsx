"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";

export type ScatterDot = {
  company_id: string;
  company_name: string;
  score: number | null;
  band: string | null;
  red_line_status: string | null;
  adoption: string;
  insufficient: boolean;
  c1: number | null;
  c2: number | null;
  c1_simulated?: boolean;
  d1: number | null;
  d2: number | null;
  d3: number | null;
  e1: number | null;
  e2: number | null;
  e3: number | null;
  a3: number | null;
  a4: string | null;
};

const COLORS: Record<string, string> = {
  target: "#b45309",
  referenceable: "#0e7490",
  not_referenceable: "#dc2626",
  background: "#64748b",
};
const LABELS: Record<string, string> = {
  target: "本企业基准",
  referenceable: "可参照",
  not_referenceable: "不可参照",
  background: "行业背景",
};
const LANE_TOPS = ["16%", "50%", "84%"];

const pctStr = (v: number | null, digits = 2) =>
  v == null ? "—" : `${Math.round(v * 100 * 10 ** digits) / 10 ** digits}%`;

/** 相似度最高 n 家 + 最低 n 家（不含本企业）；总数不足 2n 时全取。 */
export function selectTopBottom(cases: ScatterDot[], n = 5): ScatterDot[] {
  const sorted = [...cases].sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  if (sorted.length <= n * 2) return sorted;
  return [...sorted.slice(0, n), ...sorted.slice(sorted.length - n)];
}

/** 相似度带：全部案例企业（坐标唯一化：最小间距推移 + 越界等比回卷 + 泳道轮转）。 */
function BandAll({ cases, onHover, hover }: {
  cases: ScatterDot[]; onHover: (id: string | null) => void; hover: string | null;
}) {
  const router = useRouter();
  const placed = useMemo(() => {
    const arr: (ScatterDot & { left: number; lane: number })[] = cases
      .map((d) => ({ ...d, left: Math.max(1.5, Math.min(98.5, (d.score ?? 0) * 100)), lane: 0 }))
      .sort((a, b) => a.left - b.left);
    for (let i = 1; i < arr.length; i += 1) {
      if (arr[i].left - arr[i - 1].left < 2.4) arr[i].left = arr[i - 1].left + 2.4;
    }
    // 越界回卷：整体等比压缩回 [1.5, 98.5]，保持间距序不重叠
    const last = arr[arr.length - 1];
    if (last.left > 98.5) {
      const scale = (98.5 - arr[0].left) / (last.left - arr[0].left);
      for (const d of arr) d.left = arr[0].left + (d.left - arr[0].left) * scale;
    }
    arr.forEach((d, i) => {
      d.lane = i % 3;
    });
    return arr;
  }, [cases]);

  return (
    <div className="relative h-40 overflow-visible rounded-2xl border border-slate-200
                    bg-gradient-to-r from-slate-50 via-cyan-50/50 to-cyan-100/60">
      <div className="absolute inset-y-0 left-0 w-[35%] rounded-l-2xl bg-slate-200/50" />
      <div className="absolute inset-y-0 left-[35%] w-[40%] bg-cyan-100/40" />
      <div className="absolute inset-y-0 right-0 w-[25%] rounded-r-2xl bg-cyan-200/50" />
      <span className="absolute left-1/2 top-0 h-full w-px bg-cyan-300/70" />
      <div className="absolute inset-x-0 bottom-1">
        <div className="relative h-4 text-[10px] text-slate-500">
          {[0, 25, 50, 75, 100].map((t) => (
            <span key={t} className="absolute -translate-x-1/2" style={{ left: `${t}%` }}>
              {t}%
            </span>
          ))}
        </div>
      </div>
      <span className="absolute bottom-5 left-[17.5%] -translate-x-1/2 text-[10px] text-slate-400">
        行业背景区
      </span>
      <span className="absolute bottom-5 left-[55%] -translate-x-1/2 text-[10px] text-cyan-700/70">
        对照区
      </span>
      <span className="absolute bottom-5 left-[87.5%] -translate-x-1/2 text-[10px] font-medium text-cyan-800">
        高相似区 ≥75%
      </span>

      {placed.map((d) => (
        <button
          key={d.company_id}
          type="button"
          className={`absolute z-10 -translate-x-1/2 -translate-y-1/2 transition-transform
                      ${hover === d.company_id ? "z-20 scale-125" : "hover:z-20 hover:scale-110"}`}
          style={{ left: `${d.left}%`, top: LANE_TOPS[d.lane] }}
          onMouseEnter={() => onHover(d.company_id)}
          onMouseLeave={() => onHover(null)}
          onClick={() => router.push(`/company/${encodeURIComponent(d.company_id)}`)}
          aria-label={d.company_name}
        >
          <span
            className="flex h-4 w-4 items-center justify-center rounded-full ring-2 ring-white"
            style={{
              background: COLORS[d.adoption] ?? "#94a3b8",
              boxShadow: hover === d.company_id ? "0 4px 12px rgba(15,23,42,.25)" : "0 1px 3px rgba(15,23,42,.18)",
            }}
          />
          {d.red_line_status?.startsWith("hit") && (
            <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-red-500 ring-2 ring-white" />
          )}
        </button>
      ))}
    </div>
  );
}

/** 热力图：Top5 + Bottom5 十家企业 × 关键指标（按列归一着色）。 */
export function SimilarityHeatmap({ rows }: { rows: ScatterDot[] }) {
  const router = useRouter();
  const [hover, setHover] = useState<string | null>(null);
  const COLS: { key: keyof ScatterDot; label: string; text?: boolean }[] = [
    { key: "score", label: "相似度" },
    { key: "c1", label: "C1 覆盖" },
    { key: "c2", label: "C2 换手" },
    { key: "a3", label: "A3 价格传导" },
    { key: "a4", label: "A4 商品依赖", text: true },
    { key: "d1", label: "D1 负债率" },
    { key: "d2", label: "D2 毛利率" },
    { key: "d3", label: "D3 现金流比" },
    { key: "e1", label: "E1 价格分位" },
    { key: "e2", label: "E2 波动分位" },
    { key: "e3", label: "E3 基差率" },
  ];
  const cellColor = (key: keyof ScatterDot, v: number | null) => {
    if (v == null) return "transparent";
    const vs = rows.map((r) => r[key] as number | null).filter((x): x is number => x != null);
    const min = Math.min(...vs), max = Math.max(...vs);
    const t = max > min ? (v - min) / (max - min) : 0.5;
    return `rgba(14,116,144,${0.08 + 0.55 * t})`;
  };
  const cellDeep = (key: keyof ScatterDot, v: number | null) => {
    if (v == null) return false;
    const vs = rows.map((r) => r[key] as number | null).filter((x): x is number => x != null);
    const min = Math.min(...vs), max = Math.max(...vs);
    const t = max > min ? (v - min) / (max - min) : 0.5;
    return t > 0.55;
  };
  const sorted = [...rows].sort((a, b) => (b.score ?? -1) - (a.score ?? -1));

  return (
    <div>
      <p className="mb-1.5 text-[10px] text-slate-400">
        颜色越深 = 该列数值越大（列内比较）；"—" = 该指标数据缺口（如实呈现，不插补）。
      </p>
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
      <table className="w-full border-collapse text-xs">
        <thead>
          <tr className="bg-slate-50">
            <th className="sticky left-0 z-10 bg-slate-50 px-3 py-2 text-left font-medium text-slate-500">
              企业（相似度排序）
            </th>
            {COLS.map((c) => (
              <th key={c.key} className="px-2.5 py-2 text-center font-medium text-slate-500">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={r.company_id}
                className={`cursor-pointer border-t border-slate-100 transition-colors
                            ${hover === r.company_id ? "bg-cyan-50/70" : "hover:bg-slate-50"}`}
                onMouseEnter={() => setHover(r.company_id)}
                onMouseLeave={() => setHover(null)}
                onClick={() => router.push(`/company/${encodeURIComponent(r.company_id)}`)}>
              <td className="sticky left-0 z-10 bg-white px-3 py-2">
                <span className="mr-1.5 inline-block h-2 w-2 rounded-full"
                      style={{ background: COLORS[r.adoption] ?? "#94a3b8" }} />
                <span className="font-medium text-slate-800">{r.company_name}</span>
              </td>
              {COLS.map((c) => {
                const v = r[c.key] as number | string | null;
                if (c.text) {
                  return (
                    <td key={c.key} className="px-2.5 py-2 text-center text-slate-700">
                      {v == null ? "—" : String(v)}
                    </td>
                  );
                }
                const vn = v as number | null;
                const deep = cellDeep(c.key, vn);
                return (
                  <td key={c.key}
                      className="px-2.5 py-2 text-center font-medium tabular-nums"
                      style={{ background: cellColor(c.key, vn),
                               color: deep ? "#f0fdfa" : "#0f172a" }}>
                    {vn == null ? "—" : `${Math.round(vn * 100 * 100) / 100}%`}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </div>
  );
}

/** 主组件：点阵图（全部企业分布）+ 十家热力图 + 排序卡（Top5/Bottom5）。 */
export default function SimilarityScatter({ dots }: { dots: ScatterDot[] }) {
  const router = useRouter();
  const [hover, setHover] = useState<string | null>(null);

  const target = dots.find((d) => d.adoption === "target") ?? null;
  const cases = dots.filter((d) => d.adoption !== "target")
    .sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  const selected = selectTopBottom(cases, 5);
  const sel = selected.find((d) => d.company_id === hover) ?? null;

  return (
    <div>
      {/* ── 点阵图：全部案例企业分布 ───────────────────────────── */}
      <BandAll cases={cases} onHover={setHover} hover={hover} />

      {/* ── 热力图（点阵图下方 / 报告上方） ─────────────────────── */}
      <h3 className="mt-5 text-sm font-semibold text-slate-900">
        十家企业指标热力图（相似度最高 / 最低各 5 家）
      </h3>
      <p className="mb-2 mt-0.5 text-xs text-slate-500">
        颜色深浅 = 该列内的相对大小（按列归一）；点击任意行进入企业档案页。带（仿真）标注的覆盖率为演示替代值。
      </p>
      <SimilarityHeatmap rows={selected} />

      {/* ── 排序卡：Top5 + Bottom5 ─────────────────────────────── */}
      <h3 className="mt-5 text-sm font-semibold text-slate-900">相似度排序卡（最高 5 家 + 最低 5 家）</h3>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {selected.map((d) => {
          const trueRank = cases.findIndex((c) => c.company_id === d.company_id) + 1;
          return (
            <button
              key={d.company_id}
              type="button"
              onClick={() => router.push(`/company/${encodeURIComponent(d.company_id)}`)}
              className={`cursor-pointer rounded-xl border bg-white p-3 text-left shadow-sm transition
                          hover:-translate-y-0.5 hover:shadow-md
                          ${trueRank === 1 ? "border-cyan-300 ring-1 ring-cyan-200" : "border-slate-200 hover:border-cyan-500"}`}
              onMouseEnter={() => setHover(d.company_id)}
              onMouseLeave={() => setHover(null)}
            >
              <div className="flex items-center justify-between">
                <span className={`flex h-5 w-5 items-center justify-center rounded text-[10px] font-bold
                                  ${trueRank === 1 ? "bg-cyan-100 text-cyan-700" : "bg-slate-100 text-slate-500"}`}>
                  {trueRank}
                </span>
                <span className="text-[10px]" style={{ color: COLORS[d.adoption] }}>
                  {LABELS[d.adoption]}
                </span>
              </div>
              <div className="mt-1.5 truncate text-sm font-medium text-slate-900" title={d.company_name}>
                {d.company_name}
              </div>
              <div className="mt-1 flex items-baseline gap-1">
                <span className="text-lg font-semibold tabular-nums text-cyan-800">
                  {d.score == null ? "—" : Math.round(d.score * 100)}
                </span>
                <span className="text-[10px] text-slate-400">% 相似</span>
              </div>
              <div className="mt-1 flex gap-2 text-[10px] text-slate-500">
                <span>C1 {pctStr(d.c1, 2)}{d.c1_simulated && d.c1 != null && "（仿真）"}</span>
                <span>C2 {pctStr(d.c2, 2)}</span>
                {d.red_line_status?.startsWith("hit") && (
                  <span className="font-medium text-red-600">已触红线</span>
                )}
              </div>
            </button>
          );
        })}
      </div>
      {target && (
        <p className="mt-2 text-[10px] text-slate-400">
          本企业基准：相似度 100% · C1 {pctStr(target.c1, 2)} · C2 {pctStr(target.c2, 2)}（不进点阵与排序，仅作对照）。
        </p>
      )}
    </div>
  );
}
