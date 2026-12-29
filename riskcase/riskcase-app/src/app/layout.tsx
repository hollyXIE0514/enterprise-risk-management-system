import type { Metadata } from "next";
import AppChrome from "@/components/app-chrome";
import "./globals.css";

export const metadata: Metadata = {
  title: "RiskCase 套保风险案例问答",
  description: "套保风险案例的存储、匹配与问询系统——每句话可溯源，每个分数可复算。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
    <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
      <AppChrome>{children}</AppChrome>
    </body>
  </html>
  );
}
