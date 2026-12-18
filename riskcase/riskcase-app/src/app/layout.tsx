import type { Metadata } from "next";
import Link from "next/link";
import AuthNav from "@/components/auth-nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "RiskCase 套保风险案例问答",
  description: "套保风险案例的存储、匹配与问询系统——每句话可溯源，每个分数可复算。",
};

const NAV = [
  { href: "/analyze", label: "风险分析" },
  { href: "/ask", label: "案例问答" },
  { href: "/library", label: "案例库管理" },
  { href: "/settings", label: "设置" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-4xl items-center justify-between px-6 py-3">
            <Link
              href="/"
              className="font-semibold text-cyan-700 transition-colors hover:text-cyan-600"
            >
              RiskCase 套保风险案例问答
            </Link>
            <div className="flex items-center gap-3">
              <nav className="flex gap-1">
                {NAV.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className="cursor-pointer rounded-md px-3 py-2 text-sm text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900"
                  >
                    {item.label}
                  </Link>
                ))}
              </nav>
              <AuthNav />
            </div>
          </div>
        </header>
        <main className="mx-auto w-full max-w-4xl px-6 py-8">{children}</main>
        <footer className="mx-auto max-w-4xl px-6 py-6 text-xs text-slate-400">
          结论由确定性规则计算生成；标注“仿真”的数据仅作演示用途。
        </footer>
      </body>
    </html>
  );
}
