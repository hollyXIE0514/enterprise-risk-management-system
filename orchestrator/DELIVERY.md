# DELIVERY.md｜基座集成与验收（D）交付说明

日期：2026-11-08。按[交付说明模板](../交付说明模板.md)填写。本说明只声明基座集成（D）的工程交付；真实企业资料、获准来源与业务结论不属于本交付范围，见第 4 节未关闭项。

## 1. 我负责什么

- 负责人 / 模块：D｜基座集成与验收（RiskCase → Derivative → DerivReport 三包接入 worker、MongoDB、API 与 Vue；跨模块契约与端到端验收）
- 开始使用的基线提交：`1350539cf42fed6c63408e37474231744b693646`（分支 `team-handoff-2026-11-05`，已核对 `git rev-parse HEAD` 一致）
- 我的分支和最终提交：`dev/integration-macos`，最终提交 `1e7b36e`（此前依次：`e557b97` 行尾归一化、`4c83a02` 基线复现记录、`614440c` M1 契约修订、`767fcc8` 三阶段管道、`201ea1d` API/前端、`b771d1f` D4 验收矩阵）
- 本次完成的步骤：任务书 D0–D5 全部六步；另按 2026-11-08《风险诊断到敞口分析职责与任务调整》完成基座部分（任务书 md 修订 + 同名 HTML、契约修订提案清单、方向冲突反例）

## 2. 我交了什么

| 成果 | 文件位置 | 谁接着用 | 当前状态 |
| --- | --- | --- | --- |
| M1 契约修订稿（bundle_id、非成功契约、结构化章节/主张映射、direction_code、market_as_of） | `docs/d0/contracts.md`、`docs/d0/agent-bundles.v1.schema.json` | A、B、C 消费三包前必须确认 | 完成（待 A/B/C 逐项确认后冻结） |
| 2026-11-08 契约修订提案清单（锁价拆分、情景候选、宏观/产业引用、冲突退回） | `docs/d0/contract-amendment-proposal-2026-11-08.md` | A、B、C、项目负责人评审 | 提案，未合入 Schema |
| 三阶段管道（worker + 事务持久化 + 契约检查 + 失败归因） | `backend/app/stage_pipeline.py`、`worker.py`、`mongo_repository.py`、`bundle_contract.py` | A/C/B 真实模块替换注入源 | 完成（合成注入验证） |
| 正反样例（定量/定性/非成功，冻结格式） | `docs/d0/examples/`（6 个文件） | A/B/C 对接与回归 | 完成，契约测试 32 项覆盖 |
| 模型/报告 API 与 Vue 当前代次展示 | `backend/app/main.py`、`frontend/src/App.vue`、`frontend/src/api/runs.ts` | 项目负责人演示、用户 | 完成 |
| 端到端验收矩阵与真实进程演练 | `docs/d0/integration-matrix.md`、`backend/tests/test_e2e_matrix.py` | 项目负责人签收 | 完成（M3 合成层） |
| 基线复现记录（macOS） | `docs/team/2026-11-06-macOS-基线复现记录.md` | 全体 | 完成 |
| 运行手册与演示步骤 | `docs/team/2026-11-08-运行手册.md`、`docs/team/2026-11-08-演示步骤.md` | 项目负责人、全体 | 完成 |
| MongoDB 集合接口约定 | `docs/d0/mongo-collections-draft.md` | A（RiskCase 资料库） | 底稿，待 A 确认 4 项 |
| 正常样例 | R2 定性链、P1 定量链（`test_e2e_matrix.py`） | A/B/C、验收人 | 通过 |
| 缺数或失败样例 | R1/S1/I1/C2/G1 及方向冲突反例（同上） | 同上 | 通过 |
| 测试与运行记录 | 后端 175 项、前端组件 27 项、API 客户端 6 项、构建；本文件第 3 节 | 全体 | 通过 |

## 3. 怎样复现

1. **环境和依赖**：macOS + Homebrew；Python 3.14（满足 ≥3.13）、Node 26、MongoDB 7.0 副本集（端口 27018，`rsDev`）、Redis（端口 6381，无持久化）。安装命令见[运行手册](docs/team/2026-11-08-运行手册.md)第 1 节。
2. **执行的命令**（项目根目录）：
   ```
   mongod --dbpath runtime/mongo --replSet rsDev --bind_ip 127.0.0.1 --port 27018 --logpath runtime/mongo/mongod.log --logappend --fork   # 首次后执行一次 rs.initiate
   redis-server --port 6381 --bind 127.0.0.1 --dir runtime/redis --save '' --appendonly no --daemonize yes
   python3 -m venv backend/.venv && backend/.venv/bin/python -m pip install -e "./backend[test]"
   backend/.venv/bin/python -m unittest discover -s backend/tests -q
   cd frontend && npm ci && npm test && npm run test:api && npm run build
   ```
3. **输入样例位置**：`docs/d0/examples/`；矩阵样例驱动代码在 `backend/tests/test_e2e_matrix.py` 与 `backend/app/synthetic_pipeline.py`。
4. **预期结果**：后端 `Ran 175 tests ... OK`；前端 `Tests 27 passed`；API 客户端 6 项通过；构建成功。
5. **实际结果和测试日期**：2026-11-08 全部通过（输出见提交记录与矩阵文档）。原始输出可重跑上述命令得到；未运行的测试没有标"通过"。

## 4. 已知缺口和下一步

- **缺什么资料/权限/复核**：获准真实来源（公告四项用途权限均 UNKNOWN）、行情许可、可信业务复核方式、试点企业资料库。
- **阻断的功能与负责人**：
  - 试点企业资料库重建 + Evidence 主体隔离查询 → **A（RiskCase）**；接口约定已备（mongo-collections-draft.md 待 A 确认 4 项）。
  - P2/P3 分支失效重建 → **B（DerivReport）**；状态枚举与失败转换已就绪。
  - A/B/C 对 M1 修订稿与 2026-11-08 提案清单的逐项确认 → **A/B/C**；确认前契约处于"修订稿"状态。
  - 修订清单中锁价/情景/宏观引用字段的实现与对应反例 → **D**，但前置为上述确认。
- **已经用合成数据验证了什么**：任务创建/投递/重领/代次保护全链、三包事务持久化、契约检查与失败归因、API/前端当前代次展示、Redis/MongoDB 重启恢复、9+1 例金标准矩阵（M3 合成层）。
- **需要谁继续做什么**：A 交付资料库与真实 RiskCase 包；C 交付敞口核定与产品分支；B 交付报告生成与分支重建；D 在三方交付后把注入源从合成样例替换为真实模块并复跑矩阵。

## 5. 请接收人检查

- [x] 文件和分支能打开，起始提交正确（`git rev-parse HEAD` = `1e7b36e`，基线 `1350539` 在历史中）。
- [ ] RiskCase 的试点企业资料能在新环境重建、查询和回查来源。（**未勾选：A 未交付**）
- [x] 正常样例与失败样例都可复现（运行第 3 节命令即可）。
- [x] 主体、商品、任务 ID、输入代次和上游包引用一致（契约测试 + 矩阵测试）。
- [x] 真实企业结论与模拟工程样例分开标记（SYNTHETIC 标记保留；demo 与正式路径隔离测试覆盖）。
- [ ] 未完成事项有明确负责人和下一步。（清单在第 4 节；待各负责人认领后此项才可勾选）
