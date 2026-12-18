# DerivReport Agent 部署包

| 项目 | 内容 |
|---|---|
| 版本 | `1.0.0`（打包日期 2026-12-04） |
| 适用平台 | Linux x86_64（Ubuntu 22.04/24.04、Debian 12 验证） |
| 交付形态 | 源码包 + Dockerfile + Docker Compose，目标机联网构建 |
| 服务入口 | API + 预构建前端：`http://<server>:8000` |
| 运行单元 | `api`、`worker`、Redis、MongoDB 副本集 |

本包是 **可运行、可自检、可重建前端** 的交付快照，不含本机 `.env`、运行产物、虚拟环境、`node_modules`、`.git` 和退役演示代码。

---

## 1. 系统架构

```text
浏览器
  │  HTTP :8000
  ▼
┌─────────────────────┐        ┌──────────────────────────┐
│ api (FastAPI)       │        │ worker (Python)           │
│ - 登录 / 任务 API    │        │ - 消费 Redis Stream       │
│ - 托管 api/static   │        │ - 跑 N1–N8 报告流水线      │
│ - 读取 Mongo 结果    │        │ - Typst 排版 / PDF        │
└──────┬───────┬──────┘        └──────┬──────────┬────────┘
       │       │                      │          │
       ▼       ▼                      ▼          ▼
   MongoDB   Redis  ◄─────────────── 队列/锁/进度/缓存
   （业务、审计、报告元数据）           （redis-stack，含 RedisJSON）

报告流水线：N1 结构 → N2 断言 → N3 辩论 → N4 渲染 → N5 核验
          → N6 定稿 → N7a 排版 → N7b 编辑 → N8 发布（PDF/A-2b）
```

- **API 与 worker 必须同时运行**；只有 API 时任务会停在 `QUEUED`。
- 前端已构建进 `api/static/`，由 API 直接托管，**不需要单独的前端服务或 Nginx**。
- LLM 调用 DeepSeek；`DEEPSEEK_API_KEY` 为空时自动走确定性桩，流程可跑通但正文内容很少，仅适合离线验收。

---

## 2. 运行环境

### 2.1 服务器要求

| 项目 | 最低 | 建议 |
|---|---|---|
| CPU | 2 核 | 4 核 |
| 内存 | 4 GB | 8 GB |
| 磁盘 | 20 GB | 50 GB（报告与 PDF 会持续增长） |
| 系统 | Linux x86_64 | Ubuntu 22.04/24.04 |
| Docker Engine | 24+ | 最新稳定版 |
| Docker Compose | v2.20+（`docker compose` 子命令） | 最新稳定版 |
| 字符集 | UTF-8 | `LANG=C.UTF-8` |

中文字体由镜像安装（`fonts-noto-cjk`），宿主机无需额外配置。Typst 固定为 `0.15.1`，由 Dockerfile 下载。

### 2.2 网络要求（首次构建）

目标机需要能访问：

| 目标 | 用途 |
|---|---|
| `registry-1.docker.io` / Docker Hub | 拉取 `python:3.12-slim`、`redis/redis-stack-server`、`mongo:7.0` |
| `pypi.org`（或内网镜像） | 安装 `requirements-app.txt` |
| `github.com` / `objects.githubusercontent.com` | 下载 Typst 0.15.1 二进制 |

若目标机在受限网络：

- PyPI：在 `Dockerfile` 的 `pip install` 前加 `-i https://<内网镜像>/simple`，或配置 `pip.conf`；
- Typst：预先下载 `typst-x86_64-unknown-linux-musl.tar.xz`，改 Dockerfile 从本地 `COPY`，或构建时用代理；
- 完全离线：先在可联网机器 `docker compose build`，再 `docker save` 镜像传到目标机 `docker load`（本包未附离线镜像）。

### 2.3 端口

| 端口 | 服务 | 暴露建议 |
|---|---|---|
| `8000` | API + 前端 | 对使用者开放，或经反向代理 + HTTPS |
| `6379` | Redis | **仅内网**，不要对公网开放 |
| `27017` | MongoDB | **仅内网**，不要对公网开放 |

