# B（Derivative）交付总单 —— 一次性列清全部待交付项

> 发件：D｜基座集成，2026-12-14。**本单合并并取代此前所有分散单据**（DEF-B1/B2/B3/B4/B5）。以本单为唯一交付依据。
> 状态基线：M1 契约已冻结；你的 **DEF-B3（两个 gen-002 配对产物）与 DEF-B1（服务壳）已交付并验收全绿**——本单只剩**两件小项**，合计约 0.2–0.3 人日。
> 编码纪律：交付包内文件名全 ASCII、禁 `__MACOSX`；必附 `MANIFEST.sha256`；**排除 `.env` 与一切凭据**（B2 纪律持续有效）。

---

## 交付项 1：DEF-B4 —— 行情快照文件（DerivReport DEF-C3 的前置）

**为什么**：v1 冻结信封只有 `market_snapshot_id` 引用、无快照对象；DerivReport 的 S08（价格建模）/S09（定价）章节需要真实数字输入。数据在你侧夹具里现成有，按 ID 导出即可。

**规格**：

```json
{
  "snapshot_id": "SYN_HEDGE_ACCOUNTING_MARKET_END_V1",
  "as_of": "2030-06-30",
  "classification": "SYNTHETIC_TEST_ONLY",
  "spot": { "value": <你夹具现值>, "unit": "CNY/吨" },
  "futures": [{ "contract": "LC-<主力>", "price": <值>, "unit": "CNY/吨" }],
  "implied_volatility": { "value": <值或 null>, "unit": "vol" },
  "risk_free_rate": { "value": <值或 null>, "unit": "%" },
  "price_series": [ /* ≥21 个日收盘点，源自你夹具现成行情 */ ],
  "provenance": { "source_type": "SYNTHETIC_TEST_ONLY", "reference_id": "<夹具文件名>" }
}
```

- 文件名：`market-snapshot_SYN_HEDGE_ACCOUNTING_MARKET_END_V1.json`
- 数据**全部取自你现有夹具**（`仿真数据/` 与输入快照），不新造；取不到的字段置 `null` 并在文件内注 `data_note`
- **可选加分项**：若夹具能算 Greeks，附一个 Greeks ModelRun（则报告第 10 章出正文）；不出则报告第 10 章允许 GAP（owner=Derivative，已裁定）

**验收**：DerivReport 按 `snapshot_id` 读取成功，S08/S09 出正文章节。

---

## 交付项 2：DEF-B5 —— QUANTIFIED ModelRun 补 `instrument_fv` / `hedged_pv` 命名字段

**为什么**：真实配对已导入会计并通过审批，但有效性测试/凭证被 fail-closed 正确拒绝——会计要求 `model_runs[].results` 含这两个命名键，现产物只有 `variation_present_value`。

**规格**：重出 gen-002 全产品正例产物，QUANTIFIED 分支挂载的 ModelRun `results` 改为：

```json
"results": {
  "instrument_fv": { "value": 400000.0, "unit": "CNY" },
  "hedged_pv":     { "value": -400000.0, "unit": "CNY" },
  "variation_present_value": { "value": 400000.0, "unit": "CNY" }
}
```

- `instrument_fv` = 工具现值（你的盯市现值可直接映射）；`hedged_pv` = 被套期项目现值变动（现金流套保下取反）；推导规则写进产物说明或 `data_note`
- 保留 `variation_present_value` 原键（向后兼容）
- 同时保留 `validation_status: "CHECKED"`

**验收**：重出产物后 **D 侧代跑**：会计重导 → 审批 → 有效性测试 200 → 凭证 201 → 凭证复核 200，输出全文回执给你。

---

## 交付形式

单一 zip：`DerivativesBundle_…_all-products.json`（更新版）+ `market-snapshot_….json` + `MANIFEST.sha256` + 一段生成说明。两个文件都要过基座五道门禁（可用此前交付的 `contract-check/check-def-b3.py` 对 A 包自检：`A-bundle-reference.json` 不变）。

## 回执格式

```text
DEF-B4：完成（快照文件 + MANIFEST）/ 预计日期
DEF-B5：完成（重出产物 + MANIFEST）/ 预计日期
签署人 / 日期
```

## 一句话

**快照文件 + 两个估值命名键——0.2–0.3 人日两件小活，交付即 B 侧清零；DerivReport 段与全链贯通只等 C。**
