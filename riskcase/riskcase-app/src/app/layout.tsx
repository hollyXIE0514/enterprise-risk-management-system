import type { Metadata } from "next";
import Link from "next/link";
import AuthNav from "@/components/auth-nav";
import FloatingAssistant from "@/components/floating-assistant";
import "./globals.css";

export const metadata: Metadata = {
  title: "RiskCase 套保风险案例问答",
  description: "套保风险案例的存储、匹配与问询系统——每句话可溯源，每个分数可复算。",
};

const NAV = [
  { href: "/analyze", label: "风险分析" },
  { href: "/companies", label: "案例库" },
  { href: "/products", label: "产品中心" },
  { href: "/library", label: "案例库管理" },
  { href: "/settings", label: "设置" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        <header className="border-b border-black/20 bg-ink">
          <div className="mx-auto flex max-w-4xl items-center justify-between px-6 py-3.5">
            <Link href="/" className="group flex items-baseline gap-2">
              <span className="font-display text-xl font-semibold tracking-wide text-white">
                RiskCase
              </span>
              <span className="text-xs text-brass-light">套保风险案例问答</span>
            </Link>
            <div className="flex items-center gap-1">
              <nav className="flex items-center gap-0.5">
                {NAV.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className="cursor-pointer px-3 py-2 text-sm text-white/65 transition-colors
                               hover:border-b-2 hover:border-brass hover:text-white hover:pb-1.5"
                  >
                    {item.label}
                  </Link>
                ))}
              </nav>
              <span className="mx-2 h-4 w-px bg-white/20" />
              <AuthNav />
            </div>
          </div>
        </header>
        <main className="mx-auto w-full max-w-4xl px-6 py-8">{children}</main>
        <FloatingAssistant />

      </body>
    </html>
  );
}
