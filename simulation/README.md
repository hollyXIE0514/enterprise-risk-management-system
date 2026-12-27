# 湖南裕能离线仿真

本入口验证从已交付的 RiskCase 风险包到报告、会计凭证和复核的链路。全程使用仿真数据和模拟审核角色，仅供本地验证。不会写入业务账簿、执行交易或发起真实审批。

## 运行

新版在线比较将定价研判按方案编号保存在 `calculation.json` 的 `advice.pricing_views`。重放推荐时复验风险因素、核查项和展示范围。报告按 `focus_id` 取出对应方案的研判，第八章列出采用方法、实际影响组合的换模组数、权利金极差与预算影响。仅含期货或保留基准时不附期权研判。旧版 V2 可按原输入重放。

使用 `--comparison` 生成的多批次报告在决策摘要披露换模风险。第八章列出展示方案实际采用的模型与算法、适用模型的理论净价、极差和标准差，并将全部候选的资格与相对名次变化同展示方案的预算占用分开列示。未指定时，新版在线报告展示 AI 首选，离线及历史旧版展示程序参照。手动指定优先，查看建议不会自动指定。保留基准或只用期货时，省略展示方案的期权净价表，仍披露可用的候选集换模结果。

基座交接时复核 `pricing_hash`，并从 `calculation.json` 提取已通过复核的估值及各换模组。DerivReport 的 `derivative-v3.json` 在 `CALC-MULTI` 的 `parameters.pricing_disclosure` 保存所用合约、模型及分组标识，在 `numeric_fields` 中保存带来源、单位与精度的 `mark` 和 `swap` 字段。领口使用买卖腿的有符号净价。单档金额极差不累加，组合预算来自逐组全候选重算。缺少独立同期报价时不估算市场误差。完整逐档数据及路径仍保存在本轮计算文件中。

在当前电脑双击根目录的 [run_simulation.cmd](../run_simulation.cmd)。命令行运行时可跳过结尾暂停。

```powershell
.\run_simulation.cmd --no-pause
```

