"use client";

// 前端认证助手：token 存 localStorage，apiFetch 统一带 Authorization。
// 真正的权限校验在后端（401/403），前端只做体验层跳转。
// useRequireAuth 供受保护页面调用：向 /api/me 服务器侧验证会话——
// token 存在不等于有效（后端重启即清空内存会话），失效即回登录页。

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

const TOKEN_KEY = "rc_token";
const ROLE_KEY = "rc_role";
const NAME_KEY = "rc_name";

export function saveSession(token: string, role: string, username: string) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(ROLE_KEY, role);
  localStorage.setItem(NAME_KEY, username);
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getRole(): string | null {
  return localStorage.getItem(ROLE_KEY);
}

export function getUsername(): string | null {
  return localStorage.getItem(NAME_KEY);
}

export function clearSession() {
  [TOKEN_KEY, ROLE_KEY, NAME_KEY].forEach((k) => localStorage.removeItem(k));
}

export async function apiFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(url, { ...options, headers });
}

export const API_BASE = "http://localhost:8000";

// 受保护页面的统一守卫：返回 true 才渲染页面内容。
// 无 token / token 失效（401）/ 后端不可达 → 回登录页（fail-closed，
// 后端没起来时任何页面都无法工作，回登录页配合登录报错给出明确提示）。
// 指定 role 时角色不符 → 回风险分析页。校验完成前渲染 null，不闪现受保护内容。
export function useRequireAuth(role?: string): boolean {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let cancelled = false;
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    apiFetch(`${API_BASE}/api/me`)
      .then(async (resp) => {
        if (cancelled) return;
        if (resp.status === 401) {
          clearSession();
          router.replace("/login");
          return;
        }
        if (!resp.ok) {
          router.replace("/login");
          return;
        }
        const me = await resp.json();
        if (role && me.role !== role) {
          router.replace("/analyze");
          return;
        }
        setReady(true);
      })
      .catch(() => {
        if (!cancelled) router.replace("/login");
      });
    return () => {
      cancelled = true;
    };
  }, [router, role]);
  return ready;
}