若 8000 被占用，改 `docker-compose.yml` 中 `api.ports` 的宿主机侧，例如 `"18000:8000"`。

---

## 3. 目录结构

```text
DerivReport_Agent_v1.0.0/
├── README.md                  # 本文件
├── .env.example               # 配置模板（复制为 .env）
├── Dockerfile                 # 多阶段镜像：base / runtime / test
├── docker-compose.yml         # redis + mongo + api + worker（+ test profile）
├── Makefile                   # 常用命令封装
├── requirements.txt           # 总依赖（含开发重型包）
├── requirements-app.txt       # 运行时依赖（镜像使用）
├── requirements-dev.txt       # 开发依赖（pandas/playwright/scipy）
├── pytest.ini
├── api/                       # FastAPI 应用 + 预构建前端 static/
│   ├── main.py
│   ├── security.py            # JWT / 角色
│   └── static/                # index/login/editor/verify + assets（已构建）
├── worker/                    # 队列消费者、编辑流
├── deriv_report/              # 核心：图、规则、渲染、存储、核验、发布
├── scripts/                   # create_user / 渲染 / 评测 / 运维脚本
├── typst/                     # Typst 模板、组件、主题
├── frontend/                  # Vue 3 + Vite 源码（改前端时用）
├── tests/                     # pytest 全量测试与夹具
├── data/
│   ├── bundles/inbox/         # 示例数据集（可直接提交）
│   ├── market/                # 市场快照等参考数据
│   ├── golden/                # 评测基线
│   ├── reverse/               # 负向测试包
│   ├── eval/                  # 评测样本
│   └── reports/               # 运行产物目录（挂载到宿主机）
└── docs/RUNBOOK.md            # 原开发机运行手册（命令以本 README 为准）
```

**包内不含**（有意排除）：`.env`、`.git/`、`.venv/`、`frontend/node_modules/`、`data/reports/` 历史产物、`data/*.db`、`*.log`、`.tools/`（本机 typst.exe）、`.tmp/`、`build/`、退役的 `app/ agents/ db/ templates/ pricing/ reporting/`。

---

## 4. 依赖说明

### 4.1 基础设施（由 Compose 提供）

| 组件 | 镜像/版本 | 说明 |
|---|---|---|
| Redis | `redis/redis-stack-server:latest` | 必须带 RedisJSON，`langgraph-checkpoint-redis` 依赖 `JSON.SET`；普通 `redis:7` 不行 |
| MongoDB | `mongo:7.0` | 以单节点副本集 `rs0` 启动；`mongo-init` 一次性初始化，支持事务 |
| Typst | `0.15.1` | Dockerfile 内安装到 `/usr/local/bin/typst` |
| 字体 | `fonts-noto-cjk` | 中文排版；镜像内已删除衬线体以减小体积 |

### 4.2 Python 运行时（`requirements-app.txt`）

- Web：`fastapi`、`uvicorn[standard]`、`python-multipart`、`httpx`
- 模型/配置：`pydantic`、`pydantic-settings`
- 编排/LLM：`langgraph`、`langgraph-checkpoint-redis`、`langchain-core`、`langchain-deepseek`
- 存储：`redis`、`pymongo`
- 数值/图表：`numpy`、`matplotlib`
- 认证：`bcrypt`、`python-jose[cryptography]`
- 测试：`pytest`、`pytest-asyncio`

### 4.3 前端（仅修改前端时需要）

预构建产物已包含，运行不需要 Node。若要改前端：

```bash
# Node 20+ / npm 10+
cd frontend
npm ci
npm run build          # 输出到 ../api/static
```

---

## 5. 配置项

所有配置由 `deriv_report/config.py`（pydantic-settings）读取：**环境变量 > `.env` 文件 > 默认值**。Docker 部署时 Compose 会加载根目录 `.env`，并用 `environment` 覆盖容器内连接串。

### 5.1 最少需要修改的项