启动器依次查找根目录的 `.venv`、`runtime\verify\venv` 和系统 Python。若迁移到新电脑，在根目录用 Python 3.13 建立环境并安装依赖。安装需要能访问软件包源，安装完成后仿真可离线运行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r simulation\requirements.txt
.\run_simulation.cmd --no-pause
```

每次运行创建独立的 `runtime/simulation/<时间戳>/`，控制台首行显示路径。成功返回 0 并写入 `summary.json`。若启动后中止，请查看本轮的 `failure.txt` 和已生成的检查记录。请勿把不同轮次的产物混用。

## 里程碑二 · 多方案报告与隔离会计演练

在系统根目录执行下列命令之一。也可以在 [Derivative 工作台](../derivative/frontend/README.md) 运行分析后使用比较表下方的按钮。

| 命令 | 本轮动作 |
| --- | --- |
| `.\run_simulation.cmd --comparison --no-pause` | 生成比较报告，无指定、无账簿 |
| `.\run_simulation.cmd --comparison --select BASELINE --no-pause` | 明确保留已有保护，不新增套期关系 |
| `.\run_simulation.cmd --comparison --select protection --no-pause` | 指定防护视角，按期限分别演练 |
| `.\run_simulation.cmd --comparison --select premium --no-garch --no-pause` | 关闭补充随机评估，指定低权利金视角 |

`--select` 还接受 `liquidity` 或本轮 `comparison_ids` 中的完整编号。视角退回基准时也不制证。网页由本机服务传入运行编号和结果摘要，并按原始输入复算。变更快照、旧编号、未展示的候选或超出预算都不能进入本次会计演练。

- **数据**　沿用湖南裕能冻结 RiskCase 包，按已核验的年报金额复算两项风险指标。原年报日为 2025-12-31，方案评估日为 2026-06-22。销售与采购的分期台账、已有 5 吨保护、报价和约束均为仿真假设。无需在线模型或生产数据库。
- **比较**　`calculation.json` 保存全体候选及期后回放，`comparison-bundle.json` 保存基座核验后的展示集，`comparison-report.json` 关联原始报告。仅固定情景和约束影响基础比较。默认案例共 361 个候选，129 个通过约束。新版多方案报告有 12 章、33 个小节。分期合约、经营贡献归因、模拟复验和图表按展示方案生成。保留原有保护时省略新增合约明细，关闭补充模型时不生成抽样指标。引用数量以每轮 summary.json 的 anchors 为准。命令行归档全程离线，可选模型研究稿见 [工作台说明](../workbench/README.md)。
- **指定**　指定方案后将原始报告、期后数据和新代次关联保存在 `accounting-input.json`。七月和八月分别核算，领口买卖两腿只计算一份保护数量。未指定和保留基准分别返回 `NOT_SELECTED`、`NO_NEW_HEDGE`。
- **计量**　连续行情按相对涨跌映射至各合成合约，按观察或到期条款复算。工具变动采用毛结算减初始模型净值，剔除点差、手续费和融资。受保护业务变动按同一窗口的浮动采购与销售独立计算，按指定吨数占该期经营净敏感量的比例分摊，不计已有期货、不折现。对手方与评级使用仿真占位，相关性沿用本地会计模块预设的 0.95。
- **核对**　从 `summary.json` 查看报告、核查单和审计包路径。指定新增方案后另看 `journal.json`、`accounting.json` 和 `会计备忘录.md`。默认防护方案的 50 吨障碍看跌为“有效”，22 吨领口为“需再平衡”。两笔凭证都完成仿真复核。有效性结论与凭证平衡分别核对。

## 旧版 40 吨期货案例验收

| 本轮目录下的文件 | 核对内容 |
| --- | --- |
| `summary.json` | 任务、代次、输入和报告摘要、核验统计、会计结果 |
| `case-v1.json`、`all-products.json`、`selected-v1.json` | 原风险包、全部候选、选中的期货子包及其来源 |
| `case-v3.json`、`derivative-v3.json` | 桥接后的报告输入、敞口分解、行情和压力情景 |
| `checks.json`、`verification-final.json` | 规则检查、数值来源和发布核验 |
| `data/reports/SYN_TASK_001/v1.0.0/final/` | 报告 `report_a2b.pdf`、核查单 `verify-sheet.pdf`、审计包 `audit-package.json` |
| `report-for-accounting.json`、`accounting-input.json`、`import.json` | 报告关联、会计交接和导入回执 |
| `会计备忘录.md`、`journal.json`、`accounting.json`、`simulation.sqlite` | 备忘录、凭证、会计包和独立测试账簿 |

本次基准结果为 12 章、26 个数值引用全部有效、零阻断、零警告，未使用强制放行。仿真凭证借贷各 40 万元，复核状态为 `reviewed`。会计包整体状态为 `READY_FOR_REVIEW`，有效性测试结论为 **需再平衡**。凭证复核完成并不代表套期关系已达标或已正式入账。

## 数据和计算边界

1. 读取 [RiskCase 交付包](../orchestrator/docs/d0/deliveries/2026-12-07-a-complete-package/CaseAnalysisBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002.json)，固定任务 `SYN_TASK_001`、代次 `SYN_COMPLETE_GENERATION_002`。本次不从原始年报重新运行 RiskCase。
2. 调用交付适配器和 Derivative 定价代码重算全部 57 个候选。保留 56 个暂停估值的候选，只把唯一已量化的期货分支交给报告和会计。子包重新计算标识及摘要，保留原包引用。
3. 90 吨采购量扣除已锁价 20 吨、已有保护 10 吨，可新增保护 60 吨。新增期货 40 吨，占总量 44.44%，占可新增保护量 66.67%，剩余 20 吨。按每吨 10 万元涨至 11 万元、折现因子为 1 计算，工具变动为正 40 万元，被套期项目对称变动为负 40 万元。
4. 以每吨 9 万、10 万、11 万元测算三个采购情景，假定期现同幅变动，忽略费用、基差及保证金。行情图取本地 LC.GFE 工作簿截至 2025-12-31 的最后 60 个收盘价，仅用于背景展示，不参与合成盯市。
5. 经基座桥接后，在进程内运行 DerivReport 工作流，使用确定性文案、内存检查点和模拟复核。检查报告输入摘要、数值引用、PDF 及审计包，再调用会计服务的业务函数。无需模型密钥、MongoDB 或 Redis。未覆盖网页发起任务、跨服务调度、大模型语义审查或其他企业与产品。

## 回归验证

在项目根目录使用已安装上述依赖的解释器运行。若使用新环境，请把命令中的 `runtime\verify\venv` 换为 `.venv`。

```powershell
.\runtime\verify\venv\Scripts\python.exe -B -X utf8 -m unittest simulation.test_workflow simulation.test_comparison -v
```

旧版 7 项测试覆盖候选范围、行情截止日、情景现金流篡改、数量不平、交接错配、文案校验和端到端输出。多方案另有 8 项测试，覆盖两期三腿、合约与回放篡改、超限、旧运行编号、仅报告及保留基准。端到端测试每轮均新建目录。

根目录的 `MANIFEST.sha256` 保留原交付快照。[本次改动清单](MANIFEST.sha256) 仅记录本次新增和修改的代码、依赖与说明文件，路径相对于项目根目录，不包含运行产物。

## 在线模式回归

使用 `python -B -X utf8 -m unittest simulation.test_online`。测试仅通过回环地址模拟模型协议，测试密钥固定为无效占位值，结果与普通归档分开存放于 `runtime/online-tests`。测试进程通过 `WORKBENCH_TEST_ENDPOINT` 指向回环测试服务，正常运行请勿设置该变量。命令行离线仿真入口保持原样。在线报告须交接网页生成的同一轮仿真结果和摘要，详见[工作台说明](../workbench/README.md)。
