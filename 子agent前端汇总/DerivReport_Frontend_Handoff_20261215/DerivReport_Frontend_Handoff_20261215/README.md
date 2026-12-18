# DerivReport Agent 前端交付包

- 交付对象：负责将本 Agent 前端与其他 Agent 前端组合的开发者
- 来源工程：`d:\AAA_zeul\Agent_MVP`（DerivReport Agent，本地运行环境未被改动）
- 生成日期：2026-12-15
- 前端技术栈：Vue 3.5 + Vite 5.4 + Tiptap 3.35（仅编辑台使用 Tiptap）
- 不含内容：后端 Python 服务、Agent 运行时、模型与提示词、数据库、node_modules

## 1. 包内容

| 目录/文件 | 说明 |
| --- | --- |
| `frontend/` | 前端源码（可直接 `npm ci && npm run build`），已排除 `node_modules` |
| `built/` | 当前使用的构建产物副本（原 `api/static/`），仅作对照与快速挂载验证，正式组合应以源码重新构建 |
| `README.md` | 本说明 |

`frontend/` 结构：

```
frontend/
├─ index.html            审核台入口
├─ editor.html           编辑台入口
├─ login.html            登录页入口
├─ verify.html           核查中心入口
├─ package.json          依赖与脚本（npm ci / npm run build）
├─ package-lock.json     锁定版本，建议用 npm ci
├─ vite.config.js        base、多入口、outDir、dev 代理
└─ src/
   ├─ api.js             审核台接口封装
   ├─ App.vue            审核台主界面（任务列表/提交/进度/报告预览/版本差异/审核）
   ├─ style.css          审核台全局样式
   ├─ components/        TaskForm / TaskList / ReportPreview / VersionDiff
   ├─ shared/            auth.js（统一鉴权）+ TaskProgress.vue（进度条）
   ├─ editor/            编辑台（EditorApp、段落/表格编辑器、工具栏、序列化、接口封装）
   ├─ login/             登录页
   └─ verify/            核查中心
```

## 2. 页面与路由（当前宿主方式）

四个页面是**独立构建入口**，由后端 FastAPI 直接读 HTML 文件返回，不是前端路由：

| 页面 | 构建产物 | 后端路由 | 前端入口 |
| --- | --- | --- | --- |
| 审核台 | `static/index.html` | `GET /` → 302 到 `/static/index.html`（保留 query） | `index.html` → `src/main.js` |
| 编辑台 | `static/editor.html` | `GET /editor/{task_id}` 读取该 HTML | `editor.html` → `src/editor/main.js` |
| 登录页 | `static/login.html` | `GET /login` | `login.html` → `src/login/main.js` |
| 核查中心 | `static/verify.html` | `GET /verify/{task_id}` | `verify.html` → `src/verify/main.js` |

静态资源由 `app.mount("/static", StaticFiles(...))` 提供，因此 `vite.config.js` 中 `base` 为 `/static/`。

前端从 URL 取任务号的方式（改挂载路径时必须同步修改）：

- 编辑台：`src/editor/api.js` — 先读 `?task=`，否则取路径最后一段；
- 核查中心：`src/verify/VerifyApp.vue` — 用正则 `/\/verify\/([^/]+)/` 从 `location.pathname` 提取；
- 登录页：`src/login/LoginApp.vue` — 读 `?next=`，登录成功后整页跳转回该地址；
- 审核台：`src/App.vue` — 读 `?task=` 用于从编辑台跳回。

## 3. 鉴权约定

- 登录：`POST /api/auth/login`，请求体 `{ username, password }`，返回 `{ token, principal }`；
- 令牌存储：`localStorage` 的 `dr_token` 与 `dr_principal`（`src/shared/auth.js`）；
- 请求头：`Authorization: Bearer <token>`，所有 `/api/*` 写接口均需携带；
- 401 处理：清除本地态并跳转 `/login?next=<当前 path+query>`，`LoginApp` 登录后回跳；
- 身份与角色只从 token 解析，请求体中的身份字段不生效（后端 `api/security.py`）。

## 4. 前端调用的后端接口