| 变量 | 说明 |
|---|---|
| `JWT_SECRET` | **必改**。JWT 签名密钥，泄露等于可伪造任意身份。生成：`openssl rand -hex 32` |
| `DEEPSEEK_API_KEY` | DeepSeek 密钥；留空则走确定性桩 |
| `MONGO_DB` | 业务库名，默认 `derivreport` |
| `DEFAULT_TASKS_PER_DAY` | 每用户每日任务配额，默认 200，`0` 为不限 |

### 5.2 完整配置表

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | DeepSeek API Key；空 = 确定性桩 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | API 地址，可指向兼容网关 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `DEEPSEEK_TIMEOUT` | `120` | 单次请求超时（秒） |
| `DEEPSEEK_MAX_TOKENS` | `8192` | 单次输出上限 |
| `DEBATE_MAX_CLAIMS` | `8` | N3 单报告最多辩论的主张数（控成本） |
| `DEBATE_MAX_TOKENS` | `8192` | N3 输出上限 |
| `JWT_SECRET` | `dev-secret-change-me` | JWT 签名密钥，**生产必须修改** |
| `JWT_TTL_HOURS` | `24` | 登录 token 有效期（小时） |
| `PRICE_INPUT_PER_M` | `2.0` | 输入 token 单价（元/百万） |
| `PRICE_OUTPUT_PER_M` | `8.0` | 输出 token 单价（元/百万） |
| `MAX_TOKENS_PER_TASK` | `0` | 单任务 token 上限，`0` = 不限 |
| `SEMANTIC_ENABLED` | `true` | 是否启用语义核验 |
| `SEMANTIC_BATCH` | `10` | 语义核验批大小 |
| `SEMANTIC_MAX_TOKENS` | `4096` | 语义核验输出上限 |
| `SEMANTIC_BLOCK_RATIO` | `0.0` | UNSUPPORTED 占比达到该值即阻断发布；`0` = 不阻断 |
| `DEFAULT_TASKS_PER_DAY` | `200` | 每用户每日任务配额，`0` = 不限 |
| `DEFAULT_TOKENS_PER_DAY` | `0` | 预留：按租户 token 限额 |
| `ALERT_PENDING_THRESHOLD` | `100` | 积压告警阈值 |
| `ALERT_LEASE_CONFLICTS_PER_MIN` | `5` | 锁冲突告警阈值 |
| `REDIS_URL` | `redis://localhost:6379/0` | 容器内被覆盖为 `redis://redis:6379/0` |
| `MONGO_URL` | `mongodb://127.0.0.1:27017/?directConnection=true` | 容器内被覆盖为 `mongodb://mongo:27017` |
| `MONGO_DB` | `derivreport` | 业务库名 |
| `RENDER_BACKEND` | `typst` | `typst`（默认）或 `html`（逃生舱，不推荐） |
| `TYPST_BIN` | 空 | 空 = 自动探测 PATH；镜像内为 `/usr/local/bin/typst` |
| `TYPST_TIMEOUT` | `60` | 单次编译超时（秒） |
| `TYPST_FONT_PATH` | 空 | 额外字体目录；镜像已含 Noto CJK |
| `TYPST_TEMPLATE_DIR` | `typst` | 模板目录（相对 `/app`） |
| `TYPST_WORK_ROOT` | `build/typst` | 编译工作目录 |
| `TYPST_CACHE` | `true` | 按内容哈希缓存编译结果 |
| `TYPST_VERSION` | `0.15.1` | 必须与镜像内二进制一致 |
| `TEMPLATE_VERSION` | `1.0.0` | 模板库版本，主题/组件变更时递增 |

> `MONGO_URL` 的坑：宿主机直连副本集时若不加 `?directConnection=true`，驱动会做拓扑发现并解析容器名 `mongo:27017` 失败。容器内由 Compose 显式覆盖，不受影响。

---

## 6. 启动步骤

以下命令均在解压后的包根目录执行（示例路径 `/opt/derivreport/DerivReport_Agent_v1.0.0`）。

### 6.0 校验包完整性

