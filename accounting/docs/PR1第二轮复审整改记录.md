# PR #1 第二轮复审整改记录

对照《PR1_套期会计智能体_V3第二轮修改与验收说明》

- 复审基线：`4bb2064`（目标 main / V3 为 `8c8c3fe`）
- 第二轮修复提交：见 PR #1 复审回复（推送后回填）
- 验证日期：2026-12-27（Asia/Shanghai）
- 修复方式：在独立 SQLite 副本上复现；不修改实际工作账簿；本轮新增回归用例。

## 逐项整改

### R2-01 · 跨月关账漏查前面的月份

修改：`accounting/server/service.py`

- 新增 `reconcile_gl_months()`，按 `window_months()` 返回的**全部覆盖月份**逐月调用 `reconcile_gl()`；
  返回每个月的 `rows`、`summary`、`balanced`、未导入月份和已导入但不平衡的月份。
- `closing_checklist()` 的 `gl` 检查使用所有覆盖月份，任一已导入月份有差异/缺少总账即为
  `block`；详细文字包含月份和差异科目（如 `2026-07：衍生金融工具（差异 +100.00）`）。
- 一部分月份已导入且平衡、另一部分未导入时，保持「未导入」为警告而非全部一致；
  仍沿用总账未导入仅提示的规则。
- `close_period()` 已在 `BEGIN IMMEDIATE` 写锁内重新调用 `closing_checklist()` 后才写
  `period_close`，与检查使用相同月份集合。

回归：`accounting/tests/test_closing_range.py` 新增 4 项

- 7 月差 100、8 月平衡：清单指出 2026-07 及科目，直接关账被拒绝，没有新增月份锁。
- 7 月平衡、8 月差 100：同样拒绝。
- 7、8 月均平衡：一次关账锁定两个月。
- 只导入部分月份：按未导入警告显示，不标为全部一致。

### R2-02 · 点取消仍执行重开

修改：`accounting/prototype/app.js`

- `reopen-period` 事件先判断 `reason === null` 即返回，不再用 `|| ""` 把取消转成空串继续提交。
- `window.prompt` 文案明确列出 `DB.closing.lockedPeriods`，显示本次将重开的月份。
- 只有明确确认才发送一次 `POST /api/closing/reopen`；确认空文本时按服务端默认原因处理，取消与空文本走不同路径。

验证：

- 浏览器（独立测试副本，用 Playwright 监听请求）：
  - 取消：`posts=0`，已锁月份、状态不变；
  - Esc：`posts=0`，已锁月份、状态不变；
  - 明确确认：`posts=1`，2026-07/2026-08 均变为 open。
- 后端：`tests/test_closing_range.py` 新增
  `test_reopen_only_unlocks_locked_months_inside_current_window`，验证部分已锁时只重开
  当前窗口内的锁定月份，另一月保持锁定，并清理对应快照。

### R2-03 · 关账后能改写主估值、追加有效性测试

修改：`accounting/server/service.py`

- `revalue()`：取得主估值和行情后，检查**原估值月份**和**行情日期月份**是否已关账；
  任一已锁即拒绝，在 UPDATE 前返回，原估值不变。同月、从已锁月到开放月、从开放月入已锁月均覆盖。
- `run_test()`：在插入测试前检查估值业务月份已关账则拒绝。
- `import_valuations()`：批量导入前检查所有估值日期月份；任一月已锁则整体拒绝，不落任何行。
- `adopt_valuation()`：检查当前主估值月份和目标估值月份；任一已锁则拒绝。
- `create_relation()` / `create_net_investment()` 的新增估值同样检查其业务期间已锁。
- 重开后，上述操作按原业务校验恢复可执行。

回归：`accounting/tests/test_period_write_guards.py`（5 项）

- 关账后重估、直接 run_test 均被拒绝；主估值金额/日期、测试数、凭证明细数均不变。
- 重开后同样操作可成功。
- 批量估值导入、采用外部估值在关账时被拒绝。
- 重估不能从已锁月移到开放月、从开放月移入已锁月，原估值保持不变。

### R2-04 · 同一期间审计包的 JSON 与 Word、Excel 明细不一致

修改：`accounting/server/service.py`、`accounting/server/disclosure_export.py`、
`accounting/server/app.py`

- 建立 `period_export_dataset()`：审计包 JSON、Word、Excel 共用**同一期间关系集合**，
  该集合来自主估值日落在范围内的关系。
- `_disclosure()` 的 D-02/D-03/D-04、D-05/D-06/D-07 金额从该集合重算，来源字段列出本期关系编号
  （无本期关系时为零和“本期无主估值关系”）。不再沿用模板里全量关系金额。
