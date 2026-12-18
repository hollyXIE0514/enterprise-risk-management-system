# 套期会计 Agent 集成说明（基座侧）

> 编写：D｜基座集成，2026-12-05。
> 定位：套期会计 Agent（用户自有，`course/hedge-accounting-agent/`）作为第四个下游阶段接在 DerivReport 之后，四 agent 经基座（Orchestrator）集成。命名以**角色全名**为准——会计项目文档里的 A/B/C/D 字母表与本仓库不同，代码与本文一律不用字母。
> 决策依据：并行推进（不等 M1 冻结）+ 直接 import（`POST /api/bundles/import`）；B 的交接包（M2-a）独立推进不受影响。对 RiskCase / Derivative / DerivReport 三方**零新增对齐要求**。

## 1. 数据流

```text
RiskCase → Derivative → DerivReport ──(REPORT_READY 且无 BLOCKING)──▶
基座组装 {taskId, case, derivatives, report} → POST /api/bundles/import →
{batchId, bundleId: HEDGE-{task_id}-{generation_id}, relations[], gaps[]}
人工动作（审批/测试/凭证/复核/关账）经基座 API 代理转发
```

- 提交发生在报告终态提交**之后**，失败只写会计子状态，**不回滚报告终态**。
- 基座前置校验会计服务的硬拒收条件（SUCCESS/CONFIRMED/链路一致/数量勾稽/contract_terms 齐备）；不满足则**不调服务**，记 `INPUT_BLOCKED` + 字段路径级 gaps。
- 软条件（分支非 QUANTIFIED、估值待导入）作为 warnings 随包透传，由会计服务记 gaps。
- 报告正文永不作为数量/估值来源（会计纪律）；基座不做任何数值换算。

## 2. 状态与存储

- `runs.accounting_status`（新字段，仿 `report_status` 先例）：`NOT_SUBMITTED / IMPORTED / INPUT_BLOCKED / SERVICE_UNAVAILABLE`。主状态链与 `REPORT_READY` 终态语义未动。
- 新集合 `accounting_bundles`：唯一 `(task_id, generation_id)` 索引——**基座侧幂等**。重复提交/重投递是 no-op；会计服务 400"已存在/已导入"归一化为 `IMPORTED` + warning。
- 事件：`ACCOUNTING_IMPORTED / ACCOUNTING_INPUT_BLOCKED / ACCOUNTING_SERVICE_UNAVAILABLE / ACCOUNTING_ACTION`（按代次入 events，排序在 MongoDB events 序表尾）。

## 3. API（基座新增）

| 路径 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/runs/{task_id}/accounting` | GET | 会计状态 + 导入回执；未提交时 409 `ACCOUNTING_NOT_SUBMITTED`（带 next_action） |
| `/api/v1/runs/{task_id}/accounting/resubmit` | POST | 重新提交（服务不可用后）；已提交 409 `ACCOUNTING_ALREADY_SUBMITTED`；未配置 409 `ACCOUNTING_NOT_CONFIGURED` |
| `/api/v1/runs/{task_id}/accounting/relations/{relation_id}/actions` | POST | 人工动作代理。body `{action: approve\|test\|entries\|entries_review\|close, actor, decision?, comment?}`。**actor 必填**，记入基座 events 审计；approve/entries_review/close 走会计 reviewer token，test/entries 走 accountant token |
| `/api/v1/runs/{task_id}/accounting/export` | GET | 转发 `/api/bundles/export`（`HedgeAccountingBundle`） |

## 4. 配置（环境变量，均带默认）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `HEDGE_ACCOUNTING_BASE_URL` | 空 | **空 = 会计阶段不装配**（不报错、不静默提交） |
| `HEDGE_ACCOUNTING_TIMEOUT_SECONDS` | 10 | |
| `HEDGE_ACCOUNTING_ACCOUNTANT_USERNAME/PASSWORD` | chenke/demo1234 | 写角色 |
| `HEDGE_ACCOUNTING_REVIEWER_USERNAME/PASSWORD` | wangmin/demo1234 | 审批角色 |
| `HEDGE_ACCOUNTING_ADMIN_USERNAME/PASSWORD` | 空 | 配置后客户端可调 `/api/mode` 切 connected |

**接入前必须**让会计服务处于 `connected` 模式（`HAA_MODE=connected` 或 admin `POST /api/mode`），否则 import 一律 400。

## 5. 会计文档 vs 服务实现的差异（基座已自行处理；会计侧待办反馈）

| 集成说明承诺 | 服务实现实况 | 基座处置 |
| --- | --- | --- |
| `Idempotency-Key` 头幂等，重复导入返回已有关系 | 服务端**不读**该头；重复导入 400 拒收 | 基座唯一索引防重 + 400 归一化 IMPORTED |
| `X-Actor-Id` 记录真实操作人 | 服务端**不读**；操作人 = Bearer token 用户 | 基座 events 强制记录 actor（API 层校验必填） |
| （角色线） | approve 需 reviewer、写操作需 accountant，token 8h 过期 | 客户端按动作选角色 token，401 自动重登一次 |

## 6. 演示与真实链路

- 合成三包管道（synthetic_pipeline）至今只在测试装配——会计提交复用同一纪律：`test_accounting_integration.py` 用 DEMO_ASSUMPTION 标注的数量拆分/contract_terms 富化包走全链（代表未来 Derivative 补丁版落地后的真实路径）。
- 真实数据接入条件：M1 冻结 + Derivative 补丁版落地（`designated_quantity` / `contract_terms` / 逐腿数量拆分进入 Schema——已登记为会计消费必填）。
- `run_mode=demo` 的提交在记录中带 `demo_only: true`，前端明示"演示数据链路不得用于真实记账"。

## 7. 测试

| 套件 | 内容 |
| --- | --- |
| `backend/tests/test_accounting.py`（21 项） | 输入校验矩阵、payload 形状、客户端（登录/401 重登/角色路由）、提交编排（阻断/成功/重复拒收/服务不可用/demo 标记/幂等 no-op） |
| `backend/tests/test_accounting_integration.py`（6 项） | 真实 Mongo/Redis：REPORT_READY → IMPORTED 全链事件、v1 包 INPUT_BLOCKED、服务故障不回滚报告终态、重复拒收归一化、重提交幂等、无提交器保持 NOT_SUBMITTED |
| `backend/tests/test_accounting_api.py`（9 项） | GET/动作代理（actor 必填 422、审计事件、未导入 409、未配置 409）、resubmit 幂等、export 转发 |

后端全量 224 项通过；前端 27 + 6 项测试与构建通过。
