# 套期会计 Agent（D）交付包

**用途：** 交给基座/编排器同学，把 HedgeAccounting Agent 接进四个 Agent 的大 Agent。  
**版本：** 2026-12-06  
**角色：** A=RiskCase，B=Derivative，C=DerivReport，D=本包（HedgeAccounting），基座=Orchestrator。

---

## 一、这个包是什么

D 是最下游的套期会计 Agent：

```text
A 敞口分析
  → B 产品与合约
  → C 研究报告（可选）
  → D 套期会计
```

D 负责：

- 建套期关系
- 校验主体、数量、合约、估值
- 有效性测试
- 计量与凭证
- 储备结转
- 披露与审计

D 不负责：

- 重做敞口分析
- 重新选产品
- 写研究报告
- 自动审批

---

## 二、包内结构

```text
hedge-accounting-agent-base/
├── README_集成.md          # 本文件
├── README_FIND.md          # 运行环境、部署、示例输入
├── start.sh / start.bat
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── server/                 # HTTP API、业务层、数据库
│   └── upstream/           # B 2.0 适配器
├── engine/                 # 规则、计量、分录内核
├── db/                     # SQLite / PostgreSQL schema
├── prototype/              # 前端页面
├── examples/               # 示例数据与导入模板
├── tests/                  # 287 条回归测试
├── scripts/                # 数据集导入、工具
├── tools/                  # 构建工具
├── cases/                  # 计算内核案例
├── docs/                   # 集成说明、运维、数据接入、验收证据
└── MANIFEST.sha256         # 文件哈希清单
```

---

## 三、最快启动

### SQLite

```bash
chmod +x start.sh
./start.sh
```

打开：

```text
http://127.0.0.1:8787/
```

账号：

```text
admin / demo1234
```

### PostgreSQL

```bash
python3 -m pip install "psycopg[binary]"

export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa'
export HAA_HOST=0.0.0.0
./start.sh
```

### Docker

```bash
docker compose up -d --build
```

---

## 四、基座怎么调 D

### 推荐接口

```text
POST /api/v1/hedge-accounting/import
GET  /api/v1/hedge-accounting/tasks/{taskId}
GET  /api/v1/hedge-accounting/relations/{relationId}
POST /api/v1/hedge-accounting/relations/{relationId}/actions
```

### 当前已实现接口

```text
POST /api/bundles/import
GET  /api/bootstrap
GET  /api/relations
POST /api/relations/{id}/approve
POST /api/relations/{id}/test
POST /api/relations/{id}/entries
POST /api/relations/{id}/entries/review
GET  /api/closing
POST /api/closing/close
```

当前 `POST /api/bundles/import` 返回：

```json
{
  "batchId": "...",
  "status": "READY_FOR_REVIEW",
  "relations": [
    {
      "relationId": "H-...",
      "exposureId": "...",
      "instrumentRef": "..."
    }
  ],
  "gaps": []
}
```

基座需要在包装层把 `relations[].relationId` 映射成统一的 `relationIds`。

### 输入 payload

```json
{
  "taskId": "TASK-001",
  "case": { ...A 的 CaseAnalysisBundle... },
  "derivatives": { ...B 的 DerivativesBundle... },
  "report": { ...C 的 DerivReportResult，可选... }
}
```

A/B 必须满足：

- `A.bundle_id = B.case_bundle_id`
- `A.task_id = B.task_id`
- `A.company_id = B.company_id`
- `A.generation_id = B.generation_id`
- `A.as_of = B.as_of`

D 已加校验，不一致会拒绝。

---

## 五、B 2.0 适配器

当前 B 的包是 `DerivativesBundle` 2.0，D 提供适配器：

```text
server/upstream/adapter_b_v2.py
```

关键口径：

| B | D |
| --- | --- |
| `designated_quantity` | 套保数量，本例 40 |
| `available_for_designation` | 只作上限，本例 60 |
| `lots × multiplier` | 工具数量，本例 40 |
| `contract_terms.notional` | 名义金额，本例 4,000,000 |
| `contract_terms` | 挂到 proposal |
| `FUTURE` | `futures` |
| `CASH_FLOW_HEDGE` | `cash_flow` |
| `COMMODITY` | `commodity` |
| `FORECAST_TRANSACTION` | `forecast` |

**不要用 `notional` 当数量，也不要用 60 当实际指定量。**

---

## 六、当前已知状态

| 项 | 状态 |
| --- | --- |
| B 2.0 适配器 | 已完成，测试通过 |
| B 旧包 | 2030 合成包，仅用于适配器测试 |
| A 权威首包 | 2026-06-22，湖南裕能，碳酸锂 |
| A+B 真实导入 | **暂不跑**：B 的 `as_of`、`risk_path_id`、商品与 A 不一致 |
| C 报告 | 可选，不阻塞 |
| PostgreSQL | 已支持 |
| Docker Compose | 已实测 |
| 测试 | 287 条通过，1 条跳过 |

**重要：** 当前 `examples/case-a-v2-synthetic.json` + `examples/upstream-b-v2-synthetic.json` 是 2030 合成联调包，不是真实 A+B。真实 A+B 要等 B 对齐 A。

---

## 七、人工环节

D 不允许全自动记账。

| 动作 | 角色 |
| --- | --- |
| 审批关系 | 复核 |
| 运行测试 | 会计 |
| 生成凭证 | 会计 |
| 复核凭证 | 复核 |
| 上传签字文档 | 会计 |
| 关账 | 复核 |

基座只能传“谁在操作”，不能替人审批。

---

## 八、安全与配置

- `.env` 不在包内，请复制 `.env.example`
- 默认演示密码 `demo1234`，正式环境必须修改
- 演示数据是虚构的，不能当真实业务数据
- PostgreSQL 生产环境需独立库、备份、权限
- 不要把 5432 数据库端口直接暴露到公网
- 审计需要真实操作人，不能全部记成服务账号

---

## 九、验证

```bash
python3 -m unittest discover -s tests
```

当前：

```text
Ran 287 tests
OK (skipped=1)
```

适配器专项：

```bash
python3 -m unittest tests.test_adapter_b_v2
```

---

## 十、文档

- `docs/套期会计Agent集成说明.md`：给基座 AI 的完整接入说明
- `docs/运维手册.md`：部署、备份、故障处理
- `docs/数据接入指南.md`：CSV/上游包接入
- `docs/验收证据-pg/readiness.md`：PostgreSQL 验收证据
- `server/upstream/README.md`：B 2.0 适配器说明

---

## 十一、基座接入检查

- [ ] 知道 D 是 HedgeAccounting，不是基座
- [ ] 拿到 A 的 `CaseAnalysisBundle`
- [ ] 拿到 B 的 `DerivativesBundle`
- [ ] A/B 的 `task_id`、`company_id`、`generation_id`、`as_of` 一致
- [ ] `A.bundle_id = B.case_bundle_id`
- [ ] B 的 `designated_quantity` 有值
- [ ] B 的 `branch_status = QUANTIFIED`
- [ ] B 的 `model_runs` 是 `CHECKED`
- [ ] 没有把 C 报告当数量/估值来源
- [ ] 前端只调 Orchestrator
- [ ] 审批/测试/凭证/复核有人工 actor
