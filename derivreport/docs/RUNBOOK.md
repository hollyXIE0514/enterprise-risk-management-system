# 本地运行手册（前端 + 后端）

> 适用：Windows + PowerShell，仓库根目录 `D:\AAA_zeul\Agent_MVP`。
> 前端由 API 直接托管（`/static`），**不需要单独起前端服务**。

## 0. 前置

| 依赖 | 检查 |
|---|---|
| Docker Desktop | `docker ps` 能通 |
| Python 虚拟环境 | `.venv\Scripts\python.exe --version` |
| DeepSeek Key（可选） | `.env` 里 `DEEPSEEK_API_KEY=...`；没有则用确定性桩（章节内容很少） |
| Node（仅改前端时需要） | `node -v` |

> **Mongo 连接说明**：宿主机默认已改为
> `mongodb://127.0.0.1:27017/?directConnection=true`。
> 因为副本集成员对外宣告的是容器名 `mongo:27017`，宿主机不加 `directConnection`
> 会连上后做拓扑发现失败（`getaddrinfo failed`）。容器内仍由 compose 覆盖为 `mongo:27017`。

## 0.1 只允许一个 worker

多个 worker 会在同一个消费组里抢消息，表现为"保存有时生效、有时卡住"。启动前先检查：

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -match 'worker\.main' } |
  Select-Object ProcessId, CreationDate
```

有多个就先全部结束，再只启动一个。

### 0.2 页面提示"未检测到 worker"怎么查

按顺序：

```powershell
# 1) 有没有进程
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -match 'worker\.main' } |
  Select-Object ProcessId, CreationDate

# 2) 有没有心跳（最近 2 分钟内）
.\.venv\Scripts\python.exe -c "from deriv_report.store.mongo import get_db; from datetime import datetime,timezone; d=get_db()['dr_worker_metrics'].find_one(sort=[('at',-1)]); print(d)"

# 3) worker 启动日志（应看到 worker_start）
Get-Content data\worker.log -Tail 5
```

- **进程不存在** → worker 没启动，或启动后立即退出；用 `python -u -m worker.main` 看报错；
- **进程存在但没有 `worker_start`/心跳** → 多半是 Mongo 连接失败。worker 入口已改为使用 `settings.MONGO_URL`
  （含 `directConnection=true`）；如果你在 `.env` 或环境变量里自己设置了 `MONGO_URL`，也要带 `?directConnection=true`；
- **心跳存在但页面仍警告** → 刷新页面；页面每 2 秒拉一次 `/progress`。

## 1. 启动基础设施

```powershell
docker compose up -d redis mongo
docker compose ps          # 两个都 healthy 再继续
```

## 2. 启动 API 与 worker

开 **两个** PowerShell 窗口，都在仓库根目录：

```powershell
# 窗口 A：API（http://127.0.0.1:8000）
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

```powershell
# 窗口 B：worker（消费 Redis 队列，真正跑图）
.\.venv\Scripts\python.exe -m worker.main
```

> worker 必须起，否则任务一直停在 `QUEUED`。

## 3. 建一个账号（首次）

```powershell
.\.venv\Scripts\python.exe scripts\create_user.py `
  --username zhangsan --password "S3cret!" --name 张三 --role reviewer
```

## 4. 打开前端

浏览器访问 <http://127.0.0.1:8000>（会跳到 `/static/index.html`）。

1. 点右上/顶部进入登录页，或用 <http://127.0.0.1:8000/login>；
2. 用上面账号登录（token 存在浏览器 localStorage）。

## 5. 生成一份报告

在首页左侧表单提交：

| 字段 | 值 |
|---|---|
| task_id | 任意唯一字符串，如 `DEMO-001` |
| case_bundle_path | `tests/fixtures/real_based/case_bundle_v3.0.json` 的**绝对路径** |
| derivative_bundle_path | `tests/fixtures/real_based/derivative_bundle_v3.0.json` 的**绝对路径** |

提交后状态 `QUEUED → REPORT_READY`（有 Key 约 2–4 分钟；命中缓存几十秒）。右侧可预览报告、审核通过/驳回。

## 6. 编辑报告

1. 打开 `http://127.0.0.1:8000/editor/<task_id>`（或从"核查中心/审核台"进入）；
2. **先登录**——编辑锁绑定登录身份，顶栏会显示"当前用户：张三"；
3. 点「申请编辑」拿到锁（另一人此时只能只读）；
4. 点段落开始编辑：支持加粗/斜体、插入数值/图表引用；表格可增删行列；
5. 停止输入约 0.6 秒自动保存；也可点「立即保存」；
6. 保存后 worker 跑守卫 E01–E14 并重排：
   - 通过 → 右侧"守卫"显示通过，状态回 `REPORT_READY`；
   - 拦截 → 右侧列出规则与定位，改完可**直接再次保存**；
