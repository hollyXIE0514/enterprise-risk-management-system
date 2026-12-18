# SDD ledger — plan: docs/superpowers/plans/2026-11-20-llm-led-derivative-simulation.md

2026-11-20。工作区为 `derivative-foundation` 普通检出，已有大量非本任务改动与未跟踪的基础模块。只新增/修改本任务列出的文件；未创建隔离 worktree，未提交或重写他人改动。

提交门槛暂未执行：本链路依赖的 `exposure_assessment.py`、`input_acceptance.py` 等基础模块在接手时已经是未跟踪文件。只提交新增仿真文件会生成无法在干净检出中运行的提交；把这些既有文件一并提交又会越过本任务范围。因此保留工作区供负责人先整理基础模块版本，再拆分提交。

- Ruling: `build_exposure_input` 只作测试投影，敞口数值由隔离的 `assess_simulation_exposure` 恒等式计算。现有正式 `accept_input_bundle` 会正确拒绝合成夹具的 `SYNTHETIC_TEST_ONLY` 字段；把它改成已核实状态会错误抬升来源。代价：这一步尚不能宣称正式 v2 输入验收通过。
- Ruling: 原 `SYN_OPTION_ASK` 的条款引用欧式合约，不能拿来给美式期权当买价；新增版本化美式测试报价并严格匹配执行价、月份、行权方式和标的。代价：测试报价不代表真实可成交行情。
- Task 1: complete — 5 项假设冻结/40 吨独立恒等式测试通过。
- Task 2: complete — 5 项 LLM 端口、拒绝数值与一次修订测试通过；网络适配器需真实凭证验证。
- Task 3: complete — 7 项候选条款与报价门槛测试通过。
- Task 4: complete — 3 项美式定价、独立 FD 基准、到期行权与平仓现金流测试通过。
- Task 5: complete — 2 项企业同情景比较与 LLM 选择约束测试通过。
- Task 6: scripted path complete — 4 项编排正反测试通过；真实模型链路 `LIVE_LLM_NOT_RUN`，因环境未设置 `DERIVATIVE_SIM_MODEL` 与 `OPENAI_API_KEY`。
- Final review: the reviewer identified five Important areas. Added RED→GREEN coverage for interim futures liquidity, inventory book cost, market hash/expiry, cross-candidate selection citations, stage response shape, per-leg draft fields, and multiple option valuation. A mutated market/scenario input and option terms on futures now fail closed.
- Follow-up ruling: 最终选择的文字取舍只能做结构检查（非空、需引用至少一个同代次合格对照方案的准确指标），代码不能证明自然语言语义完整。代价：真实 LLM 选择质量仍需人工阅读或后续独立语言审查；数值与可选集合仍由代码控制。
- Verification: backend 286 tests, simulation `test_*.py` 104 tests, simulation `*_test.py` 37 tests passed after the review fixes. Scripted run: `TEST_COMPLETE`, one actually valued call, selected `C1`, test output serialises to JSON, attached formal bundle remains `SUSPENDED`.
- Live run: `LIVE_LLM_NOT_RUN`; both `DERIVATIVE_SIM_MODEL` and `OPENAI_API_KEY` are absent from this environment. The live adapter was tested with an injected client, not against the provider.

正式产品/模型路线保持 `PLANNED`，输出 `formal_bundle.status` 为 `SUSPENDED`。脚本化端到端证明代码流程，不能代替真实 LLM、真实企业数据、真实行情、交易授权或正式交接验收。

2026-11-21 补充执行：按用户确认的设计，资金预算是硬门槛，期货被排除时允许合格期权与不新增衍生品基线比较并可选择任一方。代码拒绝引用伪造指标、旧代次或被排除期货；测试覆盖初始保证金超预算及情景资金超预算两条路径。真实模型运行 `LLM仿真_2026-11-21_06.json` 返回 `TEST_COMPLETE`，保留期货预算拒绝、80 吨期权的独立数值核验、期权和基线指标引用及测试草案。回归 300/104/37 项通过。正式交接仍停估。
