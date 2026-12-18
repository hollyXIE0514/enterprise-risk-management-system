"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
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
  uses: string[];
  contract_rules: { item: string; value: string }[];
  rules_source: string;
  related_note: string;
};

export default function ProductDetailPage() {
  const ready = useRequireAuth();
  const params = useParams<{ id: string }>();
  const id = decodeURIComponent(params.id);
  const [product, setProduct] = useState<Product | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch(`${API_BASE}/api/products/${encodeURIComponent(id)}`)
      .then(async (r) => {
        if (r.status === 401) { window.location.href = "/login"; return; }
        if (r.status === 404) { setNotFound(true); return; }
        if (!r.ok) throw new Error(`读取失败（HTTP ${r.status}）`);
        setProduct(await r.json());
      })
      .catch(() => setError("无法连接引擎 API——请确认后端已启动：python -m uvicorn src.lib.api:app --port 8000"));
  }, [id]);

  if (!ready) return null;
  if (notFound) {
    return (
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-6 text-sm text-amber-800">
        产品中心中不存在品种 <span className="font-medium">{id}</span>。
        <Link href="/products" className="ml-2 text-cyan-700 underline">返回产品中心</Link>
      </div>
    );
  }
  if (error) {
    return <p className="mt-6 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>;
  }
  if (!product) return <p className="mt-6 text-sm text-slate-500">读取中…</p>;

  return (
    <div>
      <div className="text-sm text-slate-500">
        <Link href="/products" className="text-cyan-700 hover:underline">产品中心</Link>
        <span className="mx-1">/</span>
        <span className="text-slate-700">{product.name}</span>
      </div>

      {/* 品种头部：视觉卡 + 名称 */}
      <div className="mt-3 flex flex-wrap items-start gap-5">
        {product.appearance_image ? (
          <img src={product.appearance_image} alt={product.name}
               className="h-44 w-72 rounded-xl border border-slate-200 object-cover" />
        ) : (
          <div className="flex h-44 w-72 flex-col items-center justify-center rounded-xl
                          bg-gradient-to-br from-cyan-100 via-white to-slate-100">
            <span className="text-4xl font-semibold tracking-wider text-cyan-800">{product.formula}</span>
            <span className="mt-2 text-sm text-slate-500">{product.name} · 白色粉末</span>
          </div>
        )}
        <div>
          <h1 className="text-2xl font-semibold">{product.name}</h1>
          <p className="mt-1 text-sm text-slate-500">{product.alias}</p>
          <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
            <span className="rounded bg-cyan-50 px-2 py-1 text-cyan-700">{product.exchange}</span>
            <span className="rounded bg-slate-100 px-2 py-1 text-slate-600">上市 {product.listed_date}</span>
            <span className="rounded bg-slate-100 px-2 py-1 text-slate-600">{product.category}</span>
          </div>
        </div>
      </div>

      {/* 品种介绍 */}
      <h2 className="mt-8 text-base font-semibold">品种介绍</h2>
      <p className="mt-2 text-sm leading-relaxed text-slate-700">{product.intro}</p>

      {/* 主要用途 */}
      <h2 className="mt-6 text-base font-semibold">主要用途</h2>
      <ul className="mt-2 space-y-1.5 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-700">
        {product.uses.map((u, i) => <li key={i}>· {u}</li>)}
      </ul>

      {/* 交易所交易规则 */}
      <h2 className="mt-6 text-base font-semibold">交易所交易规则</h2>
      <p className="mt-1 text-xs text-slate-500">{product.rules_source}</p>
      <div className="mt-3 overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full border-collapse text-sm">
          <tbody>
            {product.contract_rules.map((r) => (
              <tr key={r.item} className="border-b border-slate-100 last:border-b-0">
                <td className="w-52 bg-slate-50 px-4 py-2.5 align-top text-slate-500">{r.item}</td>
                <td className="px-4 py-2.5 text-slate-800">{r.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* 案例关联 */}
      <h2 className="mt-6 text-base font-semibold">与本案例库的关系</h2>
      <p className="mt-2 text-sm leading-relaxed text-slate-700">{product.related_note}</p>
      <Link href="/companies" className="mt-2 inline-block text-sm text-cyan-700 hover:underline">
        查看案例库全部企业档案 →
      </Link>
    </div>
  );
}
