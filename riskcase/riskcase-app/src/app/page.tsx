"use client";

import Link from "next/link";
import { FileSearch2, MessageSquareText, Building2, Boxes, UploadCloud, Settings2 } from "lucide-react";
import { useRequireAuth } from "@/lib/auth-client";

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  "风险分析": FileSearch2,
    "案例库": Building2,
  "产品中心": Boxes,
  "案例库管理": UploadCloud,
  "设置": Settings2,
};

const ENTRIES = [
  {
    href: "/analyze",
    title: "风险分析",
    desc: "填写企业资料或上传 PDF，生成敞口判断、相似企业点阵图与热力图、可参照/不可参照清单与经营建议。",
  },
  {
    href: "/companies",
    title: "案例库",
    desc: "案例库全部企业档案（真实转录 + 仿真标注），每家企业独立详情页，可跳转相似企业。",
  },
  {
    href: "/products",
    title: "产品中心",
    desc: "案例库涉及期货品种的档案——品种介绍、外观、用途与交易所交易规则。",
  },
  {
    href: "/library",
    title: "案例库管理",
    tag: "管理员",
    desc: "上传公告 PDF 入库，重建语义检索向量库（需独占执行）。",
  },
  {
    href: "/settings",
    title: "设置",
    desc: "配置 DeepSeek API 密钥、模型与服务地址，写入本地 .env 即时生效。",
    tag: "管理员",
  },
];

export default function Home() {
  const ready = useRequireAuth();
  if (!ready) return null;
  return (
    <div>
      <div className="anim-fade-up">
        <h1 className="font-display text-4xl font-semibold tracking-wide text-ink">RiskCase</h1>
        <div className="mt-3 flex items-center gap-3">
          <span className="h-px w-10 bg-brass" />
          <p className="text-sm tracking-wide text-slate-500">套保风险案例问答引擎</p>
        </div>
      </div>

      <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {ENTRIES.map((entry, i) => {
          const Icon = ICONS[entry.title] ?? Building2;
          return (
            <Link
              key={entry.href}
              href={entry.href}
              className="anim-fade-up group cursor-pointer rounded-xl border border-ink/10 bg-white
                         p-5 shadow-[0_1px_2px_rgba(11,27,43,0.05)] transition-all duration-200
                         hover:-translate-y-0.5 hover:border-petrol/50 hover:shadow-lg"
              style={{ animationDelay: `${i * 0.06}s` }}
            >
              <div className="flex items-center justify-between">
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-ink text-white
                                 transition-colors group-hover:bg-petrol">
                  <Icon className="h-4.5 w-4.5" />
                </span>
                {entry.tag && (
                  <span className="rounded-full border border-brass/40 bg-brass/5 px-2 py-0.5
                                   text-[10px] font-medium text-brass">
                    {entry.tag}
                  </span>
                )}
              </div>
              <div className="mt-3 font-medium text-ink">{entry.title}</div>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{entry.desc}</p>
              <div className="mt-3 flex items-center gap-1 text-xs text-petrol opacity-0
                              transition-opacity group-hover:opacity-100">
                进入 <span aria-hidden>→</span>
              </div>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
