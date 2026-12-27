# Derivative Agent｜企业商品价格风险管理

本仓库建设企业智能风险管理系统中的 **Derivative 子 Agent**。整个系统从企业名称出发，由 RiskCase 核验资料并诊断风险，Derivative 核定敞口、研究衍生品方案并在条件满足时计算，DerivReport 综合论证与核验，最终由系统交付可追溯的风险管理报告。本仓库独立交付 Derivative 的输入到输出能力；整套系统及最终报告在集成后验收。

## 每次修改前必读三项业务价值审查

每次修改 Derivative 前，Agent 都要先读本节，对每个独立改动逐项回答以下问题。适用范围包括合约、计算、决策流程、前端展示，以及向 DerivReport 交付的内容。

1. **能否改善衍生品合约设计或方案决策？** 指明谁会据此调整工具、数量、执行价、期限或方案取舍，以及依据什么结果调整。
2. **能否识别现有流程无法充分识别的风险？** 指明现有流程的盲点、触发条件和新增的复核依据。
3. **能否为最终风险管理报告提供有依据、可执行的管理建议？** 指明报告可以据此建议谁在什么条件下复核什么，并说明证据来源。

**至少一项有具体依据才通过。** 说明改动会影响哪项判断或行动，以及如何验证。修复、测试、重构和文档维护可说明它们保护了哪项已有能力。仅增加图表、指标或文字，无法说明其用途时，不通过审查。

### 未通过时如何提醒使用者

三项均不满足，或现有信息不足以说明任何一项时，**在实施该项改动前，主动在当前对话中提醒使用者**。说明具体改动、未通过的原因和可行的调整方向。不能只写入文档、代码注释或日志。其他通过审查的改动可以继续。若执行中发现原有依据不成立，立即提醒，并在交付时说明实际处理结果。

例如，收到只增加图表的提议时，可以这样提醒使用者。

> **Derivative 业务价值审查提醒**
>
> 当前提议为五个希腊字母各增加一张三维图，但尚未说明这些图会改变哪项合约决策、揭示什么新风险，或支持哪条报告建议。建议先用分期限净敞口定位保护不足的区间，再将复核条件写入报告。

交付前按实际结果复查。用一句话说明通过了哪项审查、如何验证，明确仍缺少的证据。不能把尚未验证的预期效果写成已实现的能力。

## Derivative 负责什么

多批次合成仿真已接入[八种定价配置与换模复验](docs/briefings/2026-12-27-扩展模型与换模复验.md)。运行环境需要 NumPy 2.x。新版只在合约适用范围内计算，正式企业路线和原主估值保持不变。

RiskCase 交来已确认的法律主体、目标商品、期间、风险路径与证据，以及可取得的原始业务、合同、库存、现有保护、产品条款和市场资料。**风险诊断提供候选方向，不提供已经核定的企业净敞口。** Derivative 逐字段核对采购、销售和库存现金流中的未定价部分、锁价、转嫁、自然和已有对冲、数量与执行风险、基差、单位及期限，形成有来源状态的 `Exposure`。诊断方向与合同证据冲突时，记录差异并退回补证。

对通过敞口门槛的部分，Derivative 按单条敞口提出产品或多腿策略，检查企业约束、完整条款、行情、模型适用性与数值验证。大模型可以提出候选和理由；价格、现金流、企业损益及压力结果只能由确定性代码产生。宏观情景不能改变敞口数量。缺关键字段的分支保持定性或停估，不填造事实和数值。

输出是可追溯的 `DerivativesBundle`：逐字段 `Exposure`、可计算性决定、缺口与补数请求、候选及选择依据、各分支状态、通过核验的 `ModelRun` 或停估原因、适用时的企业未对冲与方案后结果，以及必要条款齐备时供审核的 `DerivativeContractDraft`。研究估值不是市场报价；草案不是已签署合约或交易指令。最终 12 章报告由 DerivReport 和系统集成负责。

## 当前状态（2026-11-17）

