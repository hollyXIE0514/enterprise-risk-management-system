# D0 验收样例与当前实现对照

核对日：2026-11-02。对照[金标准样例](gold-standard-cases.md)、[评估办法](evaluation-protocol.md)及本仓库测试。这里的“已有”只表示列出的局部行为经过测试，不代表整例端到端验收通过。真实公告仍只有人工定位目录，复核身份未认证，报告未生成。

| 样例 | 已有的局部验证 | 尚缺的验收证据 |
| --- | --- | --- |
| R1 仅行业关联 | `test_industry_label_without_specific_commodity_link_is_blocked`；缺资料任务进入 `NEED_MORE_DATA` | 固定材料的人工金标准；报告层无企业路径的核验 |
| R2 具体商品关联、传导未知 | `test_specific_business_evidence_and_bounded_inferences_pass_gate`；四环节 Schema 缺前提/未知即拒绝 | 获准来源的逐项证据、可信业务复核、定性 12 章报告与措辞核验 |
| R3 直接证据覆盖传导和影响 | `test_direct_evidence_for_all_four_links_has_direct_scope` 只验证内部证据包 | 对真实原件的主体、期间、范围、许可及结论复核 |
| E1 用户敞口与公开字段混合 | `test_user_supplied_field_can_qualify_conditionally` 只验证字段标签 | 敞口逐字段输入、真实许可、计算与条件性报告措辞 |
| E2 敞口数量缺失、演示头寸存在 | `test_demo_assumption_cannot_be_publicly_corroborated`、`test_demo_source_is_checkpointed_but_cannot_make_real_report` | 产品分支停估与演示情景隔离的端到端报告验收 |
| P1 期货量化、期权停估 | 无产品分支实现 | 用户参与确定条款和计算口径后，建立独立模型与报告验收 |
| P2 期权模型失败、期货有效 | 无模型运行与草稿重建实现 | 分支失效、派生主张废弃、全量重核 |
| C1 次要案例失证 | 无案例库与报告核验实现 | 案例删除、依赖文字清除及重核 |
| C2 核心主张无锚 | 当前报告接口未就绪时返回 409 | 主张映射、核心阻断与 `REPORT_BLOCKED` 验收 |
| I1 同名或母子公司歧义 | `test_ambiguous_identity_pauses_until_current_version_candidate_is_chosen`、`test_ambiguous_candidates_require_current_version_choice` | 更多真实主体样本和人工金标准；报告层拒绝企业结论 |
| S1 官方来源失败或许可未知 | `test_no_live_source_moves_task_to_need_more_data`、`test_source_permission_denial_is_explained_as_missing_authorization`、四用途权限测试 | 获准真实来源适配器的故障、快照与恢复验收 |
| G1 输入变更与旧 worker 竞争 | `test_old_generation_cannot_submit_stage`、`test_changed_input_hash_rejects_old_worker_result`、当前代次 API 测试 | 已有报告 `SUPERSEDED`、旧计算/报告提交被拒的端到端验收 |
| O1 企业与候选商品无关 | 当前门槛会拒绝缺少商品关联的路径 | 可核反证、`OUT_OF_SCOPE` 判定及人工金标准 |
| Q1 停止补数后定性报告 | 当前资料和候选可记录；隔离的 12 章模拟预览只验证结构，正式报告仍关闭 | “结束补数”输入、最低证据复核、真实定性 12 章报告 |
| P3 全部量化分支失效 | 无产品分支与报告重建实现 | 废弃量化主张、重新生成定性报告并全量核验 |

## 下一步排序

1. **可独立继续**：把 R1、R2、I1、S1、G1 的现有局部测试与金标准预期保持一致；继续完善人工来源定位与权限记录，但不把目录线索作为已接入证据。
2. **外部条件**：获取适用于项目处理的来源权限与可核验的业务复核记录，才可把 R2 从结构候选推进到真实 RiskCase 和定性报告。
3. **需用户高度参与**：P1、P2、P3、E1/E2 的产品条款、敞口映射、模型、定价及回测口径；在共同确定前不开展计算实现。

Schema 测试位于 `backend/tests/test_d0_contract_schema.py`，只证明 JSON 结构约束。它不能判断引用 ID 是否真实、内容是否支持主张，也不能替代外部许可或业务裁定。所有样例的“通过”须按[评估办法](evaluation-protocol.md)另行保存预期、实际、差异和复核结论。

## 2026-11-07 Derivative 范围更新

项目负责人已批准[商品风险 Derivative Agent 设计](../superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)。现有 E1/E2/P1/P2/P3 是局部样例，不能代表完整产品能力。新增验收边界如下，当前均**尚无实现证据**：

| 目标 | 所需验收证据 |
| --- | --- |
| RiskCase 唯一输入与补交 | 按[输入清单](../team/2026-11-07-RiskCase交付Derivative输入清单.md)交版本化企业、条款、行情与历史数据；缺字段请求、新代次补交、旧结果失效及许可检查通过 |
| 主流商品产品结构 | 获批设计第 2 节的每个产品家族有完整条款样例、数据门槛、可复算定价、独立基准、边界与压力测试；产品特征组合逐项登记支持状态 |
| 逐敞口策略选择 | 每条敞口单独比较未对冲和各候选的企业净损益；同一冻结极端场景先比较最大净亏损，再比较最差场景组平均净亏损，效果相当时选择较简单策略 |
| 历史回放和实际数据边界 | 再平衡与场景先冻结，无未来信息；真实来源许可、业务复核、现行条款与行情未关闭时只给合成工程验证或明确停估 |