7. 顶栏「核查中心」可看完整核验（锚点/辩论/语义/哈希）。

## 7. 发布与核查

1. 审核台点「通过」→ 出正式 PDF/A-2b（末页页脚有签署行）；
2. 有阻断项时会 **409** 拦下，需 `force=true&reason=...` 知情放行（前端会提示）；
3. 核查中心：`/verify/<task_id>`，可下载交接包 JSON 与核查单 PDF。

## 8. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| 一直 `QUEUED` | worker 没起，或 Redis/Mongo 没起 |
| 提交返回 401 | 没登录，先 `/login` |
| 提交返回 429 | 当日配额用尽（`dr_quotas`，默认 200/天） |
| `approve` 返回 409 | 存在阻断项，需知情放行 |
| 编辑保存提示"版本冲突/E00" | 别人先改了；刷新后重新编辑（同一人正常不会出现） |
| 编辑台显示"登录后编辑" | 未登录或 token 过期（24h），重新登录 |
| 右侧 PDF 预览空白 | 浏览器/无头环境对 PDF iframe 支持差；点"在新窗口打开 PDF" |
| 页面 404 或样式丢失 | 前端未构建：`cd frontend; npm run build` |
| 改了前端代码不生效 | 同上，重新 build；或开发时用 `npm run dev`（代理 /api 到 8000） |

## 9. 快捷命令

```powershell
make up          # 起 redis + mongo
make api         # 起 API（热重载）
make worker      # 起 worker
make web         # 构建前端到 api/static
make test        # 宿主机全量测试（需要 redis/mongo）
make test-docker # 容器内全量测试（与 CI 同构）
```

## 10. 测试与开发数据隔离

- 测试使用 **Redis db15 + Mongo `derivreport_test`**（`tests/conftest.py` 强制），
  不会再把 `TASK-*` 之类的测试任务写进你的开发库；
- 历史遗留的测试任务可用脚本清理：

```powershell
python scripts/clean_tasks.py --dry-run    # 先看会删哪些
python scripts/clean_tasks.py --yes --keep DEMO-11291741
```

- 正常跑测试**不需要**停 worker（数据已隔离）；但不要同时起两个 worker 消费同一生产流。

## 11. 日志里的常见"非错误"

| 日志 | 含义 |
|---|---|
| `GET / 307` | 首页重定向到 `/static/index.html`，正常 |
| `GET /favicon.ico 404` | 没放图标，无害 |
| `GET /api/tasks/<id>/verification 404` | 该任务还没有核查快照（草稿未出件/历史测试任务），不是故障 |
| `findfont: Failed to find font weight bold for SimHei` | 中文字体缺 bold 字重，回退到常规字重；已静音，不影响出图 |
| `GET /static/assets/....js 200` | 前端构建产物正常加载 |

## 12. 完整走查（照着做，约 5–8 分钟）

### 12.1 起服务（两个终端）

