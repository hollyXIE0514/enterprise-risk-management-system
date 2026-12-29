"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import AuthNav from "@/components/auth-nav";
import FloatingAssistant from "@/components/floating-assistant";

const NAV = [
  { href: "/analyze", label: "风险分析" },
  { href: "/companies", label: "案例库" },
  { href: "/products", label: "产品中心" },
  { href: "/library", label: "案例库管理" },
  { href: "/settings", label: "设置" },
];

/**
 * v37：应用外壳（顶栏 + 悬浮助手）。
 * 嵌入模式（URL 带 ?embed=1，由统一工作台 iframe 使用）：不渲染顶栏与悬浮
 * 助手——页面切换由工作台侧边栏承担；标记写入 sessionStorage，iframe 内部的
 * 后续路由跳转（如案例库 → 企业 Wiki）保持嵌入形态。独立访问 :3000 不受影响。
 */
export default function AppChrome({ children }: { children: React.ReactNode }) {
  const [embed, setEmbed] = useState(false);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).has("embed")) {
      sessionStorage.setItem("rc_embed", "1");
    }
    setEmbed(sessionStorage.getItem("rc_embed") === "1");
  }, []);

  return (
    <>
      {!embed && (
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
      )}
      <main className={embed
        ? "mx-auto w-full max-w-6xl px-8 py-6"
        : "mx-auto w-full max-w-4xl px-6 py-8"}>{children}</main>
      {!embed && <FloatingAssistant />}
    </>
  );
}