| 已有依据或能力 | 尚未完成 |
| --- | --- |
| 当前根目录已有纯数学定价和定价后计算工具、产品/模型静态目录、失败关闭规则、RiskCase 输入身份与来源权限元数据门槛、绑定代次的补数请求、受限 LLM 候选解析、冻结情景排序门槛及仅从上游条款复制的合约草案组装器。连续移动单障碍与连续回望另有受限计算入口。运行 `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -q` 可核对当前测试数。工具细节见[范围说明](docs/d0/commodity-pricing-tools.md)，迁入时的来源与哈希见[迁移来源表](docs/migration/source-map.md)。 | 尚无获准且通过结构/业务验收的完整 RiskCase v2 输入；独立敞口核定、运行时条款到参数映射、真实企业损益与 `ModelRun` 接线、经业务/法务语义检查的完整合约及正式 `DerivativesBundle` 尚未完成。原共同仓库的前后端与任务底座尚未迁入本项目。 |
| [Derivative 设计](docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)确定了目标产品范围、模型及验证门槛。 | 产品、模型和适用路线仍为 `PLANNED`；纯计算函数的数学测试不等于企业估值能力已通过。 |
| [2026-11-08 职责补充](docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md)明确 RiskCase 风险诊断与 Derivative 敞口核定的分界；[v2 契约草案](docs/d0/contracts.md)已把原始 `exposure_inputs[]` 与核定 `exposures[]` 分开，静态交接校验随之调整。 | 字段名称、可交付性和跨包引用仍待 RiskCase、DerivReport 与基座负责人评审；修订的 Schema 是草案，未经过真实数据结构验收。 |

项目负责人会在链路测试时提供正确且可用于测试的输入。本项目不自行检索或生成企业、行情及模拟测试数据。在此之前，可以验证静态规则和不涉及企业/市场事实的纯数学工具，不对外宣称企业适用量化结果。新增的 v2 Schema 关键词子集验证器、来源元数据门槛及关键 `OBJECT` 字段的结构检查尚未接受真实完整输入，不替代跨包引用语义验收或真实数据链路测试；新增合约组装器对缺少审核规则和条款的情况返回 `CONTRACT_INCOMPLETE`。

## 建设顺序

1. 建立根目录的文档与版本基线，逐项迁入 Derivative 专用代码及其现有测试；保留旧交接目录供来源核对。见[入口计划](docs/superpowers/plans/2026-11-08-derivative-project-entry.md)和[核心迁移计划](docs/superpowers/plans/2026-11-08-derivative-core-migration.md)。
2. 根据[风险诊断到敞口职责补充](docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md)评审已修订的[总体方案](docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md)、[Derivative 设计](docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)、[契约与 Schema](docs/d0/contracts.md)，确认 RiskCase 原始资料与 Derivative 核定敞口的字段、状态和引用后冻结交接规则。
3. 实现输入来源、权限、版本、单位及跨包引用校验；核定 `Exposure`，给出冲突退回、缺口与补数请求。
4. 逐产品接通条款、行情、模型适用性与确定性计算；比较企业未对冲与方案后商品相关净损益，验证极端情景和合同完整性。每个结构达到独立验证门槛后才标为支持。
5. 生成 `DerivativesBundle`，用项目负责人提供的输入做 Derivative 独立链路的正反测试。完整系统流程和报告等上游、下游集成后再验收。

原共同项目的三个[输入契约](docs/superpowers/plans/2026-11-07-derivative-input-contract.md)、[定价引擎](docs/superpowers/plans/2026-11-07-commodity-pricing-engines.md)、[选择与集成](docs/superpowers/plans/2026-11-07-derivative-selection-integration.md)实施计划是迁移参考；数据依赖步骤须按新的职责边界和正式输入修订后执行。

## 从哪里开始读

在本目录运行 `python -B frontend/serve.py` 打开[本地工作台](frontend/README.md)，或运行 `python -B run_derivative.py` 后按 `1`。混合仿真使用 RiskCase 行情和合成业务台账，默认并列展示防护、资金和权利金视角及不新增套保的基准。选择视角只影响展示，未自动指定会计关系。主菜单选项 `2` 提示正式企业数据尚未接通。