```powershell
# 终端 1
cd D:\AAA_zeul\Agent_MVP
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

```powershell
# 终端 2
cd D:\AAA_zeul\Agent_MVP
.\.venv\Scripts\python.exe -m worker.main
```

浏览器打开 <http://127.0.0.1:8000>，应看到审核台（任务列表里是 `DEMO-*`）。

### 12.2 登录

访问 <http://127.0.0.1:8000/login>，用：

```
用户名：zhangsan
密码：  S3cret!
```

登录后 token 存在浏览器 localStorage，24 小时有效。

### 12.3 提交任务

首页左侧表单填（**bundle 用绝对路径**）：

| 字段 | 值 |
|---|---|
| task_id | `MY-001`（唯一，重复会撞 checkpoint） |
| case_bundle_path | `D:\AAA_zeul\Agent_MVP\data\golden\real_based\case_bundle_v3.0.json` |
| derivative_bundle_path | `D:\AAA_zeul\Agent_MVP\data\golden\real_based\derivative_bundle_v3.0.json` |

点提交 → 状态 `QUEUED`。
**预期**：有 DeepSeek Key 约 3–4 分钟到 `REPORT_READY`；命中缓存时几十秒。
期间终端 2 会打印节点执行日志；终端 1 会看到 `/api/tasks/MY-001` 轮询。

### 12.4 看草稿

任务出现后点它：右侧显示报告 HTML、状态、审核历史；可点「核查中心」查看 E01–E14、锚点、辩论、语义核验与哈希。

> 若此时核查中心 404：说明该任务还没出过排版快照——等状态到 `REPORT_READY` 再看。

### 12.5 编辑（重点）

1. 打开 <http://127.0.0.1:8000/editor/MY-001>；
2. 顶栏应显示「当前用户：张三」；未登录会显示「登录后编辑」；
3. 点「申请编辑」→ 变「释放」，说明拿到编辑锁（15 分钟无心跳自动释放）；
4. 点任意段落即可编辑：加粗/斜体、插入数值/图表引用；表格可增删行列；
5. 停止输入约 0.6 秒自动保存（顶栏「保存中… → 已保存」）；
6. worker 会跑守卫并重排：
   - 通过：右侧「守卫」显示通过，状态回 `REPORT_READY`；
   - 拦截：右侧列出规则与定位，**改完直接再存**即可（不会锁死）；
7. 数字不能手写：正文出现具体数值会被 E01 拦下——这是设计约束。

### 12.6 审核发布

回到首页选中 `MY-001`：

| 操作 | 结果 |
|---|---|
| 「通过」 | 出正式件 `FINAL`；PDF 末页页脚有 `v1.0.0｜张三｜日期` |
| 「通过」返回 409 | 存在阻断项；确认后用知情放行（`force=true&reason=…`，前端会提示） |
| 「驳回」并填意见 | 带着意见重新生成对应章节（`REGENERATING`） |

正式 PDF：`/api/tasks/MY-001/pdf`。

### 12.7 核查与交接

- 核查中心：<http://127.0.0.1:8000/verify/MY-001>
  - 阻断项可点「定位」跳到编辑台对应段落；
  - 顶部可下载「交接包 JSON」「核查单 PDF」；
- 接口：`/api/tasks/MY-001/verification`、`/api/tasks/MY-001/audit-package`、`/api/tasks/MY-001/audit-log`。

### 12.8 验收清单

- [ ] 提交后状态能从 `QUEUED` 到 `REPORT_READY`
- [ ] 报告正文能看到真实数据（如 `2,280.19`）
- [ ] 编辑能加锁、改字、自动保存，`edit_round` 递增
- [ ] 手写数字会被守卫拦截（E01）
- [ ] 通过后出 `FINAL`，PDF 末页有签署行
- [ ] 核查中心能打开，能下载交接包
- [ ] 交接包 `package_sha256` 与接口返回一致

---

## 13. 干净启动（推荐按这个顺序）

### 13.1 确认没有残留进程

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -match 'uvicorn api\.main|worker\.main' } |
  Select-Object ProcessId, CreationDate
```

有输出就先结束（任务管理器或 `Stop-Process -Id <PID> -Force`），保证 **8000 只有一个 API、只有一个 worker**。

### 13.2 起基础设施

```powershell
cd D:\AAA_zeul\Agent_MVP
docker compose up -d redis mongo
docker compose ps        # 两个都 healthy
```

### 13.3 两个终端

```powershell
# 终端 A：API
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

```powershell
# 终端 B：worker（只开一个）
.\.venv\Scripts\python.exe -m worker.main
```

### 13.4 自检

```powershell
# API 健康
Invoke-WebRequest http://127.0.0.1:8000/api/health -UseBasicParsing

# 登录（应返回 200 + token）
$body = @{username='zhangsan'; password='S3cret!'} | ConvertTo-Json
Invoke-WebRequest http://127.0.0.1:8000/api/auth/login -Method Post `
  -Body $body -ContentType 'application/json' -UseBasicParsing
```

浏览器打开 <http://127.0.0.1:8000> → 登录 `zhangsan / S3cret!`。

### 13.5 需要重置开发库时（会清空任务与用户）

```powershell
docker exec derivreport-mongo mongosh derivreport --quiet --eval "db.dropDatabase()"

.\.venv\Scripts\python.exe scripts\create_user.py `
  --username zhangsan --password "S3cret!" --name 张三 --role reviewer

# 清理 Redis 队列（可选，确保没有旧消息）
.\.venv\Scripts\python.exe -c "from deriv_report.store.redis import get_stream_client; r=get_stream_client(); [r.delete(k) for k in ('dr:queue:reports:live','dr:queue:reports:live:high')]"
```