```bash
# 校验（在归档所在目录执行）
sha256sum -c SHA256SUMS

# 解压（二选一：Linux 推荐 tar.gz，Windows 可用 zip）
tar xzf DerivReport_Agent_v1.0.0.tar.gz
# unzip DerivReport_Agent_v1.0.0.zip

cd DerivReport_Agent_v1.0.0
```

### 6.1 准备配置

```bash
cp .env.example .env
vim .env
```

至少修改：

```dotenv
JWT_SECRET=<openssl rand -hex 32 的输出>
DEEPSEEK_API_KEY=sk-xxxxxxxx
DEFAULT_TASKS_PER_DAY=200
```

限制 `.env` 权限：

```bash
chmod 600 .env
```

### 6.2 启动基础设施

```bash
docker compose up -d redis mongo
docker compose ps
```

等待 `derivreport-redis`、`derivreport-mongo` 均为 `healthy`，并确认 `derivreport-mongo-init` 退出码为 0：

```bash
docker compose ps -a
# mongo-init 应为 Exited (0)
```

> 首次启动 Mongo 需要初始化副本集，`mongo-init` 只跑一次；若它失败，先看 `docker compose logs mongo-init`。

### 6.3 构建并启动应用

```bash
docker compose build api worker
docker compose up -d api worker
docker compose ps
```

首次构建需要下载基础镜像、apt 字体、Typst 和 Python 包，通常 5–15 分钟（取决于网络）。

### 6.4 创建首个账号

系统没有内置默认账号，必须用脚本创建：

```bash
docker compose exec api python scripts/create_user.py \
  --username admin \
  --password 'ChangeMe!123' \
  --name 管理员 \
  --role admin
```

角色：`reviewer`（提交/编辑/审批/撤销）、`auditor`（只读核查）、`admin`（全部）。密码建议至少 12 位并包含符号。

### 6.5 自检

```bash
# 1) 健康检查
curl -s http://127.0.0.1:8000/api/health
# {"status":"ok"}

# 2) 登录
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe!123"}'

# 3) 浏览器打开
# http://<server-ip>:8000/login
```

API 交互式文档：`http://<server-ip>:8000/docs`。

---

## 7. 示例输入

### 7.1 包内自带数据集

```text
data/bundles/inbox/DS-20260622-YUNENG-LC-v1/
├── case_bundle.json
├── derivative_bundle.json
├── report_meta.json
└── manifest.json
```

容器内对应绝对路径：

```text
/app/data/bundles/inbox/DS-20260622-YUNENG-LC-v1/case_bundle.json
/app/data/bundles/inbox/DS-20260622-YUNENG-LC-v1/derivative_bundle.json
```

也可以使用测试夹具：

```text
/app/tests/fixtures/real_based/case_bundle_v3.0.json
/app/tests/fixtures/real_based/derivative_bundle_v3.0.json
```

### 7.2 页面提交（推荐）

1. 打开 `http://<server-ip>:8000/`，会跳转到登录页；
2. 用 6.4 创建的账号登录；
3. 左侧表单填写：
   - **task_id**：唯一字符串，例如 `DEPLOY-001`（重复会命中旧 checkpoint）；
   - **数据集**：下拉选择 `DS-20260622-YUNENG-LC-v1`（也可手填上面的绝对路径）；
   - **report_type**：默认 `HEDGE_STRATEGY_EVAL`；
   - **mode**：`live`；
4. 提交后状态 `QUEUED → RUNNING → REPORT_READY`（有 Key 约 2–4 分钟，命中缓存更快）；
5. 选中任务可预览 HTML、审核通过/驳回、进入编辑台或核查中心。

### 7.3 API 提交（curl）

```bash
BASE=http://127.0.0.1:8000

TOKEN=$(curl -s -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe!123"}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')

curl -s -X POST "$BASE/api/tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "task_id": "DEPLOY-001",
    "case_bundle_path": "/app/data/bundles/inbox/DS-20260622-YUNENG-LC-v1/case_bundle.json",
    "derivative_bundle_path": "/app/data/bundles/inbox/DS-20260622-YUNENG-LC-v1/derivative_bundle.json",
    "report_type": "HEDGE_STRATEGY_EVAL",
    "mode": "live",
    "priority": "normal"
  }'
# {"task_id":"DEPLOY-001","status":"QUEUED"}
```

