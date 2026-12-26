# PR #1 复审整改记录

对照文件：《PR1_套期会计智能体_V3修改与验收说明》

- 复核基线：V3 `8c8c3fe`；复审提交：`7ee2c28`
- 本轮整改提交：见 PR #1 复审回复（推送后回填提交号）
- 所有自动测试使用临时数据库；湖南裕能执行验证使用本轮账簿的独立副本。

## 逐项整改

### HAA-01 防止同一张凭证重复过账

修改：`accounting/server/gl_post.py`

- 建批、重试、确认、退回都在同一把写入锁内执行：SQLite 用
  `BEGIN IMMEDIATE`（30 秒 busy timeout），PostgreSQL 用事务级 advisory lock。
- 建批先插入 `exported` 批次占住凭证，再调用模拟推送；批次状态不成功时凭证
  仍处于已复核状态。
- 重试/确认重新校验凭证状态，并检查是否被其他 `exported/posted` 批次占用。
  新批次 B 有效占用后重试 A，会在推送前报错，`_push` 次数不变。
- 确认在写入锁内再次校验归属和状态，并把批次条件更新的状态限定为
  `exported`；重复确认或并发确认只能成功一次。

测试：

```text
python3 -m unittest tests.test_gl_post
8/8 通过
```

新增用例：

- `test_retry_failed_batch_is_rejected_when_newer_batch_reserved_same_entries`
- `test_confirm_is_single_use`
- `test_confirm_rejects_batch_when_voucher_is_reserved_elsewhere`

剩余限制：外部总账接口仍需按 `batchId` 做幂等处理；本修改保证本地批次状态和
推送调用不会由并发重复触发。

### HAA-02 切换期间时保留已关账披露

修改：`accounting/server/service.py` `set_reporting_period` / `_disclosure`；
`accounting/server/disclosure_template.py`

- 切换期间删除原先的 `UPDATE disclosure_item SET period = ...` 迁移语句。
- 旧期间记录保持原 `period` 和 id；新期间按披露编码用 `INSERT OR IGNORE`
  补齐缺项，不覆盖人工说明和核对状态。
- 只补一个缺项时只插入该条；反复切换和重开不会重复。
- 披露查询限定当前报告期间的结束月份；披露页、Word/Excel 导出、期间审计包
  均通过按期间筛选的 `bootstrap` 读取。

测试：`tests.test_reporting_window` 中的
`test_switch_period_preserves_closed_disclosure_and_seeds_new_month`。

### HAA-03 统一日期筛选，避免失败后留下记录

修改：`accounting/server/service.py`、`server/period.py`、`server/tasks.py`

- 估值/测试按具体日期边界筛选；凭证改按 `journal_entry.entry_date` 筛选；
  储备台账按同期间且业务日期在区间内的凭证关联判断。
- 期末流程、月末任务、数据质量、关账检查和期间审计包统一使用同一窗口。
- 期末流程先检查主估值日、期间锁定、凭证状态，再决定是否运行测试或生成凭证；
  执行阶段使用同一事务，调用 `run_test(..., commit=False)` 和
  `generate_entries(..., commit=False)`，任一后续步骤失败会回滚之前的测试和凭证。
- 审计记录传当前操作者 `user["name"]`，不再使用服务默认姓名。
- 月末任务逐关系失败回滚，估值日不在区间时直接跳过。

测试：`tests.test_reporting_window` 中新增

- `test_out_of_window_data_is_excluded_even_with_existing_records`
- `test_start_and_end_day_are_included`
- `test_pipeline_rolls_back_tests_when_a_later_step_fails`

已验证 2026-08-20 至 2026-08-31 下两笔估值、凭证和审计关系均为 0；区间边界
当天数据可纳入；模拟后续步骤异常时测试和凭证均无新增。

### HAA-04 使关账范围与实际锁定一致

修改：`accounting/server/service.py`、`accounting/prototype/app.js`、
`accounting/server/reporting.py`

采用跨月关账方案并保留查询日期自由：

- 只有完整自然月区间允许关账（开始日为当月 1 日、结束日为月末）；不支持的区间
  在服务端 `close_period` 和页面执行按钮两处均被拒绝。
- 关账在一个事务中为覆盖的所有月份写 `period_close`；任一月失败全部回滚。
- 关账检查返回 `coveredMonths`、`lockedPeriods`、`allLocked`、`rangeValid`、
  `periodConfirmed`；页面展示“历史锁定月份”与当前阻断结果，已锁不等于当前
  可关账或检查通过。
- 重开当前区间的已锁月份；切换区间后缩小或扩大时保留原月份锁定记录。

测试：`tests.test_closing_range`（3 项）