湖南裕能多批次仿真的在线模式采用两阶段推荐。大模型先按分期敞口和权限从现有报价目录设计两至五组结构，程序再展开可选吨数，独立计算整个有限网格的定价、压力损益、预算资格和换模结果。初稿全被淘汰且仍有可行工具时，模型可调整一次。随后模型在所有可行方案与不新增基准间权衡，提出首选和备选。补选遗漏方案、保留在三项指标上处于劣势的首选均要说明理由。程序复核两项建议并保留固定规则参照。仅有人工作出明确指定后，才可进入新增关系演练。离线模式只提供程序参照，旧记录按原口径查看。

新版多批次仿真采用[固定情景评价协议](docs/superpowers/specs/2026-12-15-derivative-comparison.md)。GARCH 可在网页中关闭，或通过[脚本参数](仿真数据/README.md)关闭。系统根目录的 `run_simulation.cmd` 默认验证原 40 吨期货案例。里程碑二新增 `--comparison` 入口，支持[多方案报告和显式指定后的会计演练](../simulation/README.md)。工作台提供同一入口。

多批次仿真将场内期货、普通期权、场内组合及场外领口、亚式和障碍期权放在同一套仿真规则下比较。单批仿真保留原来的合约、估值、希腊字母和合成路径回放。两条路线的条款及报价均为合成测试。[仿真数据说明](仿真数据/README.md)

多批次仿真在排序前核验各档报价，以对数正态期货模型为基准，增加同期限平值匹配的正态对照和离散障碍积分复验。结果中 `pricing_routes` 登记算法，`pricing_assessment` 保存逐腿验证、区间、参数扰动和全候选重算，`pricing_hash` 绑定证据。默认排序与会计指定规则不变。对照组不代表真实市场报价。详见[多模型定价验收与补数清单](docs/briefings/2026-12-27-多模型定价验收与补数清单.md)和[原实施计划](docs/superpowers/plans/2026-12-27-derivative-model-risk.md)。

本地模型配置：复制根目录 [`.env.example`](.env.example) 为 `.env`，填写 `DERIVATIVE_MODEL`、`OPENAI_API_KEY`，使用兼容服务时可填写 `OPENAI_BASE_URL`。共享读取代码在 `backend/app/derivative/llm_config.py`；当前仿真入口的运行方法见 [仿真数据说明](仿真数据/README.md)。`.env` 已被 Git 忽略，不要把密钥写进 README。

- 接手开发：先读 [AGENT.md](AGENT.md)；Codex 会从根目录 [AGENTS.md](AGENTS.md)进入。
- 系统全貌与验收原则：[总体方案](docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md)。
- Derivative 的目标能力：[专题设计](docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)；产品、模型、条款细节见 [docs/d0](docs/d0/contracts.md)。
- 最新职责边界：[风险诊断到敞口职责补充](docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md)。
- 上游数据要求：[输入清单](docs/team/2026-11-07-RiskCase交付Derivative输入清单.md)、[字段口径](docs/team/2026-11-07-RiskCase交付Derivative字段与口径.md)；它们也需随契约评审更新。
- 术语：[GLOSSARY.md](GLOSSARY.md)。

## 目录与验证

`docs/` 保存新项目的设计、计划、契约和来源映射；`backend/app/derivative/` 保存纯计算和静态校验代码，`backend/tests/` 保存对应测试。现有 `00_共同资料/` 和 `04_Derivative_项目负责人/` 是本机交接来源，保留供迁移核对，不是新仓库的日常开发入口。在根目录用 Python 3.13 运行 `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v` 验证纯工具与静态规则测试。该命令只证明所覆盖的数学和结构行为，不构成正式企业链路测试。

迁移、契约与各能力的状态以实际代码、测试输出和记录为准；本页在每个里程碑后更新。