轮询与取件：

```bash
# 状态 / 进度
curl -s "$BASE/api/tasks/DEPLOY-001" -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/tasks/DEPLOY-001/progress" -H "Authorization: Bearer $TOKEN"

# HTML 草稿
curl -s "$BASE/api/tasks/DEPLOY-001/report" -H "Authorization: Bearer $TOKEN"

# 审核通过（decision 是查询参数，不是 JSON body）
curl -s -X POST "$BASE/api/tasks/DEPLOY-001/review?decision=approve&note=ok" \
  -H "Authorization: Bearer $TOKEN"

# 有阻断项时知情放行
# curl -s -X POST "$BASE/api/tasks/DEPLOY-001/review?decision=approve&force=true&reason=已复核" \
#   -H "Authorization: Bearer $TOKEN"

# 驳回并带修改意见（会触发重新生成）
# curl -s -X POST "$BASE/api/tasks/DEPLOY-001/review?decision=reject&note=请补充敏感性分析" \
#   -H "Authorization: Bearer $TOKEN"

# 下载正式 PDF
curl -s -L "$BASE/api/tasks/DEPLOY-001/pdf" -H "Authorization: Bearer $TOKEN" -o DEPLOY-001.pdf
```

> 审核通过后 worker 会执行 N8 发布；`/api/tasks/{id}/pdf` 要等任务变为 `FINAL` 才可下载。

### 7.4 投递新数据集

把一个符合约定的目录整体拷到宿主机：

```bash
scp -r DS-20261231-XXXX-LC-v1/ user@server:/opt/derivreport/DerivReport_Agent_v1.0.0/data/bundles/inbox/
```

目录内必须是 `case_bundle.json`、`derivative_bundle.json`、`report_meta.json`、`manifest.json` 四个固定文件名。API 会实时扫描，刷新页面下拉即可看到（无需重启）。约定详见 `data/bundles/README.md`。

---

## 8. 日常运维

### 8.1 日志

```bash
docker compose logs -f api
docker compose logs -f worker
docker compose logs --tail=200 worker
```

### 8.2 启停与重启

```bash
docker compose stop                 # 停止 api/worker/redis/mongo
docker compose restart api worker   # 只重启应用
docker compose down                 # 移除容器（保留命名卷数据）
```

### 8.3 升级

```bash
# 1) 备份（见 8.4）
# 2) 覆盖 deriv_report/ api/ worker/ typst/ 等代码目录，保留 .env 与 data/
docker compose build api worker
docker compose up -d api worker
```

数据库结构变更新增索引在启动时由 `ensure_indexes` 幂等处理。

### 8.4 备份

```bash
mkdir -p backup/$(date +%F)

# MongoDB 逻辑备份
docker compose exec -T mongo mongodump --db derivreport --archive --gzip > backup/$(date +%F)/mongo.gz

# 报告、数据集（宿主机 bind mount，直接打包即可）
tar czf backup/$(date +%F)/reports.tgz data/reports
tar czf backup/$(date +%F)/bundles.tgz data/bundles
```

Redis 只存队列/锁/checkpoint/缓存，业务数据可从 Mongo 重建，一般不必备份；如需保留在途任务，再备份 `redis_data` 卷。

### 8.5 出件位置

- 正式 PDF、草稿、核查单、交接包：宿主机 `data/reports/<task_id>/...`（容器内 `/app/data/reports`）；
- 业务元数据、审计日志：MongoDB `derivreport` 库；
- 队列、锁、checkpoint、缓存：Redis（可丢，重建后从 Mongo 恢复业务数据）。

### 8.6 单 worker 约束

同一套 Redis 只允许 **一个** worker 消费生产流。多个 worker 会争抢消费组消息，表现为“保存有时生效、有时卡住”。水平扩容需先改造队列分区，当前版本不支持。

```bash
docker compose ps worker    # 应为 1 个 running
```

---

## 9. 测试

测试使用 Redis db15 + Mongo `derivreport_test`，与生产库隔离，但要求基础设施已启动：

