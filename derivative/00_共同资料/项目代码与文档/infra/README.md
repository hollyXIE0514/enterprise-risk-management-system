# 本机 D1 依赖启动记录

适用于当前 Windows 开发机。下列命令从本项目根目录运行，服务数据与日志留在被 `.gitignore` 排除的 `runtime/`，并分别在独立终端前台运行。实际 MongoDB 安装位置和端口以本机配置为准；不将其当作通用安装说明。

## MongoDB 单节点副本集

```powershell
New-Item -ItemType Directory -Path 'runtime\mongo' -Force | Out-Null
& 'C:\Program Files\MongoDB\Server\7.0\bin\mongod.exe' --dbpath 'runtime\mongo' --replSet rsDev --bind_ip 127.0.0.1 --port 27018 --logpath 'runtime\mongo\mongod.log' --logappend
```

首次启动后，在另一个终端初始化一次：

```powershell
mongosh --quiet --host 127.0.0.1 --port 27018 --eval 'rs.initiate({_id:"rsDev",members:[{_id:0,host:"127.0.0.1:27018"}]})'
```

验收时检查 `rs.status().set` 为 `rsDev`，并在会话中执行真实测试事务。当前已成功提交一条 `risk_dev.probe` 测试记录。应用连接串应使用 `mongodb://127.0.0.1:27018/?replicaSet=rsDev`，不能连接 standalone 实例来声称事务支持。

## Redis Streams 服务

```powershell
New-Item -ItemType Directory -Path 'runtime\redis' -Force | Out-Null
$runtimeDir = Join-Path (Get-Location) 'runtime\redis'
$logPath = Join-Path $runtimeDir 'redis.log'
& 'D:\redis\redis-server.exe' --port 6381 --bind 127.0.0.1 --dir $runtimeDir --save '' --appendonly no --logfile $logPath
```

另一个终端执行 `& 'D:\redis\redis-cli.exe' -h 127.0.0.1 -p 6381 ping`，预期 `PONG`。当前配置关闭 Redis 本地持久化；任务真相必须保存在 MongoDB，Redis 消息丢失由 MongoDB 投递意图恢复，不能把 Redis 当作唯一状态来源。

## Python 依赖

当前项目内虚拟环境由 `uv venv backend/.venv --python D:\python\python.exe` 创建。安装时将 `UV_CACHE_DIR` 指向本项目 `.uv-cache`，然后安装 FastAPI、PyMongo、redis-py、pytest 和 httpx。首次沙箱网络安装失败；获准网络环境安装成功。依赖版本已记录于 `backend/pyproject.toml`；后续仍需生成锁文件验证可复现构建。

目前依赖版本已记录于 `backend/pyproject.toml`，并已安装 Uvicorn。启动 MongoDB 后，可从项目根目录运行：

```powershell
& 'backend\.venv\Scripts\python.exe' -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8010
```

`GET http://127.0.0.1:8010/api/v1/health/live` 检查 API 进程，`GET /api/v1/health/ready` 分别检查 MongoDB 副本集和 Redis。`POST /api/v1/runs` 需要 JSON `{ "company_name": "湖南裕能" }` 和 `Idempotency-Key` 请求头；`POST /api/v1/runs/{task_id}/inputs` 接受 `expected_version` 与 `payload` 并生成新代次。未配置真实来源的任务会进入 `NEED_MORE_DATA` 并提供 `LIVE_SOURCE_UNAVAILABLE` 原因；报告接口返回 `409 REPORT_NOT_READY`。

另开两个终端分别运行投递器和 worker：

```powershell
$env:PYTHONPATH = 'backend'
& 'backend\.venv\Scripts\python.exe' -m app.cli relay
```

```powershell
$env:PYTHONPATH = 'backend'
& 'backend\.venv\Scripts\python.exe' -m app.cli worker
```

两者默认连接本机 MongoDB `rsDev`、`risk_dev` 数据库及 Redis 6381 端口，可用 `MONGO_URI`、`MONGO_DATABASE`、`REDIS_URL`、`REDIS_STREAM`、`REDIS_GROUP`、`WORKER_ID` 环境变量覆盖。加入 `--once` 可执行一次并退出。Relay 每 30 秒可对仍处于 `CREATED` 或租约已过期的任务重投递；worker 对重复消息做状态保护。长任务心跳、复杂检查点和正式报告生成仍待实现。

## Vue 前端

在 `frontend/` 中运行 `npm ci`、`npm run dev`，访问 `http://127.0.0.1:5173/`。Vite 将 `/api` 代理到本机 8010 端口。运行 `npm test` 验证页面流程，`npm run test:api` 验证 API 客户端，`npm run build` 进行类型检查和生产构建。依赖锁定于 `frontend/package-lock.json`，安装缓存放在项目内 `frontend/.npm-cache/` 并被 Git 忽略。

2026-10-31 本机验收：MongoDB 7.0.39 副本集、Redis 8.8.1、FastAPI/Uvicorn 与 Vue/Vite 分进程运行；HTTP 创建任务后独立 relay 返回 `1`、worker 返回 `processed`，API 状态从 `CREATED` 转为 `NEED_MORE_DATA`，缺口码为 `LIVE_SOURCE_UNAVAILABLE`；前端服务返回 200，其 `/api/v1/health/ready` 代理返回 `ready`。这不代表真实来源、报告或长任务故障恢复已验收。

