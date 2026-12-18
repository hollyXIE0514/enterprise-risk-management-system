"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Markdown from "@/components/markdown";
import { API_BASE, apiFetch, clearSession, getRole, useRequireAuth } from "@/lib/auth-client";

type QA = {
  question: string;
  answer: string;
  sources: string[];
  data_gaps: string[];
};

export default function AskPage() {
  const router = useRouter();
  // 认证守卫：/api/me 服务器侧验证会话，未登录/失效/后端不可达回登录页
  const ready = useRequireAuth();
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<QA[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // 数据缺口仅管理员可见（普通用户界面不展示诊断信息）——客户端计算，避免 SSR 触碰 localStorage
  const [isAdmin, setIsAdmin] = useState(false);
  useEffect(() => {
    setIsAdmin(getRole() === "admin");
  }, []);

  const submit = async () => {
    const q = question.trim();
    if (!q || loading) return;
    setLoading(true);
    setError("");
    try {
      const resp = await apiFetch(`${API_BASE}/api/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      if (resp.status === 401) {
        clearSession();
        router.replace("/login");
        return;
      }
      if (!resp.ok) {
        throw new Error(`查询失败（HTTP ${resp.status}）`);
      }
      const body = await resp.json();
      setHistory((h) => [...h, { question: q, ...body }]);
      setQuestion("");
    } catch (exc) {
      if (exc instanceof TypeError) {
        // fetch 网络层失败才报"无法连接"；HTTP 错误在上面已带状态码抛出
        setError(
          "无法连接引擎 API——请确认后端已启动（uvicorn src.lib.api:app --port 8000）且 Ollama 在运行。"
        );
      } else {
        setError(exc instanceof Error ? exc.message : "查询失败");
      }
    } finally {
      setLoading(false);
    }
  };

  // 会话校验通过前不渲染页面内容
  if (!ready) return null;

  return (
    <div>
      <h1 className="text-2xl font-semibold">案例问答</h1>
      <p className="mt-2 text-slate-600">
        围绕案例库自由提问——每条回答带已核验的原文出处与数据缺口声明。
      </p>

      <div className="mt-6 flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
          placeholder="例如：万润和裕能的风险像不像？"
          className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-cyan-600 focus:outline-none focus:ring-1 focus:ring-cyan-600"
        />
        <button
          onClick={submit}
          disabled={loading || !question.trim()}
          className="cursor-pointer whitespace-nowrap rounded-md bg-cyan-600 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-cyan-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? "查询中…" : "提问"}
        </button>
      </div>
      {error && <p className="mt-3 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <div className="mt-8 space-y-6">
        {history.map((qa, i) => (
          <div key={i} className="rounded-lg border border-slate-200 bg-white p-5">
            <div className="text-sm font-medium text-cyan-700">问：{qa.question}</div>
            <Markdown text={qa.answer || "暂无数据"}
                       className="mt-3 whitespace-pre-wrap text-sm leading-relaxed [&_strong]:font-semibold [&_strong]:text-red-600 [&_h2]:mt-4 [&_h2]:text-base [&_h2]:font-semibold [&_h2]:text-slate-900 [&_h3]:mt-3 [&_h3]:font-semibold [&_table]:my-2 [&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:border-slate-300 [&_th]:bg-slate-100 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_td]:border [&_td]:border-slate-300 [&_td]:px-2 [&_td]:py-1" />
            {qa.sources.length > 0 && (
              <div className="mt-3 text-xs text-slate-500">
                来源：
                {qa.sources.map((s) => (
                  <span key={s} className="mr-2 rounded bg-slate-100 px-1.5 py-0.5">{s}</span>
                ))}
              </div>
            )}
            {isAdmin && qa.data_gaps.length > 0 && (
              <div className="mt-2 text-xs text-amber-700">
                数据缺口：{qa.data_gaps.join("；")}
              </div>
            )}
          </div>
        ))}
        {history.length === 0 && !loading && (
          <p className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
            还没有提问记录——试试“富临精工的套保做得怎么样？”
          </p>
        )}
      </div>
    </div>
  );
}