```bash
docker compose up -d redis mongo
docker compose --profile test run --rm --build test
```

只跑部分用例：

```bash
docker compose --profile test run --rm test python -m pytest tests/contract tests/rules -q
```

宿主机直接跑（需 Python 3.12 + 已安装 `requirements-dev.txt`）：

```bash
python -m pytest -q
```

---

## 10. 非 Docker 运行（可选）

适合临时验证；生产仍推荐 Compose。

前提：Python 3.12、Redis（带 RedisJSON）、MongoDB 7 副本集、Typst 0.15.1 在 PATH、Noto CJK 字体。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-app.txt

# .env 中把连接串指向本机
# REDIS_URL=redis://127.0.0.1:6379/0
# MONGO_URL=mongodb://127.0.0.1:27017/?directConnection=true

uvicorn api.main:app --host 0.0.0.0 --port 8000   # 终端 A
python -m worker.main                              # 终端 B（只开一个）
python scripts/create_user.py --username admin --password 'ChangeMe!123' --role admin
```

---

## 11. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| 任务一直 `QUEUED` | worker 未启动；`docker compose ps worker`、`docker compose logs worker` |
| 启动报 `JSON.SET` 相关错误 | Redis 不是 redis-stack，缺 RedisJSON 模块 |
| Mongo 连接 `getaddrinfo failed` / 事务报错 | 副本集未初始化或 URI 缺 `directConnection=true`；检查 `mongo-init` 日志与 `MONGO_URL` |
| 登录返回 401 | 账号未创建或密码错误；用 6.4 重新创建 |
| 提交返回 403 | 账号角色不是 `reviewer`/`admin` |
| 提交返回 429 | 当日配额用尽（`DEFAULT_TASKS_PER_DAY`） |
| 审核返回 409 | 存在阻断项，需处理或知情放行 |
| PDF 404 | 尚未审核通过，或 `data/reports` 未持久化/被清理 |
| 页面样式丢失、404 | `api/static` 缺失；用本包自带产物或 `cd frontend && npm ci && npm run build` |
| Typst 报 `unknown font family` | 镜像字体未装好；确认使用本包 Dockerfile 构建，勿用精简基础镜像 |
| `permission denied` 写 `data/reports` | 宿主机目录属主与容器 UID 不匹配；`chown -R 1000:1000 data/reports` 或放宽权限 |
| 构建卡在下载 Typst | 目标机访问 GitHub 受限；按 2.2 换源或离线预置 |
| 端口 8000 被占用 | 改 `docker-compose.yml` 宿主机端口映射 |
| `container name already in use` | 同机已有同名部署；`docker compose down` 或改 `container_name`/项目名 |

---

## 12. 安全清单（上线前逐项确认）

- [ ] `JWT_SECRET` 已替换为随机 64 位十六进制，未使用默认值；
- [ ] `.env` 权限 600，未进入版本库、未随包分发；
- [ ] `DEEPSEEK_API_KEY` 仅在服务器环境变量/`.env` 中；
- [ ] 6379 / 27017 未对公网开放（云安全组 + 主机防火墙）；
- [ ] 8000 前置 HTTPS 反向代理，或仅在内网访问；
- [ ] 已删除/禁用演示账号，按最小权限分配 `reviewer`/`auditor`/`admin`；
- [ ] 已配置 `data/reports`、MongoDB 的定期备份与磁盘告警；
- [ ] 日志中未打印密钥、token、完整请求体。

---

## 13. 版本与支持

| 项 | 值 |
|---|---|
| 包版本 | `1.0.0` |
| 代码基线 | 当前工作区快照（非 Git HEAD） |
| Typst | `0.15.1`（`TYPST_VERSION` 必须一致） |
| 模板版本 | `1.0.0`（`TEMPLATE_VERSION`） |
| Python | `3.12` |

包内 `docs/RUNBOOK.md` 是开发机（Windows）的操作手册，命令中的 Windows 路径与 `.venv\Scripts\python.exe` 不适用于本部署；**以本 README 的 Linux/Docker 命令为准**。