审核台（`src/api.js`、`src/components/*`）：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/tasks` | 提交报告任务 |
| GET | `/api/tasks` | 任务列表 |
| GET | `/api/tasks/{id}` | 任务详情 |
| GET | `/api/tasks/{id}/report` | 报告 HTML |
| GET | `/api/tasks/{id}/progress` | SSE 进度流 |
| GET | `/api/tasks/{id}/pdf` | 报告 PDF 下载 |
| GET | `/api/tasks/{id}/reviews` | 评审记录 |
| GET | `/api/tasks/{id}/versions` | 版本列表 |
| GET | `/api/tasks/{id}/diff?a=&b=` | 版本差异 |
| GET | `/api/tasks/{id}/verification` | 核查结果（可缺省） |
| POST | `/api/tasks/{id}/retry` | 重试任务 |
| POST | `/api/tasks/{id}/review?decision=` | 提交审核结论 |
| GET | `/api/chapters` | 章节模板 |
| GET | `/api/bundles` | 可用数据包列表 |
| GET | `/api/report-spec` | 报告规格 |

编辑台（`src/editor/api.js`、`EditorApp.vue`）：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/tasks/{id}/draft` | 读取草稿 |
| PUT | `/api/tasks/{id}/draft` | 保存草稿 |
| PUT | `/api/tasks/{id}/draft/autosave` | 自动保存 |
| POST | `/api/tasks/{id}/draft/preview` | 预览渲染 |
| GET | `/api/tasks/{id}/draft/history` | 修订历史 |
| GET | `/api/tasks/{id}/draft/history/{rev}` | 指定修订 |
| GET | `/api/tasks/{id}/draft-pdf` | 草稿 PDF |
| GET | `/api/tasks/{id}/edit-report` | 编辑守护信息 |
| GET | `/api/tasks/{id}/catalog` | 素材/章节目录 |
| GET | `/api/tasks/{id}/assets/{name}` | 报告内嵌图片等资源 |
| POST | `/api/tasks/{id}/lock?owner=` | 抢占编辑锁 |
| DELETE | `/api/tasks/{id}/lock?owner=` | 释放编辑锁（含 `sendBeacon`） |

核查中心（`VerifyApp.vue`）：`GET /api/tasks/{id}/verification`、`GET /api/tasks/{id}/audit-package/download`、`GET /api/tasks/{id}/verify-sheet.pdf`。

登录页：`POST /api/auth/login`；当前用户：`GET /api/me`。

## 5. 组合到统一前端时的注意点

按影响从大到小排列：

1. **构建输出目录会清空目标目录**。`vite.config.js` 的 `build.outDir` 指向 `../api/static` 且 `emptyOutDir: true`。在组合仓库里直接 `npm run build` 会清空该目录，覆盖其他 Agent 的静态产物。必须先改成独立目录（如 `dist/derivreport/`），或将 `emptyOutDir` 设为 `false` 并确保目录专属于本 Agent。
2. **`base: '/static/'` 是绝对路径**。若统一前端把本 Agent 挂在子路径（如 `/derivreport/`），需同步修改 `base`（或改用相对 `./`）与后端的静态挂载前缀，否则 JS/CSS 会 404。
3. **页面路由由后端直出 HTML**。若统一入口是 SPA 框架路由，需要把四个入口当作子应用挂载（iframe 或微前端），或补写 `route → static/*.html` 的分发；同时页面内的 `window.location` 跳转（`/`、`/login`、`/editor/...`）需要改为统一前端的实际路径。
4. **登录态键名与其他 Agent 冲突**。`dr_token`、`dr_principal` 是全局 localStorage 键，多 Agent 组合后会互相覆盖；`redirectToLogin()` 也写死 `/login`。建议统一到一个鉴权中心，或给键名与登录路径加命名空间。
5. **全局样式会互相污染**。`src/style.css`、`src/login/login.css`、`src/editor/style.css` 直接作用于 `:root` / `html` / `body` / `#app`（含 `box-sizing`、字体、背景色与 CSS 变量 `--ink`、`--accent`、`--line` 等）。同文档组合时建议 iframe 隔离，或给样式加前缀/改为 scoped，并确认宿主未重复定义同名变量。
6. **`/api` 前缀写死**。`src/api.js` 的 `BASE = ''` 与编辑台、核查页中的模板字符串均为绝对 `/api/...`。统一网关若加前缀，这些位置都要改。
7. **Vue 实例与 Tiptap 依赖**。编辑台依赖 `@tiptap/core`、`@tiptap/pm`、`@tiptap/starter-kit`、`@tiptap/vue-3`；若宿主已有 Vue，注意避免双 Vue 实例导致的运行时警告与重复渲染。`package-lock.json` 已锁版本，建议 `npm ci`。
8. **`built/` 是 2026-12-03 的产物**。仅用于对照当前线上形态，源码改动后请重新构建，不要直接改 `built/` 下的 hash 文件名。

## 6. 本地构建与验证

```bash
cd frontend
npm ci
npm run build
```

构建前先确认第 5 节第 1、2 条已按组合方案调整。开发调试：

```bash
npm run dev     # http://localhost:5173，/api 代理到 http://127.0.0.1:8000
```

单页验证路径（由后端托管时）：`/static/index.html`、`/login`、`/editor/<task_id>`、`/verify/<task_id>`。
