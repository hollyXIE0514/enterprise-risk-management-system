"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { API_BASE, apiFetch, clearSession, getToken } from "@/lib/auth-client";

export default function AuthNav() {
  const router = useRouter();
  const [username, setUsername] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setChecked(true);
      return;
    }
    // 用 token 向服务器确认会话有效（后端重启会清空内存会话，localStorage 里的旧 token 已失效）
    apiFetch(`${API_BASE}/api/me`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((u) => setUsername(u.username))
      .catch(() => clearSession()) // 失效/后端不可达：清掉本地残留会话，导航栏显示"登录"
      .finally(() => setChecked(true));
  }, []);

  const logout = () => {
    // 带 Bearer 头调用 /api/logout，服务端真正吊销会话；再清本地并回登录页
    apiFetch(`${API_BASE}/api/logout`, { method: "POST" }).catch(() => {});
    clearSession();
    setUsername(null);
    router.replace("/login");
  };

  if (!checked) return <span className="text-xs text-slate-400">…</span>;
  if (!username) {
    return (
      <Link
        href="/login"
        className="rounded-md border border-brass-light px-3 py-1.5 text-sm text-brass-light transition-colors hover:bg-brass hover:text-white"
      >
        登录
      </Link>
    );
  }
  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-white/85">{username}</span>
      <button
        onClick={logout}
        className="cursor-pointer rounded-md border border-white/30 px-2.5 py-1 text-xs text-white/80 transition-colors hover:border-white/70 hover:text-white"
      >
        退出
      </button>
    </div>
  );
}