- `disclosure_export.xlsx()/docx()` 改为读取 `period_export_dataset()`，并接受 user 以保持
  同一主体范围；`audit_zip()` 和 HTTP 导出传递 user。
- 关账成功时在 `app_meta` 保存该期间审计包的快照（key `periodAuditSnapshot:<start>:<end>`）；
  之后 `audit_package()`、`disclosure_export`、审计包 ZIP 优先读这份快照。后续修改开放月份
  不改变已闭期间明细和金额；重开时删除相交快照。
- 页面披露包的数据同样读取该快照（未关账时按期间关系动态计算）。
- 本期无估值关系时，本期关系清单、Word/Excel 关系行、储备滚动、D-05 金额均为空/0，
  不再把以前期间明细标为本期。

回归：`accounting/tests/test_period_export_consistency.py`（3 项）

- 7 月 1 日至 8 月 31 日：JSON 关系、Word 关系行、Excel 关系行一致，D-05 金额与本期关系取数一致，
  储备滚动只含本期关系行。
- 8 月 20 日至 31 日、9 月 1 日至 30 日：无当前关系时 JSON/Word/Excel 关系明细为空，D-05=0。
- 关账后切换到 9 月修改开放月份，再回到 7–8 月：JSON、Word、Excel 的关系清单、D-05 和
  packageHash 与关账时一致。

另：在湖南裕能仿真副本复核到 D-05 为 `396,034.70`，Excel 储备月份为 2026-07、2026-08；
8/20–8/31 与 9 月均为 0 条本期关系、D-05=0、来源为“本期无主估值关系”。

### R2-05 · 页面选完行情文件没有反应

修改：`accounting/prototype/app.js`、`accounting/server/service.py`、`accounting/server/app.py`

- 文件 change 处理中新增 `market-snapshot-file` 分支，在 CSV 导入的 `return` 之前处理：
  - FileReader 读取并 JSON.parse；
  - `confirm` 提示「导入将替换当前任务的全部行情快照」；
  - 确认后只发一次 `POST /api/market/snapshot`，成功后刷新来源、日期和条数；
  - 解析/服务端拒绝时提示并保留旧快照；
  - 处理完清空 `input.value`，同一文件可再次选择。
- `market_meta()` 增加当前报价条数 `count`；数据质量页显示来源、日期、条数。
- `import_market_snapshot()` 写入包裹在事务中，校验或写入失败回滚，保留旧行情；
  继续沿用日期必须位于当前报告区间、来源必填、按 kind/key 幂等替换的规则。

验证：

- Playwright（隔离任务账簿副本，14/14 通过）：
  - 合法文件确认仅 1 个 POST，来源 `qa-fixture`、日期 `2026-08-12`、1 条，刷新后仍在；
  - 无效 JSON 不发 POST，旧快照保留；
  - 日期越界、缺少来源被服务端拒绝，旧快照保留；
  - 再次选择同一文件可再次提交；取消选择不发请求。
- 后端：`tests/test_market_isolation.py` 检查 `count` 来源日期与重复导入幂等。

### 附录建议的初始化顺序

修改：`workbench/ledger.py`

- 在调用 `db.init(working, demo=False)` 之前，先在副本上调用 `ensure_reporting_period`
  确定任务期间；随后 `db.init` 的披露模板只会补目标期间。
- 已有 `periodStart/periodEnd` 的账簿不会被覆盖，旧数据保留。
- 用新副本复核：初始化后披露项目只有 `2026-08` 9 条，不再出现运行当月 9 条。

## 回归与验证

| 检查 | 结果 |
| --- | --- |
| `python3 -m unittest discover -s tests` | `414 tests, OK (skipped=1)`；跳过项为真实 PostgreSQL |
| `python3 scripts/haa_acceptance.py` | `9/9 项通过` |
| `node scripts/ui_smoke.mjs --book ...` | `29/29 项通过` |
| 第二轮浏览器专项（Playwright 临时脚本，独立副本） | `14/14 项通过` |
| `python -m workbench.check` | `OK`，3 runs verified |
| R2-04 三期间验证 | 全量期间 2 条、D-05 396,034.70；截取/9 月 0 条、D-05=0 |

## 剩余限制

- 测试使用独立 SQLite、模拟总账和离线仿真数据；未连接生产数据库、真实总账或付费模型。
- 本轮没有重跑 Edge、完整 V3 宿主之外的其它浏览器；浏览器验证用本机 Playwright/Chromium。
- `market_data` 仍是按 kind/key 保存的单一当前快照；跨估值日保存多份历史行情未在本轮改变。
- 行情导入后的页面条数来自当前快照的行数；若后续增加多日期快照模型，需要同步调整 `count` 的含义。
