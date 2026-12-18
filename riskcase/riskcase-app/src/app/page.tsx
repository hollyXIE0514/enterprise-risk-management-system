"use client";

import Link from "next/link";
import { useRequireAuth } from "@/lib/auth-client";

const ENTRIES = [
  {
    href: "/analyze",
    title: "风险分析",
    desc: "填写企业资料表单，生成敞口判断、可参照/不可参照清单与经营建议。",
  },
  {
    href: "/ask",
    title: "案例问答",
    desc: "用自然语言提问，回答带原文出处与数据缺口声明。",
  },
  {
    href: "/settings",
    title: "设置",
    desc: "配置 API 密钥、模型与服务地址，写入本地 .env。",
  },
];

export default function Home() {
  const ready = useRequireAuth();
  if (!ready) return null;
  return (
    <div>
      <h1 className="text-2xl font-semibold">RiskCase</h1>
      <p className="mt-2 text-slate-600">
        套保风险案例问答引擎——每句话可溯源，每个分数可复算。
      </p>
      <div className="mt-8 grid gap-4 sm:grid-cols-3">
        {ENTRIES.map((entry) => (
          <Link
            key={entry.href}
            href={entry.href}
            className="cursor-pointer rounded-lg border border-slate-200 bg-white p-5 transition-colors hover:border-cyan-600"
          >
            <div className="font-medium">{entry.title}</div>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{entry.desc}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
