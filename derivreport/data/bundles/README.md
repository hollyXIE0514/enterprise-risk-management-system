# 上游数据包契约（多 Agent 交接标准）

本目录是 Derivative Agent 与 RiskCase Agent 向下游报告 Agent 交付数据的**唯一入口**。
一个数据集 = 一个目录，目录名即 `dataset_id`，只读、冻结、可哈希。

## 1. 目录命名

```text
data/bundles/inbox/<DATASET_ID>/
```

`DATASET_ID` 格式：

```text
DS-{估值日 YYYYMMDD}-{企业简称大写}-{品种代码}-v{版本号}
```

示例：`DS-20260622-YUNENG-LC-v1`

- 一个版本一个目录，禁止原地覆盖；内容变更即 `v+1`；
- 目录内文件只读，接收方不得修改；
- 同一 `DATASET_ID` 不得重复投递，重复投递以 `manifest.json` 的哈希为准判重。

## 2. 目录内容（固定四个文件名）

| 文件 | 提供方 | 内容 |
|---|---|---|
| `case_bundle.json` | RiskCase Agent | 企业画像、财务与运营事实、需求分层、敞口、案例库、证据注册表、缺口 |
| `derivative_bundle.json` | Derivative Agent | 市场快照、价格序列、合约条款、定价模型运行、情景、决策与设计依据 |
| `report_meta.json` | 双方约定 | 任务/报告元数据、数据覆盖率、时点口径 |
| `manifest.json` | 融合层 | 数据集标识、来源、哈希、版本 |

文件名固定，不再带任务前缀；任务号只出现在文件内部的 `meta.task_id`。

## 3. manifest.json 必填字段

```json
{
  "dataset_id": "DS-20260622-YUNENG-LC-v1",
  "contract_version": "3.0+merge1",
  "created_at": "2026-12-02T23:10:00+08:00",
  "sources": [
    {"role": "PRIMARY", "name": "计算结果.json", "version": "2.3",
     "sha256": "...", "input_hash": "...", "as_of": "2026-06-22"}
  ],
  "producer": {"riskcase": "...", "derivative": "..."},
  "files": {
    "case_bundle.json": {"sha256": "...", "bytes": 34730},
    "derivative_bundle.json": {"sha256": "...", "bytes": 44012},
    "report_meta.json": {"sha256": "...", "bytes": 1679}
  }
}
```

## 4. 两包字段归属（单一真相）

| 数据 | 提供方 | 说明 |
|---|---|---|
| 市场快照、价格序列、波动率、利率、报价、合约条款、Greeks、决策 | Derivative | 以 `计算结果.json` 为准 |
| 企业画像、财务事实、案例库、证据、需求分层 | RiskCase | `计算结果.json` 没有的字段 |
| 敞口与覆盖率 | 本数据集 | 采用试点口径，分母为试点外部采购量 |
| 派生字段（权利金、盈亏平衡、最大损失、情景现金流） | 下游重算 | 不得沿用旧值 |

规则：

1. 同一字段只能有一个提供方，另一方只能引用，不得重复定义；
2. 下游只读，不修改、不补数；缺字段写入 `data_gaps`；
3. 数值必须带 `value/unit/display_unit/display_precision/source_type/source_ref`；
4. 时点必须一致：`as_of` 相同的字段才能互相勾稽。

## 5. 交接流程

```text
上游生成 → 写入 inbox/<DATASET_ID>/ → 计算 manifest → 通知下游
        → 下游校验哈希与版本 → 通过则入库/渲染，失败则回执失败原因
```

- **校验失败**：返回 `validation_receipt.json`（含失败规则与缺失字段），不进入生成；
- **校验通过**：下游只读消费，报告中的数字必须可回溯到本目录文件；
- **禁止**：上游覆盖已投递目录、下游回写数据包、用旧包替换新包。

## 6. 当前数据集

| dataset_id | 时点 | 说明 |
|---|---|---|
| `DS-20260622-YUNENG-LC-v1` | 2026-06-22 | 计算结果.json（Derivative）+ 仿真补缺（RiskCase），试点 100 吨/对冲 22 吨/覆盖率 22% |

历史样例与回归夹具已移至 `tests/fixtures/`，不再作为交付数据。

## 7. 部署与迁移清单

迁移到新服务器时按此核对，缺一项都可能跑不通：

| # | 项 | 要求 |
|---|---|---|
| 1 | 数据集 | 只挂载/拷贝 `data/bundles/`；运行时镜像不含 `tests/`、`data/reverse`、`data/golden`、本地 `*.db` 与日志 |
| 2 | 路径 | 进程工作目录必须是仓库根（`/app`），数据集路径为相对路径 `data/bundles/inbox/<DATASET_ID>/` |
| 3 | 服务发现 | 代码不再写死 `DATASET_ID`：`deriv_report/datasets.py` 取 inbox 中最新合法数据集 |
| 4 | 字体 | 镜像基于 Linux，必须安装 `fonts-noto-cjk`；主题字体栈已含 `Noto Sans CJK SC` 兜底 |
| 5 | Redis | 必须是带 RedisJSON 的 redis-stack（LangGraph checkpoint 依赖 `JSON.SET`） |
| 6 | MongoDB | 必须是单节点副本集 `rs0`（事务与变更流） |
| 7 | 环境变量 | `MONGO_URL`、`REDIS_URL`、`DEEPSEEK_API_KEY`、`JWT_SECRET`（默认值仅供开发） |
| 8 | Typst | 镜像内固定 0.15.1，须与 `deriv_report/config.py` 的 `TYPST_VERSION` 一致 |

验收顺序：`/api/bundles` 返回最新数据集 → 提交一个任务 → N0 通过 → 草稿出图 → 审核台可见。

