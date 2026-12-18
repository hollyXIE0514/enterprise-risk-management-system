# Entity Candidate Confirmation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 为试点提供有公告锚点的法律主体候选与版本化确认，避免仅改名称就被视为身份核实。

**Architecture:** 只读人工核对目录保存证券代码、法定名称、别名和公告链接。API 返回匹配候选；用户选择目录内候选时，MongoDB 以事务创建新输入代次、身份记录和投递意图。RiskCase 门槛从任务确认状态读取身份，但具体商品和路径仍独立审核。

**Tech Stack:** Python 3、FastAPI、MongoDB、Vue 3/TypeScript。

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md` 第 4.1、4.3 节及接口表。

## Global Constraints

- 只在本项目内写；不批量删除；不存公告全文。
- 候选仅为人工核对的试点目录，不能声称任意企业自动消歧。
- 确认主体不放行商品业务、敞口、报告或衍生品分析。
- 版本冲突不得覆盖较新的输入；普通更名清除原确认。

## Review Focus

- 攻击者提交目录之外的公司 ID 应拒绝。
- 过期输入版本的确认应拒绝。
- 更名后旧身份不能沿用。
- 演示模式仍不能产出真实证据。
- 同名子公司不得继承上市主体证据。

---

### Task 1: 人工候选目录与确认契约

**Files:** `backend/app/identity.py`、`backend/tests/test_identity.py`

- [x] 测试试点别名返回有公告链接的上市主体；无匹配返回空；非法 ID 不能确认。
- [x] 看测试因模块缺失失败。
- [x] 实现严格匹配的目录函数，不做模糊匹配或联网抓取。
- [x] 运行单元测试。

### Task 2: 版本化确认与门槛

**Files:** `backend/app/run_core.py`、`backend/app/mongo_repository.py`、`backend/app/riskcase_gate.py`、`backend/tests/test_mongo_repository.py`、`backend/tests/test_riskcase_gate.py`

- [x] 测试确认产生新代次和审计事件，旧版本拒绝，更名清除身份；缺商品证据仍不能通过门槛。
- [x] 看测试因缺接口失败。
- [x] 在 Mongo 事务中实现确认、投递和状态更新。
- [x] 运行相关及后端全量测试。

### Task 3: API 与页面

**Files:** `backend/app/main.py`、`backend/tests/test_run_api.py`、`frontend/src/api/runs.ts`、`frontend/src/App.vue`、`frontend/tests/run-flow.test.ts`

- [x] 测试候选接口、确认接口和页面选择行为。
- [x] 看测试失败。
- [x] 实现展示公告锚点与用户确认；冲突时要求刷新。
- [x] 运行后端、前端组件/API 测试和生产构建；更新进度文档。

**暂行产品选择：**单一候选仍让用户明确确认。这是试点人工目录的保守交互；正式自动来源解析达到可核实唯一主体后，应按总体方案改为自动确认。

**验收记录：**后端 73 项、前端组件 11 项、API 客户端 5 项、前端构建通过。确认后的演示任务仍保留显式演示来源和报告阻断；旧代次消息不会覆盖确认后的任务。
