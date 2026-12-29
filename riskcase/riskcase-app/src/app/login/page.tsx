"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { API_BASE, saveSession } from "@/lib/auth-client";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    if (!username || !password || loading) return;
    setLoading(true);
    setError("");
    try {
      const resp = await fetch(`${API_BASE}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!resp.ok) {
        const detail = (await resp.json().catch(() => null))?.detail;
        throw new Error(detail ?? `HTTP ${resp.status}`);
      }
      const body = await resp.json();
      saveSession(body.token, body.role, body.username);
      router.push("/analyze");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "登录失败");
    } finally {
      setLoading(false);
    }
  };

  const inputCls =
    "mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-cyan-600 focus:outline-none focus:ring-1 focus:ring-cyan-600";

  return (
    <div className="mx-auto max-w-sm">
      <div className="anim-fade-up">
        <h1 className="font-display text-3xl font-semibold tracking-wide text-ink">登录</h1>
        <div className="mt-2.5 flex items-center gap-3">
          <span className="h-px w-10 bg-brass" />
          <p className="text-sm text-slate-500">使用分配的账号密码登录后使用风险分析与案例问答。</p>
        </div>
      </div>

      <div className="anim-fade-up mt-6 rounded-xl border border-ink/10 bg-white p-6
                      shadow-[0_8px_30px_rgba(11,27,43,0.08)]" style={{ animationDelay: "0.08s" }}>
        <label className="block text-sm">
          <span className="text-slate-700">用户名</span>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className={inputCls}
            autoComplete="username"
          />
        </label>
        <label className="mt-4 block text-sm">
          <span className="text-slate-700">密码</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
            className={inputCls}
            autoComplete="current-password"
          />
        </label>
        {error && <p className="mt-4 rounded-md bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        <button
          onClick={submit}
          disabled={loading || !username || !password}
          className="mt-6 w-full cursor-pointer rounded-md bg-cyan-600 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-cyan-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? "登录中…" : "登录"}
        </button>
      </div>
    </div>
  );
}
