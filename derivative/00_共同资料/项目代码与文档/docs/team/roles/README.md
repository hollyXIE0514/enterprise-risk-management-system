# 四人交接入口

交接版：2026-11-05。请先阅读项目根目录 [AGENTS.md](../../../AGENTS.md) 和 [总体方案](../../superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md)，再打开自己的任务书。精确基线提交和文件哈希以交接包 MANIFEST.json 为准。

新电脑的工具安装、测试及本机服务启动见[便携环境说明](../portable-setup.md)。个人 ZIP 内附角色说明直接引用的项目文档；开发仍以共用 Git 基线为准。

| 角色 | 人读 HTML | AI/开发读 Markdown | 进展快照 |
| --- | --- | --- | --- |
| A RiskCase 与数据 | [HTML](riskcase/README.html) | [任务书](riskcase/README.md) | [进展](riskcase/PROGRESS.md) |
| B DerivReport | [HTML](derivreport/README.html) | [任务书](derivreport/README.md) | [进展](derivreport/PROGRESS.md) |
| C Derivative（项目负责人） | [HTML](derivative/README.html) | [任务书](derivative/README.md) | [进展](derivative/PROGRESS.md) |
| D 基座集成与验收 | [HTML](integration/README.html) | [任务书](integration/README.md) | [进展](integration/PROGRESS.md) |

## 如何使用交接包

1. 项目负责人先把共用的 Git 基线包和个人 ZIP 分别交给 A、B、D；C 的说明在同一基线内。没有人从单独的个人 ZIP 开始开发。
2. 查看 `baseline-manifest.json` 的 `branch`，在空目录运行 `git clone --branch <branch> project-baseline.bundle project`；进入 project 后确认 `git rev-parse HEAD` 等于清单中的 `commit`。单分支 Git bundle 需要显式指定分支。
3. 从克隆出的项目内打开对应的 README.html；HTML 可离线阅读。README.md 是编辑与 AI 读取的原件，PROGRESS.md 是带日期的现状快照。
4. 各自创建独立分支，按任务表逐项交付。返还代码提交和 DELIVERY.md；D 合并前检查共同契约、测试及来源边界。
5. 工程联调与真实资料能力分开验收。许可、业务复核、企业敞口或行情未关闭时，不把合成测试称为真实企业报告。

交接包由 docs/team/build_handoff.py 生成，产物仅存放在项目内被 Git 忽略的 runtime/handoff/。不配置远程，不发送消息，不包含 .venv、node_modules、runtime 数据、密钥或受限原文。现有 [四人分工总表](../2026-11-05-四人分工与交接清单.md)提供跨角色关系。
