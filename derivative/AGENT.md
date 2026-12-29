# Derivative Agent 开发工作说明

本文件供接手本仓库的开发 Agent 阅读。此仓库专用于企业智能风险管理系统中的 **Derivative 子 Agent**。用户当前明确指令优先；本文件是持续工作约定，不将草案、演示或纯工具测试升格为已验收的企业能力。

## 接手时的阅读顺序

1. 每次修改先执行 [README.md 的三项业务价值审查](README.md#每次修改前必读三项业务价值审查)。未通过或依据不足时，在实施前通过当前对话提醒使用者。再核对项目目标、仓库状态和建设路线。
2. [本项目设计](docs/superpowers/specs/2026-11-08-derivative-standalone-project-design.md)与[2026-11-08 职责补充](docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md)：本仓库范围及 RiskCase→Derivative 边界。
3. [总体方案](docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md)与[Derivative 专题设计](docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)：完整系统目标、产品能力和验收门槛。
4. [契约草案](docs/d0/contracts.md)、[v2 Schema 草案](docs/d0/agent-bundles.v2.schema.json)、[上游字段口径](docs/team/2026-11-07-RiskCase交付Derivative字段与口径.md)及[词汇表](GLOSSARY.md)。草案已区分上游 `exposure_inputs[]` 和下游 `exposures[]`，仍待跨负责人评审。
5. [当前入口计划](docs/superpowers/plans/2026-11-08-derivative-project-entry.md)、[核心迁移计划](docs/superpowers/plans/2026-11-08-derivative-core-migration.md)及后续经修订的输入、定价、选择计划；结合实际代码和测试确认进度。

## 任务与能力边界

整个系统由 RiskCase 风险诊断、Derivative 敞口/方案/计算、DerivReport 综合论证与独立核验、基座流程一致性组成。本仓库只实现 Derivative。不要在这里负责宏观和产业资料搜集、完整报告写作或整套系统的端到端发布。

RiskCase 是外部事实的入口：交付已确认法律主体、商品、期间、`RiskPath`、证据与来源/权限信息，以及取得的原始采购、销售、库存、合同、已有保护、经营约束、产品条款、市场和历史资料。风险诊断可给出初步不利方向、条件性情景和缺口，但**不等于企业净敞口**。企业实际敏感的数量、期限和计价部分由 Derivative 根据合同和经营记录独立核定。

Derivative 的处理顺序是：

1. 核对主体、商品、期间、代次、来源用途、引用、单位、币种与时间，拒绝跨主体或混合版本输入。
2. 按企业适用字段重建业务腿和已有保护。分开原始业务量、已固定价格、可转嫁部分、库存、自然/已执行对冲、未定价部分、合同或订单实现风险、基差与期限错配。每个使用的字段都保留来源、核验方式、状态和版本；未知为 `UNKNOWN`，不能补零或由行业统计、宏观趋势、演示头寸推算。
3. 形成 `Exposure`、净敞口口径、可计算性决定和补数清单。若 `RiskPath` 初步方向与已核实合同证据冲突，给出差异和所需补证，退回上游；不静默修改已核实事实。
4. 按单条敞口提出候选产品与可行的多腿方案，检查企业目标、预算、资金、交易对手及运营约束。逐结构核对当前条款、事件顺序、市场输入和产品/模型/方法适用性；模型路线从 `PLANNED` 启用必须有独立验证证据。
5. 由确定性代码计算价格、现金流、企业未对冲与方案后商品相关净损益、成本、基差、残余风险以及经允许的压力和回测结果。大模型可建议产品、模型和解释，但不能产生或改写数值。策略比较先遵守企业约束和验证门槛，再使用专题设计规定的冻结极端情景及排序口径。
6. 输出 `DerivativesBundle`，包含逐字段敞口状态、候选、选择理由、分支状态、缺口和 `DataSupplementRequest`、通过核验的 `ModelRun` 或停估原因、限制、引用，以及条款完整时待业务/法务审核的 `DerivativeContractDraft`。旧代次结果不能作为当前输出。

宏观、产业研究可以解释候选风险，不能直接改变 `Exposure` 数量。基础敞口分析不依赖宏观预测。若做条件性情景压力检验，先分别冻结价格幅度、订单变化、相关性、资金等输入的来源或测试假设，再由代码计算；缺关键联合输入时只作有边界的定性讨论。没有企业数量、期限、定价规则，或产品必要条款、获准行情、适用模型时，对受影响分支停估，说明具体补数路径。研究估值不是市场报价，合约草案不是已签交易。

## 文档与契约的权威关系

当前 [v2 Schema 草案](docs/d0/agent-bundles.v2.schema.json)和[输入字段字典](docs/d0/derivative-input-field-dictionary.md)已把 RiskCase 的原始 `exposure_inputs[]` 与 Derivative 输出的 `exposure_assessments[]`、`exposures[]` 分开；[职责补充](docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md)是该调整的依据。正式实现数据消费者前，仍须由 RiskCase、DerivReport 与基座负责人评审字段可交付性、跨包引用和非成功状态，随后冻结契约；不能把本仓库草案当作已获对方接受的格式。业务边界和模型范围变更时先修订设计及验收条件；入口文件仅摘要并链接权威定义。

`docs/migration/source-map.md` 说明从共同代码仓库复制的原文快照；旧交接目录在迁移期可供核对。新根目录逐步成为唯一维护位置。每次迁移明确来源文件、提交、哈希、目标路径与测试结果，保留旧文件，不批量删除。

## 构建与验证

- 当前根目录已有独立定价、定价后计算工具和静态门槛，另有 `input_acceptance.py`、`data_requirements.py`、`proposals.py`、`selection.py`、`contract_preparation.py` 的受限前置工具；产品/模型路线仍为 `PLANNED`。工具范围与限制见[定价工具说明](docs/d0/commodity-pricing-tools.md)。在根目录用 Python 3.13 运行 `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -v`。这些数学/结构测试只证明所测试的性质，不证明真实合约、行情或企业估值已通过。
- 后续依次建设输入校验、敞口核定、产品准备/补数、类型化条款与模型适用性、确定性计算与比较、合约草案、`DerivativesBundle`。逐产品、模型和方法记录独立复核、边界、单位、版本及限制。缺条件时返回明确的非成功状态。
- 项目负责人将在适当阶段提供正确且有权使用的输入用于独立链路测试。本项目不自行检索、捏造或生成企业、行情、模拟 RiskCase 包或压力结果。正式输入前可使用无企业身份、无市场观测的数学恒等式、退化边界及纯结构规则验证工具。
- 每阶段运行与改动相关的测试，检查根目录引用、Git 变更和实际输出。报告观察到的通过、失败与未运行项目；不得把计划、Schema 存在或测试替身当成能力完成。完整系统流程和最终报告留待集成阶段验收。

## 工作区与安全

只在当前 Derivative 项目根目录内维护新项目文件。内嵌 `00_共同资料/项目代码与文档` 是迁移来源；其历史规则只适用于它自身，不把其中的旧项目目录限制套在新根目录。不要将密钥、受限原文、真实敏感企业数据或本地运行产物提交 Git。来源许可未知不得推定可获取、留存、送模型、计算、展示或导出；按用途逐项判断。

**禁止批量或递归删除文件、目录。** 不使用 `del /s`、`rd /s`、`rmdir /s`、`Remove-Item -Recurse`、`rm -rf`。确需删除时，一次只删除一个已确认的明确文件路径。
