> [V3 修改说明](CHANGELOG.md) · 统一工作台请先阅读 [人工审核与任务恢复指南](workbench/V3.md)。下文保留早期交付与独立模块说明。

# 企业智能套保风险系统 · 大智能体后端全家桶

> 四智能体拼装产物：**RiskCase → Derivative → DerivReport → 套期会计**，基座（Orchestrator）连接。
> 全部数值可溯源；LLM 零判定；缺口如实降级；演示/真实分轨（`DEMO_ASSUMPTION` / `SYNTHETIC_TEST_ONLY`）。

## 企业智能风险管理系统 · 统一工作台

双击根目录的 [run_workbench.cmd](run_workbench.cmd)，待服务就绪后打开[企业工作台](http://127.0.0.1:8790/)。从「创建任务」开始新仿真，或从「历史记录」继续任务、查看归档。进入任务后可按阶段打开风险管理报告与套期会计。两个专业模块保留原生工作台。详见[运行、登录和验证说明](workbench/README.md)。

## 里程碑二 · 多方案仿真

在系统根目录运行 `python -B derivative/frontend/serve.py`，打开 [Derivative 工作台](http://127.0.0.1:8765)。运行分析后，点击 **仅生成比较报告**，或选定本轮展示方案后点击 **指定当前方案并演练会计**。查看方案不会自动建立套期关系。保留“不新增套保”时只生成报告。

命令行使用 `.\run_simulation.cmd --comparison --no-pause`。显式添加 `--select protection` 可演练分期组合。详见[输入、输出与计量边界](simulation/README.md)。该路径调用本地模块，沿用冻结 RiskCase 资料、仿真业务和隔离账簿。

## 本机快速验证（方案一）

Windows 下双击 [run_simulation.cmd](run_simulation.cmd)，或在项目根目录运行 `.\run_simulation.cmd --no-pause`。每轮输出单独保存在 `runtime/simulation/<时间戳>/`。先看 `summary.json`，其中列出了 PDF 和核查单的相对路径。

本轮验证使用湖南裕能的冻结 RiskCase 仿真包，现场重算衍生品、生成报告并在隔离账簿内制证和模拟复核。无需启动网页、数据库服务或配置模型密钥。安装依赖、验收结果与适用范围见 [本机仿真说明](simulation/README.md)。

下文的多服务部署方式和历史验收记录来自原交付包。本机仿真入口独立运行，尚未验证从网页新建任务、实时调用四个服务的流程。

## 一、目录与角色

| 目录 | 智能体 | 角色 | 自带界面 |
| --- | --- | --- | --- |
| `orchestrator/` | 基座（连接器） | 编排 · 契约校验（29 规则）· 门禁 · 统一入口 | ✅（:5173 驾驶舱）|
| `riskcase/` | RiskCase | 第一棒：风险发现与量化 | ✅（:8000 API + :3000 Web）|
| `derivative/` | Derivative | 第二棒：产品与合约计算 | 批脚本 + :8765 网页 |
| `derivreport/` | DerivReport | 第三棒：12 章报告 | ✅（:8001 报告台）|
| `accounting/` | HedgeAccounting | 第四棒：套期会计 | ✅（:8788 工作台）|

## 二、启动顺序（一台机器全跑）

```bash
# 0. 基础设施
mongod --dbpath <mongo数据目录> --replSet rsDev --bind_ip 127.0.0.1 --port 27018 &
redis-server --port 6381 &                    # 基座用
docker run -d --name c-redis-stack -p 6390:6379 redis/redis-stack-server:latest   # DerivReport checkpoint 用

# 1. 套期会计（:8788，connected 模式；SQLite 即可跑）
cd accounting && HAA_MODE=connected HAA_PORT=8788 python3 -m server.app --host 127.0.0.1 --port 8788 &

# 2. DerivReport（:8001，api + worker 双进程；需 Redis Stack :6390）
cd derivreport && python3 -m venv .venv && .venv/bin/pip install -r requirements-app.txt
REDIS_URL=redis://127.0.0.1:6390/0 MONGO_URL="mongodb://127.0.0.1:27018/?replicaSet=rsDev" \
MONGO_DB=derivreport JWT_SECRET=<自定> .venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8001 &
REDIS_URL=redis://127.0.0.1:6390/0 MONGO_URL="mongodb://127.0.0.1:27018/?replicaSet=rsDev" \
MONGO_DB=derivreport JWT_SECRET=<自定> .venv/bin/python -m worker.main &

# 3. 基座（:8010，配好两个下游地址后四棒全自动）
cd orchestrator/backend && python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
DERIVREPORT_BASE_URL=http://127.0.0.1:8001 DERIVREPORT_USERNAME=orchestrator DERIVREPORT_PASSWORD=<自定> \
HEDGE_ACCOUNTING_BASE_URL=http://127.0.0.1:8788 HEDGE_ACCOUNTING_USERNAME=chenke HEDGE_ACCOUNTING_PASSWORD=<自定> \
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010 &

# 4. 统一入口（:5173）
cd orchestrator/frontend && npm install && npm run dev
```

**首次使用 DerivReport 需建用户**：`python scripts/create_user.py --username orchestrator --password <自定> --role admin`，并把同名凭据注入基座 env。**会计首次切模式**：admin 登录后 `POST /api/mode {"mode":"connected"}`。

## 三、LLM key（可选）

- RiskCase / Derivative 的分析建议与设计环节调用 LLM（DeepSeek 兼容协议）：各自的 `.env` 注入 key，**不入库不进包**。
- 本机离线仿真已验证可在未配置密钥时运行。多服务部署的降级行为需按各服务的实际配置复验。

## 四、原交付包记录的端到端链路

```
湖南裕能（真实年报转录）→ RiskCase 敞口判定（C1 0.4% 红线 hit）→ 采纳矩阵
→ Derivative 配对产物（90 吨敞口 / 40 吨期货 / 盯市 40 万，CHECKED）
→ 基座五道门禁 → 桥接（v1→v3.0）→ DerivReport 12 章 REPORT_READY/SUCCESS
→ 套期会计导入 → 审批 → 有效性测试 → 凭证 → 复核（储备台账 40 万）
```

演示任务示例：DerivReport `ASM-DS-001` / `SYN_TASK_001-BRIDGE-R4`（均 `REPORT_READY`）；基座任务 `SYN_TASK_001`。

## 五、安全声明

- 全包已剔除 `.env` 与一切凭据（已核验 0 处）；各服务密钥（`JWT_SECRET` 等）启动时注入。
- 演示/合成数据全程带 `DEMO_ASSUMPTION` / `SYNTHETIC_TEST_ONLY` 标注，不得作为真实企业结论。
- 各智能体的引擎改动走各自负责人；基座契约变更走 `schema_version` 递增流程。

## 六、各目录详细文档

- 基座：`orchestrator/docs/team/2026-11-08-运行手册.md`、`orchestrator/docs/team/2026-12-14-后端共享与前端制作指南.md`
- 契约冻结：`orchestrator/docs/d0/M1-FROZEN.md`
- 会计：`accounting/README.md`（287 项测试、三态部署）、`accounting/docs/INTEGRATION.md`
- DerivReport：`derivreport/README.md`、`derivreport/docs/RUNBOOK.md`
- RiskCase：`riskcase/README.md`、`riskcase/CLAUDE.md`（引擎纪律与对接三替换点）
- Derivative：`derivative/00_从这里开始.md`、`derivative/仿真数据/README.md`
