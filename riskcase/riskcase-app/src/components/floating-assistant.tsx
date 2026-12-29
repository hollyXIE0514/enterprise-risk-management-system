"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import Markdown from "@/components/markdown";
import { API_BASE, getToken } from "@/lib/auth-client";

type QA = { question: string; answer: string; sources: string[]; data_gaps: string[] };

const wrapCls =
  "text-sm leading-relaxed [&_strong]:font-semibold [&_strong]:text-brass [&_table]:my-2 " +
  "[&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:border-slate-200 " +
  "[&_th]:bg-slate-50 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_td]:border " +
  "[&_td]:border-slate-200 [&_td]:px-2 [&_td]:py-1";

export default function FloatingAssistant() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [history, setHistory] = useState<QA[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const bodyRef = useRef<HTMLDivElement>(null);
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    setAuthed(!!getToken());
  }, [pathname]);

  const hidden =
    !pathname ||
    pathname === "/login" ||
    pathname === "/ask" ||
    pathname.startsWith("/ask/") ||
    !authed;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
  }, [history, loading]);

  const ask = async () => {
    const question = q.trim();
    if (!question || loading) return;
    setQ("");
    setError("");
    setHistory((h) => [...h, { question, answer: "", sources: [], data_gaps: [] }]);
    setLoading(true);
    try {
      const resp = await fetch(`${API_BASE}/api/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
        body: JSON.stringify({ question }),
      });
      if (resp.status === 401) {
        setError("登录已失效，请重新登录后再试。");
        return;
      }
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const body = await resp.json();
      setHistory((h) => {
        const next = [...h];
        next[next.length - 1] = { question, ...body };
        return next;
      });
    } catch {
      setError("无法连接引擎 API——请确认后端已启动。");
      setHistory((h) => h.slice(0, -1));
    } finally {
      setLoading(false);
    }
  };

  if (hidden) return null;

  return (
    <>
      {/* 悬浮球 */}
      <button
        type="button"
        aria-label="打开问答助手"
        onClick={() => setOpen((o) => !o)}
        className={`fixed bottom-6 right-6 z-40 flex h-14 w-14 items-center justify-center
                    rounded-full text-white transition-transform duration-200
                    hover:scale-110 active:scale-95
                    ${open ? "opacity-0 pointer-events-none" : "anim-halo"}`}
        style={{ background: "linear-gradient(135deg, #0b1b2b 0%, #12304a 55%, #0e7490 140%)" }}
      >
        <span className="absolute inset-1 rounded-full ring-1 ring-brass/60" />
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
        <span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full bg-brass-light ring-2 ring-paper" />
      </button>

      {/* 聊天小窗 */}
      {open && (
        <div
          className="anim-pop fixed bottom-24 right-6 z-40 flex h-[540px] max-h-[72vh] w-[380px] max-w-[92vw]
                     flex-col overflow-hidden rounded-2xl border border-ink/10 bg-white shadow-2xl"
          style={{ transformOrigin: "bottom right" }}
        >
          {/* 窗头 */}
          <div className="flex items-center justify-between bg-ink px-4 py-3 text-white">
            <div className="flex items-center gap-2.5">
              <span className="relative flex h-2 w-2">
                <span className="absolute h-2 w-2 rounded-full bg-emerald-400" />
              </span>
              <span className="font-display text-base tracking-wide">RiskCase 问答助手</span>
            </div>
            <div className="flex items-center gap-3">
              <Link href="/ask" className="text-xs text-white/60 transition-colors hover:text-white"
                    onClick={() => setOpen(false)}>
                完整问答页
              </Link>
              <button type="button" aria-label="收起"
                      className="text-white/70 transition-colors hover:text-white"
                      onClick={() => setOpen(false)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                     strokeWidth="2" strokeLinecap="round">
                  <path d="M18 6 6 18M6 6l12 12" />
                </svg>
              </button>
            </div>
          </div>

          {/* 消息区 */}
          <div ref={bodyRef} className="flex-1 space-y-3 overflow-y-auto bg-paper/60 p-4">
            {history.length === 0 && (
              <div className="mt-8 text-center text-xs leading-relaxed text-slate-400">
                <p>围绕案例库自由提问</p>
                <p className="mt-2">试试问：</p>
                <div className="mt-2 space-y-1">
                  <p>“万润和裕能的风险像不像？”</p>
                  <p>“碳酸锂期货的交易规则？”</p>
                </div>
                <p className="mt-3">回答带逐字核验的原文出处。</p>
              </div>
            )}
            {history.map((qa, i) => (
              <div key={i} className="space-y-2">
                <div className="anim-msg flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-ink px-3.5 py-2 text-sm text-white">
                    {qa.question}
                  </div>
                </div>
                {qa.answer ? (
                  <div className="anim-msg max-w-[92%] rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3.5 py-2.5">
                    <Markdown text={qa.answer || "暂无数据"} className={wrapCls} />
                    {qa.sources.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {qa.sources.map((s) => (
                          <span key={s} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">
                            {s}
                          </span>
                        ))}
                      </div>
                    )}
                    {qa.data_gaps.length > 0 && (
                      <div className="mt-1.5 text-[10px] text-amber-700/80">
                        缺口：{qa.data_gaps.join("；")}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="anim-msg flex max-w-[60%] items-center gap-1 rounded-2xl rounded-bl-sm
                                  border border-slate-200 bg-white px-3.5 py-3">
                    {[0, 1, 2].map((d) => (
                      <span key={d} className="anim-dot h-1.5 w-1.5 rounded-full bg-petrol"
                            style={{ animationDelay: `${d * 0.18}s` }} />
                    ))}
                  </div>
                )}
              </div>
            ))}
            {error && (
              <div className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>
            )}
          </div>

          {/* 输入区 */}
          <div className="border-t border-slate-200 bg-white p-3">
            <div className="flex gap-2">
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && ask()}
                placeholder="输入问题，回车发送…"
                className="block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm
                           focus:border-petrol focus:outline-none focus:ring-1 focus:ring-petrol"
              />
              <button
                type="button"
                onClick={ask}
                disabled={loading || !q.trim()}
                className="shrink-0 rounded-lg bg-ink px-3.5 py-2 text-sm font-medium text-white
                           transition-colors hover:bg-ink-2 disabled:opacity-40"
              >
                发送
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
