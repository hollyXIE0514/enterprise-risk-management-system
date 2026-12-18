(function () {
  "use strict";

  const TOKEN_KEY = "haa_token";

  function getToken() {
    try {
      return window.localStorage.getItem(TOKEN_KEY);
    } catch (err) {
      return null;
    }
  }

  function setToken(token) {
    try {
      if (token) window.localStorage.setItem(TOKEN_KEY, token);
      else window.localStorage.removeItem(TOKEN_KEY);
    } catch (err) {
      /* 隐私模式下忽略 */
    }
  }

  function authHeaders(extra) {
    const token = getToken();
    return Object.assign({}, extra || {}, token ? { Authorization: "Bearer " + token } : {});
  }

  function authRequired(message) {
    const err = new Error(message || "登录已过期");
    err.authRequired = true;
    return err;
  }

  async function loadBootstrap() {
    let res;
    try {
      res = await fetch("/api/bootstrap?t=" + Date.now(), {
        cache: "no-store",
        headers: authHeaders({ Accept: "application/json" }),
      });
    } catch (err) {
      return null;
    }
    if (res.status === 401) throw authRequired();
    if (!res.ok) return null;
    const data = await res.json();
    if (!data || !data.meta || !Array.isArray(data.relations)) return null;
    return data;
  }

  async function login(username, password) {
    const preset = password === null;
    const res = await fetch(preset ? "/api/workbench/login" : "/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(preset ? { "X-Workbench": "login" } : {}) },
      body: JSON.stringify(preset ? { username } : { username, password }),
    });
    if (!res.ok) {
      let message = "用户名或密码错误";
      try {
        const data = await res.json();
        if (data && data.error) message = data.error;
      } catch (err) {
        /* 忽略解析失败 */
      }
      throw new Error(message);
    }
    const data = await res.json();
    setToken(data.token);
    return data;
  }

  async function logout() {
    try {
      await fetch("/api/logout", { method: "POST", headers: authHeaders() });
    } catch (err) {
      /* 离线时忽略 */
    }
    setToken(null);
  }

  async function post(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json",
        ...(path === "/api/assistant" && body?.online ? {"X-Workbench":"accounting-review"} : {}) }),
      body: JSON.stringify(body || {}),
    });
    if (res.status === 401) throw authRequired();
    if (!res.ok) {
      let message = "请求失败";
      try {
        const data = await res.json();
        if (data && data.error) message = data.error;
      } catch (err) {
        /* 忽略解析失败 */
      }
      throw new Error(message);
    }
    return res.json();
  }

  async function get(path) {
    const res = await fetch(path, { headers: authHeaders() });
    if (res.status === 401) throw authRequired();
    if (!res.ok) {
      let message = "请求失败";
      try {
        const data = await res.json();
        if (data && data.error) message = data.error;
      } catch (err) {
        /* 忽略解析失败 */
      }
      throw new Error(message);
    }
    return res.json();
  }

  async function download(path, filename) {
    const res = await fetch(path, { headers: authHeaders() });
    if (res.status === 401) throw authRequired();
    if (!res.ok) {
      let message = "导出失败";
      try {
        const data = await res.json();
        if (data && data.error) message = data.error;
      } catch (err) {
        /* 忽略解析失败 */
      }
      throw new Error(message);
    }
    const warnings = Number(res.headers.get("X-Export-Warnings") || 0);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { warnings: warnings };
  }

  window.HAAApi = {
    download: download,
    get: get,
    loadBootstrap: loadBootstrap,
    login: login,
    logout: logout,
    post: post,
    getToken: getToken,
  };
})();
