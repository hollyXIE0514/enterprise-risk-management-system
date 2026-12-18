# 致 C（Derivative）：需要你确认与交付的事项清单

> 发件：D｜基座集成，2026-11-24。
> 背景：你 11-15 的交付（DELIVERY + 致基座信 + 产品决策 + 停估卡 + 期货基准）已收到并登记——11 项意见全部处理进接口会底稿。本清单只列**尚未关闭**的事项。
> 你的原任务书：`项目代码与文档/docs/team/roles/derivative/README.md`；职责增量见上层《00_风险诊断到敞口分析_职责与任务调整_2026-11-08》。

## 一、D 侧已按你的要求完成（通知，无需回复）

| 你的诉求（DELIVERY 第三节 / 致基座信） | 状态 |
| --- | --- |
| "确认 demo/live worker 只领取对应模式任务" | **已实现**：`RunWorker.serves_mode` 按模式分消费者组，跨模式消息机械跳过；CLI `worker` 默认 live、`--demo-fixture` 即 demo。测试 `backend/tests/test_worker_mode_routing.py` |
| "D 给可复用的冻结 v2 合成正反输入及预期断言" | 前置是契约冻结（分歧 4 裁决 v1/v2 结构）；冻结后 D 首批交付，SYNTHETIC 标记保留 |
| 基座 v1 `direction:mismatch` 与你的 `DIRECTION_CONFLICT` 区别 | 已列入接口会分歧 7，D 给出合并建议（见下） |

## 二、需要你做的 4 件事

### 1. 对 B 的 5 值 `CONTRACT_VIOLATION` 表态（你未表态，D 点名项）

B 提议 outcome 从 4 值扩为 5 值（新增"两包皆成功但互相矛盾"态），附 9 个 gap_code 与合法组合表。你信中同意的是 4 值口径。请表态：接受 5 值、还是维持 4 值（若维持，说明你的 `DIRECTION_CONFLICT` 冲突包如何在 4 值框架内表达而不与"缺数可补"混淆）。D 倾向采纳 B 方案，但需要你确认你的冲突对象结构能挂进去。

### 2. 分歧 1：`COMPUTABLE` 判定方（你与 B 正面冲突，会前必答）

你的立场："COMPUTABLE 由 Derivative 逐项核对后判定"；B 的立场："从候选继承，不得由 Derivative 改写"。D 的调解方向：**上游（A）只能宣告候选与缺失输入；是否 COMPUTABLE 由你核对后判定，但判定的每个输入引用必须逐项落库（`input_refs[]`），判定结果回写后 B 可机械校验引用完整性**。这个方向保留了你的判定权，也满足 B 的可核验要求——是否接受。

### 3. 分歧 4：v1 vs 你的 v2 结构（会前准备成本估算）

你提出 `DerivativeInputBundle` 中间包 + `business_legs[]` 逐腿结构，并明确"D 的 v1 check_chain 不能直接验证 v2 包"——属实。这是接口会最大的结构裁决：**若采纳 v2**，A/B 的字段落点、D 的校验器与样例、前端都要升级（D 会出改造估算，但需要你先给出：v2 Schema 现状是否已自洽、你的 `agent-bundles.v2.schema.json` 与字段词典可否随会前发出供四方预读）；**若不采纳**，你的逐腿核定语义需要映射回 v1 的 `Exposure` 字段，请给出最小映射表。两条路都请准备，会前各附一页成本说明。

### 4. 锁价样例确认

D 已按你信中"逐腿守恒、覆盖腿归属、重复抵扣阻断"要求 + A 的修改意见（`unreconciled_quantity`、`hedge_coverage_basis`）+ B 的单位分离（locked/open 用"吨/月"，hedge/inventory 用"吨"）补出电缆厂样例：`docs/d0/examples/proposal-a-locked-quantity-sample.json`。请确认这三方细则合并后的字段表没有与你 v2 设计冲突的地方。

## 三、你的交付排期（你信中的暂估，D 已记录）

冻结后约 1 周交输入校验与敞口核定可测版本，随后 2–4 周交逐产品可验证合成链路——以契约冻结 + A 的获准输入到位为前提。接口会裁决后此排期写入 DELIVERY.md。

## 四、文件索引

- D 的书面答复（含路由实现说明）：`项目代码与文档/docs/d0/d-reply-to-reviewers-2026-11-16.md`
- 接口会底稿（分歧 1-7）：`项目代码与文档/docs/d0/interface-meeting-prep-2026-11-16.md`
- 锁价样例：`项目代码与文档/docs/d0/examples/proposal-a-locked-quantity-sample.json`
- 你的入口总说明：`项目代码与文档/00_给三位负责人_确认与交付总说明.md`
