# B（Derivative）交付回执 · 2026-12-14

DEF-B4：完成（快照文件 + MANIFEST，日收盘采用既有合成观察价代理）  
DEF-B5：完成（重出产物 + MANIFEST）  
签署人 / 日期：B（Derivative）/ 2026-12-14

## 文件与使用范围

- 报告侧按快照编号读取 `market-snapshot_SYN_HEDGE_ACCOUNTING_MARKET_END_V1.json`，仅供 S08 / S09 独立仿真。S10 的期货敏感度取下述第二条 ModelRun。
- 基座与会计侧使用 `DerivativesBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002_all-products.json`，与总单所附原始 A 包配对。会计从唯一 QUANTIFIED 方案的 `model_run_id` 找到盯市记录。第二条记录仅供敏感度分析。
- 两份文件均为 SYNTHETIC_TEST_ONLY。二者的观察日期与快照编号不同，禁止按价格相同合并。若报告端只支持从 gen-002 的 ModelRun 自动读取同编号快照，需要单独设置仿真快照入口。不能用 2030 年行情回填 2025 年估值。

## DEF-B4 · 合成快照

按 `hedge_accounting_fixture.json` 的 `measurement.market_snapshot_id` 定位 `SYN_HEDGE_ACCOUNTING_MARKET_END_V1`，计量日 2030-06-30。工具期末价和采购计量基准各为 110,000 元/吨。条款 SYN_NEW_FUTURE_001 指向合成标的 SYN_FUTURE_001，交割月 2030-07。缺少独立现货、LC 主力代码、同期隐含波动率和无风险利率，相关字段保留 null。折现因子直接取夹具，未据此反推利率。

`price_series[].date/close` 取《单企业业务基线》UP 压力情景首段，自 2030-01-02 至首个定盘日 2030-04-01，共 64 个合成工作日。日期按既有 16 时观察日程逐条核对，价格按原精度复制。该路径仅作合成日收盘代理，未接入真实行情，也未向计量日填充。报告须标明情景性质，不可用作实盘波动率估计。快照内 provenance 列出来源文件和 SHA-256。

## DEF-B5 · gen-002 全产品正例

沿用 2026-12-07 交付的 gen-002 正例，原文件 SHA-256 为 `7e0b437cbfdceffb5cf9366c3254fee213cb9b8f4fc1b2c36a8fd2b507ffdf24`。本次 A 包 SHA-256 为 `920558a4c67707ff4eb395d36d2677d2e08399dbc34a39c8c419e5d0b7c20b0e`，与原附件逐字节一致。保留 57 项方案、1 项量化、56 项停估，以及原输入哈希、代次和估值日期。按原规范以 UTF-8 键排序紧凑 JSON 重算包编号与内容哈希。

- 新包编号为 `DEF-B3-323d64c948aa7230396c35195c1989e6`，替代 `DEF-B3-7c2897eaa03eb07f67c1e5111d16a736`。请更新下游引用，避免复用旧包缓存。
- 盯市记录为 `DEF-B3-SYNTHETIC-FUTURE-MARKS-001`，校验状态 CHECKED。沿用 `DEF-B3-SYNTHETIC-MARKS-001` 和原始参数内的 2025-12-30、2025-12-31 两点合成行情。
- 按 `pricing_futures.py` 对多头重算，(110,000 − 100,000) × 40 吨 × 折现因子 1 = 400,000.00 CNY。将原 `variation_present_value` 等额映射至 `instrument_fv`。采购现金流套保按总单反号得到 `hedged_pv` 为 -400,000.00 CNY。三项均带 CNY 单位。两个正值表示同一笔盯市变动，禁止重复计入。
- S10 可引用 `DEF-B4-SYNTHETIC-FUTURE-GREEKS-001` 的 `results.delta` 和 `results.gamma`。对期末期货价作中央差分，步长 1 和 0.5 元/吨，得到多头 Delta 40 吨、Gamma 0 吨²/元。与线性解析导数一致。未提供其他希腊字母。

## 本地验收与下游复验

原总单和前次交付的清单已核对。更新版通过随单 v1 Schema、`check-def-b3.py` 五道门禁（ALL GATES PASS）、内容哈希及正负金额复算。错代次、把行情日期改成 2030 年的两个反例均被拦截。该脚本的第零关限定 kind 为 DerivativesBundle，独立快照按编号与日期、来源与分类、单位及空值、序列与原始逐点值、时点隔离另行核验。

解压后可用 `MANIFEST.sha256` 按文件原始字节验收。请报告侧回传 S08 / S09 / S10 实际渲染结果。请基座 D 重导新版并审批，回传有效性测试、凭证创建、凭证复核的完整回执，预期 HTTP 状态依次为 200、201、200。上述下游结果待对方实测。