后续恢复验收增加：`GET /api/v1/runs/{task_id}/events` 返回当前代次的状态事件；每次 worker 领取均使用独立租约令牌，续期与提交须匹配令牌、代次和输入哈希。集成测试模拟 Redis Stream 丢失、租约过期、Relay 补发和新 worker 接管，确认最终状态为 `NEED_MORE_DATA`。

2026-10-31 进一步验收：1 秒租约、1.3 秒模拟阶段运行期间由后台心跳续期，任务正常提交。Redis 6382 端口的无持久化实例真实停止并重启后，Stream 长度为 0；Relay 从 MongoDB 补发 1 条消息，worker 返回 `processed`，任务进入 `NEED_MORE_DATA`。MongoDB `rsDev` 真实停止并重启后，未投递的 `CREATED` 任务和意图仍在，Relay/worker 继续处理至 `NEED_MORE_DATA`。前端支持企业名称更正和当前代次事件查看。以上验证只覆盖当前缺来源分支，不代表 RiskCase、衍生品、报告阶段的长任务恢复已通过。

补充输入 HTTP 接口当前仅允许 `payload.company_name`，用于法律主体名称更正；其他证据、敞口和密钥字段尚无受控接入契约，接口以 422 拒绝。报告 409 响应提供 `next_action`，包括等待研究、确认法律主体、提供获准来源或稍后重试。前端对创建请求失败的同名重试保留幂等键，并支持按任务编号重新打开已有任务。

真实 HTTP 演练中，同键重试返回同一任务；带额外 `api_key` 字段的补充输入返回 422；合法更正生成输入版本 2；独立 relay/worker 执行后，报告接口返回 409 和 `PROVIDE_AUTHORIZED_SOURCE`。

## 显式演示任务

普通创建请求默认 `run_mode=live`。仅为流程演示时，可在页面勾选“使用湖南裕能演示数据”，或在创建 API 中显式传入 `"run_mode":"demo"`，并以 `python -m app.cli worker --demo-fixture` 启动演示 worker。任务和 worker 两侧均需显式选择演示；普通任务即使遇到模拟来源，也不会保存演示检查点。演示任务的湖南裕能旧 MVP 数量被保存为 `DEMO_ASSUMPTION / UNKNOWN`，任务状态为 `NEED_MORE_DATA`、缺口码 `DEMO_ONLY_SOURCE`，报告接口仍返回 409。

`GET /api/v1/runs/{task_id}/source-checkpoint` 仅返回当前代次的来源检查点；新代次尚无检查点时返回 `409 SOURCE_CHECKPOINT_NOT_READY`。页面展示模拟值时同时显示单位、来源类型、核验状态与引用 ID，并明确不能用作真实企业结论。

## RiskCase 前置证据门槛

worker 在结束来源阶段时，连同任务状态、审计事件和来源检查点，在同一 MongoDB 事务保存 `riskcase_gate`。用户可通过 `GET /api/v1/runs/{task_id}/riskcase-gate` 查看当前代次的主体、具体商品关联、风险路径和缺口代码；页面把缺口翻译成可读提示。输入更新后旧代次门槛结果不通过该接口返回。

2026-10-31 初次演练时，湖南裕能演示任务的门槛返回 `eligible=false` 且主体尚未确认。D1 收口后，唯一主体已自动确认；当前演示任务仍返回 `eligible=false`，具体商品证据和风险路径仍为缺口。合成规则测试覆盖只有行业标签、商品关联加受限条件性推断、缺少推断未知条件和四环节直接证据。此门槛不产生风险结论或衍生品建议。

## 试点法律主体候选

`GET /api/v1/runs/{task_id}/company-candidates` 返回当前输入严格匹配的候选及公告链接；当前公开目录仅覆盖“湖南裕能”或其完整法定名称。这一唯一候选在创建或更名时自动确认。`POST /api/v1/runs/{task_id}/company-confirmation` 只用于多主体歧义：接收 `expected_version` 和目录内 `company_id`，成功后产生新代次和 `IDENTITY_CONFIRMED` 审计事件；过期版本返回 409，伪造 ID 返回 422。合成双候选测试验证了 `IDENTITY_AMBIGUOUS` 不投递 worker。确认只解决法律主体，不等于商品业务、敞口或报告核验通过。

## D1 来源异常与演示快照

来源无配置进入 `NEED_MORE_DATA / LIVE_SOURCE_UNAVAILABLE`；权限拒绝进入 `NEED_MORE_DATA / SOURCE_USE_NOT_AUTHORIZED`；来源执行异常进入 `SYSTEM_ERROR / SOURCE_STAGE_ERROR`，只保存错误码而不保存异常原文。页面可调用 `POST /api/v1/runs/{task_id}/retry` 并传 `expected_version` 重新生成代次；旧版本重试返回 409。

演示 worker 将自产的检查点写入项目内 `runtime/source-snapshots/<数据库名>/`：临时文件写入并落盘后，原子改名为不可变 JSON 文件，核对 SHA-256，再把相对路径、哈希、字节数与来源检查点同事务写入 MongoDB。演示 worker 启动时审计该数据库已引用的文件，列出 `missing`、`corrupt`、`unreferenced`、`temporary` 路径；审计只报告，不自动删除。真实公告原文的留存权限仍未确认，因此当前文件机制只用于演示检查点。

2026-10-31 独立进程演练：API 监听 `127.0.0.1:8010`；创建湖南裕能任务自动确认主体，relay/worker 处理后因无获准来源停在 `NEED_MORE_DATA`。MongoDB 与 Redis 同时停止并重启后，已投递消息从 MongoDB 补发，任务只产生一次缺数事件。演示任务的文件审计四项均为空、报告仍为 `NOT_GENERATED`。
