# 企业智能风险管理系统

**Enterprise Risk Management System** · **V3 任务工作台** · [V2 基线](https://github.com/hollyXIE0514/enterprise-risk-management-system/tree/V2) · Windows 本地演示 · 中文报告

一个面向企业商品价格风险管理的多智能体工作台。以湖南裕能碳酸锂仿真案例为例，从识别采购和销售敞口开始，比较套期保值方案，生成可编辑、可核查的风险管理报告，并把人工指定的方案交给套期会计模块演练。

[**V3 修改说明**](CHANGELOG.md) · [三页项目图解（PDF）](交付物/企业智能风险管理系统_三页图解.pdf) · [离线生成报告](#离线生成报告) · [启动网页工作台](#启动网页工作台) · [配置大模型](#配置大模型) · [操作手册](workbench/README.md)

![系统全景图。RiskCase 识别风险，Derivative 比较方案，DerivReport 生成并核验报告，套期会计接收指定方案。](交付物/预览/01_系统全景.png)

## 为什么要分两期看风险

假设一家正极材料企业按锂价联动结算产品收入，采购原料的价格却在更晚的日期确定。如果锂价先跌后涨，企业可能先少收销售款，再多付采购款。只看两期合计的净敞口，容易漏掉这两次冲击。

| 仿真定价窗口 | 净价格敏感量 | 需要研究的问题 |
| --- | ---: | --- |
| 2026 年 7 月 10 日 | +50 吨 | 锂价下跌时，怎样减少浮动销售收入的损失？ |
| 2026 年 8 月 12 日 | −45 吨 | 计入已有的 5 吨保护后，怎样控制原料涨价带来的成本？ |

工作台按期展示覆盖量、权利金和资金峰值。你可以切换管理目标，对照「不新增套保」基准，查看同一条价格路径下不同方案的经营贡献和资金压力。

> 案例使用冻结资料和仿真假设。合同、头寸、报价及测算结果仅供研究与教学，不能据此判断相关企业的真实业务或套保成效。系统不会执行交易、发起真实审批或写入生产账簿。

## 一轮演练能得到什么

| 模块 | 在工作台中可以做什么 | 交付内容 |
| --- | --- | --- |
| [RiskCase](riskcase/riskcase-app/) | 核对风险来源、分期方向和同类案例的适用条件 | 风险证据、管理需求、待核实事项 |
| [Derivative](derivative/) | 比较期货、期权和领口组合，查看压力情景与预算约束 | 候选方案、合约明细、情景测算 |
| [DerivReport](derivreport/) | 阅读全文、申请编辑、比较版本、追溯引用与审核记录 | **12 章、33 小节的多方案报告**、核查单、审计包 |
| [套期会计](accounting/) | 对指定方案演练关系建立、有效性测试、计量与复核 | 仿真凭证、会计底稿、备忘录 |

[编排基座](orchestrator/)负责核验各模块传递的数据和任务版本。[统一工作台](workbench/)将报告原件、编辑副本和仿真账簿关联到同一轮任务。

<details>
<summary>展开查看工作流程和 AI 参与范围</summary>

![从业务输入到报告和会计交接的工作流程](交付物/预览/02_工作流程.png)

![大模型、计算程序和人工复核的职责分工](交付物/预览/03_AI参与边界.png)

</details>

## 离线生成报告

想先看结果，可以只安装 **Python 3.13** 和项目依赖。以下命令在 Windows PowerShell 中执行。首次下载代码和安装依赖需要联网，仿真本身无需模型密钥。

```powershell
git clone https://github.com/hollyXIE0514/enterprise-risk-management-system.git
cd enterprise-risk-management-system
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r simulation\requirements.txt
.\run_simulation.cmd --comparison --select protection --no-pause
```

上述命令明确指定防护视角并演练套期会计。完成后，终端会打印报告 PDF 和 `summary.json` 的路径。每轮结果单独保存在 `runtime/simulation/<时间戳>/`。

**V2 示例结果**　使用随仓库提供的默认数据，上述演练生成 361 个候选方案，其中 129 个通过约束，报告包含 12 章，2 条仿真套期关系进入待复核状态。

只需比较报告时，运行 `.\run_simulation.cmd --comparison --no-pause`。此命令不指定方案，也不会新增账簿。更多参数见[仿真说明](simulation/README.md)。

## 启动网页工作台

完成上面的代码下载和 Python 环境安装后，还需准备 **Node.js 22.12 或更高版本、MongoDB 服务端和 Redis**。请让启动器能在 `PATH` 中找到 `mongod` 和 `redis-server`。MongoDB 也可安装在 Windows 默认位置。

```powershell
.\.venv\Scripts\python.exe -m pip install -r accounting\requirements.txt langgraph-checkpoint-sqlite==3.0.3 aiosqlite==0.22.1 sqlite-vec==0.1.6
.\run_workbench.cmd --prepare
.\run_workbench.cmd
```

首次构建会使用 npm 下载前端依赖。启动后打开 [http://127.0.0.1:8790/](http://127.0.0.1:8790/)，保留启动窗口。下次可以直接双击 `run_workbench.cmd`。

首页展示企业案例、创建任务和最近任务摘要。要继续已有任务或回看结果，请点击「查看历史」。已归档的原件位于「历史记录 → 归档报告」。

1. 在「创建任务 → 湖南裕能多方案仿真」设置条件，点击「核对条件 → 开始风险识别」。旧结果可从「历史记录 → V2 历史测算」恢复。
2. 审核风险和案例，确认后开始测算。查看完整方案，再选择仅生成比较报告或指定方案并生成草稿。
3. 在「风险管理报告」审核草稿。在线稿可退回指定章节或人工编辑研究段。通过后才归档。
4. 如已指定新增保护，进入「套期会计」确认关系、查看草稿并人工复核凭证。可以从时间线查看历史快照和审核意见。

[V3 操作、断点恢复及团队接口说明](workbench/V3.md) · 工作台为本机仿真，复核人由用户填写。命令行示例保留自动流程。

关闭前先保存编辑内容，再在启动窗口按 **Ctrl+C**。遇到端口占用或登录问题，请查看[工作台说明](workbench/README.md)及 `runtime/workbench/logs/`。

## 配置大模型

默认离线运行。要体验在线分析，在项目根目录将 [`.env.example`](.env.example) 复制为 `.env`，已有配置时直接编辑。填入自己的 `DEEPSEEK_API_KEY`，重启工作台，在创建任务时选择「AI 在线分析与报告」。

- RiskCase 解读风险传导与案例差异，Derivative 提出候选并复核，DerivReport 逐章写作和核验。套期会计助手可按需调用。
- 敞口、定价、预算、合约方向与会计金额由程序计算。是否指定方案由用户决定。在线模式仍使用冻结案例，不实时检索行情。
- 完整在线分析与报告通常约需 **26 次请求**。连接测试、校验重试、补写和会计助手可能产生额外费用。实际用量可在归档记录中查看。

> 在线模式会向 DeepSeek 发送仿真业务、预算、案例指标、候选条款、测算结果和报告证据等内容。请勿使用敏感业务资料，勿提交密钥、登录文件或本机运行目录。工作台提供仿真角色快捷登录，仅适合在可信本机运行。

## 更多资料

- [统一工作台操作手册](workbench/README.md) · 登录、报告编辑、断点恢复与会计演练
- [仿真与验证说明](simulation/README.md) · 输入数据、命令参数、输出文件与复核方法
- [系统集成说明](README-FIRST.md) · 模块目录、运行入口与历史交付背景
- [可编辑的项目图解（PowerPoint）](交付物/企业智能风险管理系统_三页图解.pptx)
