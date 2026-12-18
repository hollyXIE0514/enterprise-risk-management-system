"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { API_BASE, apiFetch, useRequireAuth } from "@/lib/auth-client";

type Product = {
  product_id: string;
  name: string;
  formula: string;
  alias: string;
  category: string;
  exchange: string;
  listed_date: string;
  appearance_image: string | null;
  intro: string;
};

export default function ProductsPage() {
  const ready = useRequireAuth();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch(`${API_BASE}/api/products`)
      .then(async (r) => {
        if (r.status === 401) { window.location.href = "/login"; return; }
        if (!r.ok) throw new Error(`读取失败（HTTP ${r.status}）`);
        setProducts((await r.json()).products);
      })
      .catch(() => setError("无法连接引擎 API——请确认后端已启动：python -m uvicorn src.lib.api:app --port 8000"));
  }, []);

  if (!ready) return null;

  return (
    <div>
      <h1 className="text-2xl font-semibold">产品中心</h1>
      <p className="mt-2 text-slate-600">
        案例库涉及的期货品种档案——品种介绍、外观、用途与交易所交易规则。点击卡片进入品种详情。
      </p>
      {error && <p className="mt-4 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {!products && !error && <p className="mt-6 text-sm text-slate-500">读取中…</p>}
      {products && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {products.map((p) => (
            <Link
              key={p.product_id}
              href={`/products/${encodeURIComponent(p.product_id)}`}
              className="cursor-pointer overflow-hidden rounded-lg border border-slate-200 bg-white transition-colors hover:border-cyan-600"
            >
              {/* 外观图 / 品种视觉卡 */}
              {p.appearance_image ? (
                <img src={p.appearance_image} alt={p.name} className="h-36 w-full object-cover" />
              ) : (
                <div className="flex h-36 w-full flex-col items-center justify-center
                                bg-gradient-to-br from-cyan-100 via-white to-slate-100">
                  <span className="text-2xl font-semibold tracking-wide text-cyan-800">{p.formula}</span>
                  <span className="mt-1 text-xs text-slate-500">{p.name} · 外观为白色粉末</span>
                </div>
              )}
              <div className="p-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium text-slate-900">{p.name}</div>
                  <span className="rounded bg-cyan-50 px-1.5 py-0.5 text-xs text-cyan-700">{p.exchange}</span>
                </div>
                <div className="mt-0.5 text-xs text-slate-500">{p.alias} · {p.category} · 上市 {p.listed_date}</div>
                <p className="mt-2 line-clamp-3 text-sm leading-relaxed text-slate-600">{p.intro}</p>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