- `test_closing_locks_all_covered_months`
- `test_shrinking_range_shows_blockers_separately_from_locked_months`
- `test_close_is_atomic_when_one_month_fails`

### HAA-05 隔离演示行情和任务行情

修改：`workbench/ledger.py`、`accounting/server/service.py`、
`accounting/server/app.py`、`accounting/prototype/app.js`

- 删除 `workbench/ledger.py` 的 `_seed_market`，首次打开任务账簿不再从默认
  演示库或其他账本复制 `market_data`。
- 无行情时任务账簿仍可打开：套期成本及合并敞口中缺失折算的报价不阻断页面。
- 重估先检查最新快照日期是否在报告区间、再按关系品种校验所需 key；缺失或不
  匹配时给出“请先导入匹配行情，原估值未改动”，在 UPDATE 前返回。
- 行情加载要求快照内所有行日期一致，避免混用不同估值日。
- 新增 `POST /api/market/snapshot`（页面“数据质量 → 行情时效 → 导入行情快照
  JSON”）；必须提供当前区间内估值日和来源，按 kind/key 幂等覆盖。

测试：`tests.test_market_isolation`（6 项）覆盖无行情保留原估值、日期越界、
品种错误、匹配快照重估成功、导入来源与重复导入不增行。

剩余限制：`market_data` 当前主键是 `(kind,key)`，每个账本保存一份最新快照；
导入会整份替换当前任务行情。若同一任务需要同时保存多个历史日期快照，需要
后续调整数据模型（本轮未改变表结构）。

### HAA-06 首次打开账簿时确认任务期间

修改：`workbench/ledger.py`、`accounting/server/reporting.py`、
`accounting/server/service.py`、`accounting/prototype/app.js`

- `workbench.ledger.prepare` 每次打开/首次准备账簿都会检查期间：
  - 已有 `periodStart/periodEnd` 的账簿不覆盖（保留管理员设置）；
  - 任务显式带期间时优先；
  - 没有可靠期间时，按非终止关系主估值的最早/最晚日期，取覆盖的完整自然月
    作为候选区间，写 `periodConfirmed=false`，并在数据质量/系统设置提示管理员确认。
- 管理员在“系统设置 → 报告期间”保存后 `periodConfirmed=true`；候选期间未确认
  时不允许关账。
- 新任务和旧账簿走同一准备入口；重开不会重复推定或覆盖人工数据。

测试：`tests.test_reporting_window`

- `test_derived_period_uses_valuation_range_and_waits_for_confirmation`
- `test_explicit_task_period_is_preferred`

本轮湖南裕能账簿已经由管理员保存为 `2026-07-01` 至 `2026-08-31`，数据质量
0 异常，审计包包含 2 条关系，可以关账（总账和行情未导入仅为提示）。

### HAA-07 补齐工作台 Word 导出依赖

修改：`README.md`、`workbench/README.md`、`workbench/prepare.py`

- 工作台安装命令增加 `-r accounting/requirements.txt`（含 `python-docx>=1.1`、
  `openpyxl>=3.1`）；准备流程在启动前显式检查 `docx` 和 `openpyxl` 导入。
- 验证：`service.disclosure_export.docx/xlsx` 导出后分别用 python-docx 与
  openpyxl 打开成功，Word 为 9 条披露数据 + 关系/储备表，Word 封面与 Excel
  封面报告期均为 `2026 年 7 月至 8 月`；`workbench.check` 通过（DOCX & CSV
  verified / draft PDF verified / OK）。

## 本轮回归结果

执行时间：2026-12-26（Asia/Shanghai）

| 检查 | 结果 |
| --- | --- |
| HAA 单元与集成测试 | `401 tests, OK (skipped=1)` |
| HAA 服务验收 `scripts/haa_acceptance.py` | `9/9 项通过` |
| HAA 浏览器验收 `scripts/ui_smoke.mjs` | `29/29 项通过` |
| 统一工作台 `python -m workbench.check` | `OK`，3 runs verified |
| Word / Excel 导出打开 | python-docx / openpyxl 打开成功，报告期为 2026 年 7 月至 8 月 |

## 剩余限制

- HAA-01 的外部总账接口需按 `batchId` 保持幂等；本地模拟接口已防重复确认。
- HAA-05 的 `market_data` 只支持一份当前快照（见上）。
- 新增行情 JSON 导入为任务账簿功能，未在独立演示库额外开放入口；独立演示
  库仍可使用其原有“刷新行情”。
- 未在全新空白操作系统上重装依赖；已按更新后的安装说明补入依赖声明，并在
  当前环境验证 Word、Excel、审计包可下载打开。
