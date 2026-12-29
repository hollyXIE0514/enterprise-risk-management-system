"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { API_BASE, apiFetch, clearSession, getRole, useRequireAuth } from "@/lib/auth-client";

export default function LibraryPage() {
  const router = useRouter();
  // 认证守卫（登录即可进入页面；管理员判定在本页给出明确提示，不静默跳转）
  const ready = useRequireAuth();
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  const [companyCode, setCompanyCode] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<string>("");
  const [error, setError] = useState("");

  useEffect(() => {
    setIsAdmin(getRole() === "admin");
  }, []);

  const ingest = async () => {
    const code = companyCode.split(".")[0].trim();
    if (!code || !files || !files.length || running) return;
    setRunning(true);
    setResult("");
    setError("");
    try {
      const fd = new FormData();
      fd.append("company_id", companyCode);
      for (const f of files) fd.append("files", f);
      const resp = await apiFetch(`${API_BASE}/api/ingest?company_id=${encodeURIComponent(code)}`, {
        method: "POST",
        body: fd,
      });
      if (resp.status === 401) {
        clearSession();
        router.replace("/login");
        return;
      }
      if (!resp.ok) {
        const detail = (await resp.json().catch(() => null))?.detail;
        throw new Error(detail ?? `HTTP ${resp.status}`);
      }
      const body = await resp.json();
      setResult(`入库完成：${body.indexed} 块${body.gaps.length ? `；缺口 ${body.gaps.length} 条（详见后端日志）` : "，无缺口"}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "入库失败");
    } finally {
      setRunning(false);
    }
  };

  const inputCls =
    "mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-cyan-600 focus:outline-none focus:ring-1 focus:ring-cyan-600";

  // 会话与角色校验通过前不渲染页面内容
  if (!ready) return null;

  // 非管理员：明确告知权限边界（服务端 ingest 403 兜底），不再静默跳转
  if (isAdmin === false) {
    return (
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-6 text-sm text-amber-800">
        <div className="font-medium">案例库扩充为管理员功能</div>
        <p className="mt-2">
          当前登录账号（{getRole() === "admin" ? "管理员" : "普通用户"}）无入库权限。
          公告 PDF 入库会重建向量库，仅限管理员操作；如需扩充案例库，请使用
          <span className="font-medium"> admin 账号</span>登录。
        </p>
        <div className="mt-3 flex gap-3 text-xs">
          <Link href="/companies" className="rounded-md border border-amber-300 bg-white px-3 py-1.5 hover:border-amber-500">
            去逛案例库（全部企业）
          </Link>
          <Link href="/analyze" className="rounded-md border border-amber-300 bg-white px-3 py-1.5 hover:border-amber-500">
            去风险分析
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold">案例库扩充（管理员）</h1>
      <p className="mt-2 text-slate-600">
        上传案例企业的公告 PDF 并入库——按文件名前缀认领公司（如 301358_*.pdf 归 301358.SZ）。
      </p>

      <div className="mt-6 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-800">
        ⚠ 入库会重建向量库，需独占执行——期间请勿使用风险分析与问答功能，重建完成前其他会话的向量检索不可用。
      </div>

      <div className="mt-6 rounded-lg border border-slate-200 bg-white p-6">
        <label className="block text-sm">
          <span className="text-slate-700">案例企业证券代码（如 301358.SZ）</span>
          <input
            value={companyCode}
            onChange={(e) => setCompanyCode(e.target.value)}
            placeholder="301358.SZ"
            className={inputCls}
          />
        </label>
        <label className="mt-4 block text-sm">
          <span className="text-slate-700">公告 PDF（可多选，文件名以证券代码开头）</span>
          <input
            type="file"
            accept=".pdf"
            multiple
            onChange={(e) => setFiles(e.target.files)}
            className="mt-1 block w-full text-sm"
          />
        </label>
        {files && (
          <ul className="mt-2 text-xs text-slate-500">
            {Array.from(files).map((f) => (
              <li key={f.name}>{f.name}</li>
            ))}
          </ul>
        )}
        <button
          onClick={ingest}
          disabled={running || !companyCode || !files?.length}
          className="mt-4 cursor-pointer rounded-md bg-cyan-600 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-cyan-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {running ? "入库中…（嵌入约需数分钟）" : "开始入库"}
        </button>
        {result && <p className="mt-3 rounded-md bg-emerald-50 p-3 text-sm text-emerald-700">{result}</p>}
        {error && <p className="mt-3 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      </div>
    </div>
  );
}
