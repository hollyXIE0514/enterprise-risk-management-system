"use client";

import Link from "next/link";
import { useRequireAuth } from "@/lib/auth-client";

const ENTRIES = [
  {
    href: "/analyze",
    title: "风险分析",
    desc: "填写企业资料或上传 PDF，生成敞口判断、相似企业点阵图与热力图、可参照/不可参照清单与经营建议。",
  },
  {
    href: "/ask",
    title: "案例问答",
    desc: "用自然语言提问，回答带逐字核验的原文出处与数据缺口声明。",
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
      <h1 className="text-2xl font-semibold">RiskCase</h1>
      <p className="mt-2 text-slate-600">套保风险案例问答引擎</p>
      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {ENTRIES.map((entry) => (
          <Link
            key={entry.href}
            href={entry.href}
            className="cursor-pointer rounded-lg border border-slate-200 bg-white p-5 transition-colors hover:border-cyan-600"
          >
            <div className="flex items-center justify-between">
              <div className="font-medium">{entry.title}</div>
              {entry.tag && (
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">
                  {entry.tag}
                </span>
              )}
            </div>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{entry.desc}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
