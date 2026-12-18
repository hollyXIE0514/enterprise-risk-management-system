// 展示层格式化助手（案例库卡片与详情页共用）
export const pct = (v: number | null): string =>
  v == null ? "未披露" : `${Math.round(v * 10000) / 100}%`;

export const redLabel = (s: string): string =>
  s === "hit_low" ? "红线：低配"
  : s === "hit_high" ? "红线：超配"
  : s === "clear" ? "红线：带内"
  : "红线：未定";

export const redCls = (s: string): string =>
  s.startsWith("hit") ? "bg-red-50 text-red-700 border-red-200"
  : s === "clear" ? "bg-emerald-50 text-emerald-700 border-emerald-200"
  : "bg-slate-50 text-slate-500 border-slate-200";

export const sourceLabel = (s: string): string =>
  s === "REAL" ? "真实转录" : "仿真档案";

export const sourceCls = (s: string): string =>
  s === "REAL" ? "bg-emerald-50 text-emerald-700 border-emerald-200"
  : "bg-amber-50 text-amber-700 border-amber-200";
