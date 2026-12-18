# 可替换数据集（DEMO-2026-12）

这是一套“假数据”，但结构和真实上游包完全一致。真实数据到了，只换目录，不换导入器。

## 一、目录

```
examples/demo-dataset/
├── manifest.json
└── cases/
    ├── TASK-DEMO-001/
    │   ├── case.json
    │   ├── derivatives.json
    │   └── report.json
    ├── TASK-DEMO-002/
    └── TASK-DEMO-003/
```

`manifest.json`：

```json
{
  "dataset_id": "DEMO-2026-12",
  "version": "1.0",
  "source": "SYNTHETIC",
  "as_of": "2026-12-31",
  "cases": [
    {"taskId": "TASK-DEMO-001", "dir": "cases/TASK-DEMO-001"}
  ]
}
```

## 二、三个虚构案例

| 案例 | 主体 | 商品/风险 | 类型 | 可指定数量 |
| --- | --- | --- | --- | ---: |
| TASK-DEMO-001 | 合成电缆厂 | 电解铜，期货 | 现金流量套期 | 40 吨 |
| TASK-DEMO-002 | 合成外贸公司 | 美元，远期结汇 | 现金流量套期 | 1,000,000 USD |
| TASK-DEMO-003 | 合成化工公司 | 甲醇，期货 | 公允价值套期 | 250 吨 |

每个案例都带：

- `CaseAnalysisBundle`
- `DerivativesBundle`
- `DerivReportResult`
- 合约条款
- 模型估值结果
- 数量勾稽

## 三、导入

### 只校验，不写库

```bash
python3 scripts/load_dataset.py --dry-run
```

### 导入到 SQLite 演示库

```bash
python3 scripts/load_dataset.py --db server/demo.db --complete
```

### 导入到 PostgreSQL

```bash
export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa_demo'
python3 scripts/load_dataset.py --complete
```

`--complete` 是演示模式：自动审批、跑测试、生成凭证、复核。

**生产环境不要加 `--complete`。**

### 导入结果

- 3 条生效套期关系
- 3 个敞口、3 个合约
- 3 条估值
- 3 份测试
- 3 组凭证
- 9 条原始包存档
- `app_meta.dataset` 记录数据集编号

## 四、真实数据怎么替换

### 第 1 步：准备生产库

```bash
export HAA_DATABASE_URL='postgresql://haa:haa@生产库:5432/haa_prod'
```

不要和演示库共用。

### 第 2 步：准备真实 manifest

```json
{
  "dataset_id": "PROD-2026-12",
  "version": "1.0",
  "source": "UPSTREAM",
  "as_of": "2026-12-31",
  "cases": [
    {"taskId": "TASK-REAL-001", "dir": "cases/TASK-REAL-001"}
  ]
}
```

目录结构不变：

```
cases/TASK-REAL-001/
  case.json
  derivatives.json
  report.json
```

### 第 3 步：导入但不自动完成

```bash
python3 scripts/load_dataset.py \
  --manifest /path/to/real/manifest.json
```

结果：

- 生成待复核关系
- 不自动审批
- 不自动生成凭证

### 第 4 步：人工流程

```
复核审批 → 运行测试 → 生成凭证 → 复核凭证 → 上传文档 → 关账
```

## 五、原始包存档

导入时会把每个包写进 `upstream_bundle`：

| 字段 | 内容 |
| --- | --- |
| `bundle_type` | case / derivatives / report |
| `bundle_id` | 上游包编号 |
| `task_id` | 任务编号 |
| `generation_id` | 代次 |
| `payload_json` | 原始 JSON |
| `payload_hash` | 内容哈希 |
| `status` | imported / rejected |

用途：

- 真实数据到了可以对比
- 出问题可以重放
- 审计能查“当时收到的到底是什么”

## 六、替换时必须满足

1. `case.outcome = SUCCESS`
2. `case.identity_status = CONFIRMED`
3. `derivatives.case_bundle_id = case.bundle_id`
4. `derivatives.generation_id = case.generation_id`
5. `report.case_bundle_id = case.bundle_id`
6. `report.derivatives_bundle_id = derivatives.bundle_id`
7. `locked + open = quantity`
8. `open - hedge_existing = 可指定数量`
9. `unreconciled_quantity = 0`
10. `branch_status = QUANTIFIED`
11. `contract_terms` 完整
12. `model_runs` 有 `CHECKED` 和 `instrument_fv/hedged_pv`

任何一条不满足，导入会拒绝或记缺口。

## 七、注意事项

- 演示库和生产库必须分开
- 生产不要用 `--complete`
- 不要手工改数据库
- 真实包字段变了，先改契约，再改 dataset
- 同一 `bundle_id` 重复导入会更新原始包存档，但业务表会因敞口/合约重复而拒绝
- 重新导入前先备份或用新库

## 八、重新生成演示数据

```bash
python3 scripts/build_demo_dataset.py
```

生成结果可重复，ID 稳定。
