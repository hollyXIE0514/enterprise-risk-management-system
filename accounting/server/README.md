# 接口与存储

P2 的第二层：PostgreSQL 正式存储、SQLite 本地演示、HTTP 接口、登录与审批。

## 启动

```bash
cd hedge-accounting-agent

# 首次启动：默认宁波海辰虚构场景
./start.sh

# 切回六条关系的完整演示数据
./start.sh --demo

# 重置当前场景
./start.sh --reset

# PostgreSQL 正式部署
export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa'
./start.sh
```

打开 <http://127.0.0.1:8787/>，先登录，再进入原型。右上角显示“独立运行”或“联网运行”。

## 演示账号

密码均为 `demo1234`。

| 用户名 | 姓名 | 角色 | 能做什么 |
| --- | --- | --- | --- |
| `chenke` | 陈可 | 会计 | 新建关系、运行测试、查看 |
| `wangmin` | 王敏 | 复核 | 审批通过或驳回、查看 |
| `auditor` | 审计 | 只读 | 只读 |
| `admin` | 管理员 | 管理员 | 全部 |

## 接口

除 `/api/health` 和 `/api/login` 外，都需要 `Authorization: Bearer <token>`。

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/health` | 公开 | 健康检查，返回报告期 |
| POST | `/api/login` | 公开 | 登录，返回 token 与用户 |
| POST | `/api/logout` | 登录 | 注销当前 token |
| GET | `/api/me` | 登录 | 当前用户 |
| GET | `/api/bootstrap` | 登录 | 关系、敞口、预警、披露、日志、趋势、当前用户 |
| GET | `/api/relations` | 登录 | 关系列表 |
| GET | `/api/relations/{id}` | 登录 | 单个关系，含估值、测试、分录 |
| GET | `/api/relations/{id}/report` | 登录 | 完整报告：校验、有效性、计量、分录、勾稽 |
| GET | `/api/relations/{id}/entries` | 登录 | 当前版本凭证 |
| GET | `/api/relations/{id}/amortization` | 登录 | 摊销计划 |
| POST | `/api/relations/{id}/amortization` | 会计、管理员 | 建立摊销计划 |
| POST | `/api/relations/{id}/entries` | 会计、管理员 | 生成凭证草稿，重算自动升版本 |
| POST | `/api/relations/{id}/entries/review` | 复核、管理员 | 复核当前草稿 |
| GET | `/api/relations/{id}/entries/export` | 登录 | 导出该关系凭证 CSV |
| GET | `/api/exports/entries?period=YYYY-MM` | 登录 | 按期间导出全部凭证 CSV |
| POST | `/api/relations` | 会计、管理员 | 新建关系，落为待复核 |
| POST | `/api/bundles/import` | 会计、管理员 | 导入上游三个数据包，生成待复核关系 |
| POST | `/api/bundles/export` | 登录 | 导出 HedgeAccountingBundle |
| GET | `/api/bundles/sample` | 登录 | 下载合成上游包示例 |
| POST | `/api/relations/net-investment` | 会计、管理员 | 新建境外净投资套期 |
| POST | `/api/relations/{id}/dispose` | 复核、管理员 | 处置境外经营，按比例转出储备 |
| POST | `/api/relations/{id}/test` | 会计、管理员 | 运行有效性测试并落库 |
| POST | `/api/relations/{id}/approve` | 复核、管理员 | `{"decision":"approved"}` 或 `rejected` |
| GET | `/api/market` | 登录 | 当前市场数据 |
| POST | `/api/market/refresh` | 会计、管理员 | 从行情源拉取并落库 |
| POST | `/api/relations/{id}/revalue` | 会计、管理员 | 按市场数据重估并落库 |
| GET | `/api/relations/{id}/memo` | 登录 | 生成并校验指定备忘录 |
| GET | `/api/relations/{id}/memo.docx` | 登录 | 导出 Word 版备忘录 |
| GET | `/api/relations/{id}/reserve.csv` | 登录 | 导出储备台账 CSV |
| GET | `/api/relations/{id}` | 登录 | 关系详情，含历史记忆 |
| GET | `/api/relations/{id}` | 登录 | 关系详情，含异常诊断 |
| GET | `/api/rule-packs` | 登录 | 准则包清单与绑定数量 |
| GET | `/api/metrics` | 登录 | 运行指标与业务计数 |
| GET | `/api/audit/verify` | 登录 | 校验审计日志哈希链 |
| GET | `/api/inbox` | 登录 | 按角色返回待办 |
| POST | `/api/evaluation/run` | 登录 | 跑 30 道工具评测 |
| POST | `/api/tasks/month-end` | 会计、管理员 | 运行月末关账任务 |
| POST | `/api/imports/preview` | 会计、管理员 | 导入前预览，不写库 |
| GET | `/api/imports` | 登录 | 导入批次清单 |
| POST | `/api/imports/{id}/rollback` | 会计、管理员 | 撤销导入批次 |
| GET | `/api/attachments?objectType=relation&objectId=...` | 登录 | 附件清单 |
| POST | `/api/attachments` | 会计、管理员 | 上传附件（base64，≤5 MB） |
| GET | `/api/attachments/{id}` | 登录 | 下载附件 |
| GET | `/api/users` | 管理员 | 用户清单 |
| POST | `/api/users` | 管理员 | 新增用户并分配角色和数据范围 |
| POST | `/api/users/{id}/password` | 管理员 | 重置密码，旧会话失效 |
| POST | `/api/users/{id}/active` | 管理员 | 启用或停用用户 |
| POST | `/api/users/{id}/entities` | 管理员 | 设置可访问主体 |
| GET | `/api/entities` | 管理员 | 主体清单 |
| POST | `/api/entities` | 管理员 | 新增会计主体 |
| GET | `/api/tools` | 登录 | 工具清单与 schema |
| POST | `/api/tools/{name}` | 按工具权限 | 执行工具，返回结构化结果 |
| GET | `/api/net-exposures` | 登录 | 外汇净敞口归集 |
| GET | `/api/data-quality` | 登录 | 数据质量报告 |
| GET | `/api/data-quality/export` | 登录 | 导出质量报告 JSON |
| GET | `/api/valuations/template` | 登录 | 下载估值导入模板 |
| GET | `/api/valuations/reconcile?period=YYYY-MM` | 登录 | 估值差异比对 |
| POST | `/api/valuations/import` | 会计、管理员 | 导入外部估值 |
| POST | `/api/relations/{id}/valuation/adopt` | 会计、管理员 | 采用外部估值为计量估值 |
| GET | `/api/instruments/template` | 登录 | 下载合约导入模板 |
| GET | `/api/instruments` | 登录 | 合约台账 |
| POST | `/api/instruments/import` | 会计、管理员 | 批量导入合约 |
| GET | `/api/exposures/template` | 登录 | 下载敞口导入模板 |
| POST | `/api/exposures/import` | 会计、管理员 | 批量导入敞口 |
| GET | `/api/gl/template` | 登录 | 下载总账导入模板 |
| GET | `/api/gl/reconcile?period=YYYY-MM` | 登录 | 查看对账结果 |
| POST | `/api/gl/import` | 会计、管理员 | 导入总账 CSV 并自动对账 |
| GET | `/api/closing` | 登录 | 期末关账清单 |
| POST | `/api/closing/close` | 复核、管理员 | 执行关账 |
| POST | `/api/relations/{id}/document/review` | 复核、管理员 | 复核指定备忘录 |
| POST | `/api/relations/{id}/edit` | 会计、管理员 | 修改数量、金额、对手方、到期日 |
| POST | `/api/relations/{id}/rebalance` | 复核、管理员 | 再平衡，调工具或调项目 |
| POST | `/api/relations/{id}/terminate` | 复核、管理员 | 终止套期并处理储备 |
| GET | `/api/audit` | 登录 | 审计日志 |

示例：

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8787/api/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"chenke","password":"demo1234"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

curl -s http://127.0.0.1:8787/api/relations/H-2026-031/report \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

## 科目映射

分录科目不再写死在代码里，统一读 `server/account_mapping.json`：

```json
{
  "derivative": { "code": "1101.01", "name": "衍生金融资产" },
  "oci_cash_flow": { "code": "4001.02", "name": "其他综合收益—现金流量套期" }
}
```

八个角色固定：衍生工具、现金流量套期储备、套期成本、外币折算差额、无效部分、公允价值变动、存货、储备结转。编码可以留空，按客户科目表填写；改完刷新页面即生效，不用重启。

## 行情源

`server/market_feed.py` 按配置顺序拉取外汇即期价：

| 顺序 | 来源 | 说明 |
| --- | --- | --- |
| 1 | CFETS 人民币汇率中间价 | 中国外汇交易中心，境内官方口径，USD/CNY 与 EUR/CNY |
| 2 | open.er-api.com | 兜底源，按 USD 交叉换算 EUR/CNY |

远期价 = 即期 + 配置的掉期点；商品价格和利率曲线暂时来自 `market_config.json`，因为免费稳定的境内源不好找。

```bash
# 只打印，不落库
python3 -m server.market_feed --dry-run

# 拉取并写入数据库
python3 -m server.market_feed --db server/haa.db
```

页面上点“刷新行情”走的是 `POST /api/market/refresh`。刷新只改市场数据，不会自动改估值；要点“按市场数据重估”才会重算。

仓库里的种子数据是 2026-12-31 的校准快照，点刷新后会切到当天真实中间价，估值数字会明显变化，这是预期行为。

## 凭证

生成后写入 `journal_entry` 与 `journal_line`，状态为草稿：

- 同一关系、同一期间、同一凭证类型，重算时先作废旧版本，再写入新版本
- 旧版本保留，状态改为 `superseded`，审计可追溯
- 已复核或已过账的凭证不允许重算
- 待复核、已终止的关系不允许生成
- 科目名称与编码来自 `account_mapping.json`

## 凭证导出

导出为 UTF-8 带 BOM 的 CSV，Excel 直接打开不乱码。

字段：凭证号、日期、期间、摘要、关系编号、科目编码、科目名称、借方、贷方。

- 只导出已复核和已过账的凭证，草稿不导出
- 科目编码为空时照常导出，响应头 `X-Export-Warnings` 返回空编码行数
- 单关系导出走 `/api/relations/{id}/entries/export`，批量走 `/api/exports/entries?period=2026-12`

## 上游数据包接入

`POST /api/bundles/import` 接收 `{case, derivatives, report?}` 三个包，校验通过后自动生成敞口、合约和一条待复核的套期关系。

规则：

- 只接收 `outcome=SUCCESS`、`identity_status=CONFIRMED` 的包
- 两个包的 `generation_id` 必须一致，`case_bundle_id` 必须对上
- 可指定数量 = `open_quantity − hedge_existing`，锁价部分不计；有 `designated_quantity` 时取实际指定量
- `locked + open ≠ quantity` 或存在未解释差额时拒收
- 只有 `branch_status=QUANTIFIED` 且模型运行 `CHECKED` 才进入建关系
- 估值结果缺失时关系照建，缺口写入 `bundle_link.gaps_json`
- 生成的关系统一为待复核，不自动审批、不自动出凭证
- 同一 `task_id` 的 DerivativesBundle 内容哈希变化（新 generation 或内容更正）时，按 `exposure_id` 自动同步已有关系，不新建重复关系：数量、比率、日期、对手方、价格条款、估值模型和估值结果一起更新，关系版本加一并送回复核；返回 `status=UPDATED_FOR_REVIEW`
- 自动同步涉及已关账期间时拒绝且不改数据；已终止关系不自动重开；新增 exposure 不静默新建
- 原始包哈希不变时仍按 `ALREADY_IMPORTED` 幂等返回

`POST /api/bundles/export` 按关系导出会计包，带 `case_bundle_id`、`derivatives_bundle_id`、`report_bundle_id` 和缺口。

示例包：`examples/upstream-package.synthetic.json`，页面“套期关系”里可以直接导入。

## 多主体合并

`GET /api/consolidation` 按主体汇总关系数、生效关系、储备余额、无效部分和敞口金额。

- 关系列表支持按主体筛选
- 汇总只做加总，不做内部交易抵销
- 暂不做主体级权限隔离
- 主体合计与总计数一致

## 凭证回写总账

- 生成过账包时，把本期已复核、未过账的凭证汇总成一个批次
- 配置 `HAA_GL_ENDPOINT` 和 `HAA_GL_TOKEN` 时自动 POST 推送，成功即把凭证状态改为已过账
- 未配置接口时，批次状态为待确认，下载 CSV 导入总账后人工点确认
- 总账退回可标记失败，凭证保持已复核，可重新生成批次
- 同一凭证不会重复进入过账包

## 导入预览

四类 CSV 导入（敞口、合约、估值、总账）在写入前会先调 `/api/imports/preview`：

- 返回总行数、新增行数、更新行数、错误清单和样例
- 有错误时只显示错误，不提供“确认导入”
- 确认后才真正写库并生成批次
- 预览本身不写任何数据

## 导入批次与附件

- 敞口、合约、估值、总账每次导入都会生成批次号，记录新增、更新和导入前的行快照
- 数据质量页“导入批次”可以撤销，撤销后删除新增行、恢复被覆盖的行，批次状态变“已撤销”
- 同一批次不能重复撤销；撤销写审计日志
- 上游数据包导入也会生成批次，回滚时删除关系、敞口、合约、估值和链路记录
- 关系已有凭证或审批时禁止整批撤销，需先终止或人工处理
- 附件挂在套期关系上，支持 PDF、图片、Word、Excel，单个不超过 5 MB
- 附件按内容存数据库（SQLite BLOB / PostgreSQL BYTEA），带 SHA-256；正式部署建议换对象存储
- 文档分四类：指定备忘录、合同、估值单、其他
- 同一关系同一分类自动累加版本号，如 v1、v2
- 每个分类只能有一个“最终版”，标记后其他版本自动取消最终标记
- 关系详情“文档与轨迹”页可上传、下载、标记最终版
- 有最终版备忘录时，文档页优先展示签字版，系统生成的稿标为“系统草稿”
- 没有最终版备忘录时，页面提示“尚未上传签字版备忘录”

## 用户、主体与数据范围

管理员在“系统设置”页面维护用户和会计主体。

- 角色：会计、复核、审计、管理员
- 新用户密码至少 8 位；重置密码会让该用户所有会话失效
- 不能停用当前登录账号；至少保留一个启用的管理员
- 数据范围按主体勾选，不勾选表示全部主体
- 会计和复核只看到被分配主体的关系、敞口、净敞口、质量、合并、待办、预警、关账清单和估值比对；管理员和审计看全部
- 总账对账是集团口径，暂不按主体拆分

## 独立运行模式

`HAA_MODE` 控制运行模式，默认 `standalone`：

| 模式 | 行为 |
| --- | --- |
| `standalone` | 使用内置数据和本地行情快照；不接收上游数据包，不联网刷新行情 |
| `connected` | 允许导入上游数据包，允许联网刷新行情 |

独立模式下：

- `/api/health` 和 `/api/bootstrap` 返回 `mode`
- `POST /api/bundles/import` 返回 400，提示切换到“联网运行”
- `POST /api/market/refresh` 返回 400，使用本地快照
- 页面顶部显示“独立运行”，关系页隐藏“导入上游包”

这条边界保证系统断网也能完整演示，不依赖 A、B、C 三个上游智能体。

管理员可以在“系统设置 → 运行模式”里直接切换，切换后立即生效并持久化；也可以用 `HAA_MODE` 设置默认值。

## 部署

环境变量也可以用 `.env` 文件：

```bash
cp .env.example .env
# 编辑 HAA_MODE 等
./start.sh
```

`start.sh` 启动时会自动读取 `.env`。

环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `HAA_HOST` | `127.0.0.1` | 监听地址，容器里用 `0.0.0.0` |
| `HAA_PORT` | `8787` | 监听端口 |
| `HAA_DB` | `server/haa.db` | SQLite 路径，本地演示用 |
| `HAA_DATABASE_URL` | 空 | PostgreSQL DSN；设置后优先于 `HAA_DB` |

裸机启动：

```bash
HAA_HOST=0.0.0.0 HAA_PORT=8787 HAA_DB=/var/lib/haa/haa.db python3 -m server.app
```

PostgreSQL 正式部署：

```bash
export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa'
python3 -m pip install "psycopg[binary]"
python3 -m server.app --host 0.0.0.0 --port 8787 --full-seed
```

Docker Compose 一键启动应用和 PostgreSQL：

```bash
docker compose up -d --build
```

首次启动会自动建表并灌入完整演示数据；以后重启不会清空。

空库初始化（生产环境）：

```bash
HAA_ADMIN_PASSWORD='强密码' HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa' \
  python3 -m server.app --no-demo
```

只建表、管理员、占位主体和报告期，不灌演示数据。数据接入流程见 `docs/数据接入指南.md`。

导入前预检：

```bash
python3 scripts/check_data.py --db /var/lib/haa/haa-prod.db \
  --exposures exposures.csv --instruments instruments.csv \
  --valuations valuations.csv --gl gl.csv
```

容器：

```bash
docker build -t haa .
docker run -d -p 8787:8787 -v haa-data:/data haa
```

生产环境应在前面加反向代理做 HTTPS，反向代理负责证书和访问日志，应用本身不处理 TLS。

备份、恢复、升级和故障排查见 `docs/运维手册.md`。备份脚本：`scripts/backup.sh`，默认保留 7 天。

## 企业登录（SSO）

预留 OIDC 接口，本期未接真实身份提供方。

环境变量也可以用 `.env` 文件：

```bash
cp .env.example .env
# 编辑 HAA_MODE 等
./start.sh
```

`start.sh` 启动时会自动读取 `.env`。

环境变量：

| 变量 | 说明 |
| --- | --- |
| `HAA_OIDC_ISSUER` | 签发方地址 |
| `HAA_OIDC_CLIENT_ID` | 客户端 ID |
| `HAA_OIDC_REDIRECT_URI` | 回调地址 |

三个变量齐全时，`GET /api/sso/config` 返回 `enabled: true` 和授权入口，登录页显示“企业登录”按钮；缺任意一个则隐藏。

`POST /api/sso/callback` 目前明确返回“已预留，尚未接入”，不创建会话。本地账号始终保留，作为回退。

## 准则版本化

`GET /api/rule-packs` 返回准则包，当前只有 `CAS24-2017`（CAS 24（2017）套期会计）。

- 每条关系记录指定时使用的准则包
- 新建关系自动绑定当前版本
- 存量关系不自动升级，后续换版本需人工重新指定
- 关系详情显示绑定的准则版本

## 运行指标

`GET /api/metrics` 返回：

- 运行时长、请求数、错误数、错误率、平均耗时
- 按路由聚合的请求数、错误数、平均耗时
- 业务计数：关系数、生效关系、待审批关系、凭证数、草稿凭证、预警数、启用用户数

路由会归一化，`/api/relations/H-2026-031` 记为 `/api/relations/{id}`，避免指标爆炸。健康检查带运行时长。

## 审计日志防篡改

每条审计日志带 `prev_hash` 和 `hash`，用 SHA-256 串成全局单链。

- 写入时自动接上一条的哈希
- `GET /api/audit/verify` 重算整条链，返回是否完整和断裂位置
- 命令行：`python -m server.audit`
- 历史数据初始化时自动补链

注意：能检测“改过”，但拿不到私钥的情况下也无法阻止有人重算整条链，生产环境应把每日链尾哈希外存或上链。

## 待办中心

`GET /api/inbox` 按角色返回待办，`/api/bootstrap` 也会带上。

- 复核人：文档待复核、凭证待复核、关系待审批
- 会计：本期未测试、缺少凭证、缺少台账
- 管理员看全部
- 点击待办跳转到关系，列表里不做内联审批

## 关系记忆

关系详情带 `memory` 字段，工具清单里有 `get_relation_memory`。

- 事件来自审计日志，按时间倒序，保留最近 20 条
- 统计版本号、审批次数、测试次数、凭证数量
- 不新增表，避免双写
- 备忘录第五节引用最近三条历史

## 评测集

30 道基准题覆盖 10 个工具，覆盖查询、报告、预警、质量、导出、测试、凭证、重估、诊断、文档。

- 每题在独立临时库上执行，互不影响
- 判定方式是关键字段精确匹配，允许嵌套路径
- 输出通过率与失败明细
- 命令行：`python -m server.evaluation`
- 接口：`POST /api/evaluation/run`

## 文档生成

`GET /api/relations/{id}/memo` 返回 Markdown、结构化 JSON 和校验结果，工具清单里有 `generate_memo`。

- 模板填充，所有金额和比率来自计算内核，不经过模型
- 生成后用正则提取文档中的金额和百分比，逐个比对内核值
- 出现未知数字或缺少必需数字，直接拒绝输出
- 返回值带 `validation`，记录检查了多少个数字

## 异常归因

关系详情里带 `diagnosis` 字段，工具清单里有 `diagnose_relation`。

七类检查：比率失衡、抵销偏低、无效部分偏大、文档待复核、本期未测试、临近或已过到期、信用风险、行情过期。

每条原因包含级别、证据描述和建议动作，按高、中、低排序。归因只用规则和数据，不调用模型。

诊断卡按原因给出动作按钮：比率、抵销、无效部分可去再平衡或终止；到期、信用问题去终止；文档去复核；未测试去运行测试；行情过期去刷新。按钮受角色限制，只做跳转，不自动执行。

## 月末任务

`POST /api/tasks/month-end`，可选 `{"dryRun": true}`。

任务按顺序做三件事：

1. 读数据质量报告
2. 对本期还没有凭证的关系，调用 `generate_entries` 生成草稿
3. 跑关账清单，汇总阻断项

规则：

- 只生成草稿，不自动复核、不自动关账
- 单个关系失败不中断，继续跑其他关系
- 每次运行写入 `task_run` 表，`/api/bootstrap` 返回最近一次
- 试运行不写任何凭证

## 工具契约

智能体不直接算数、不直接写库，只能调用注册好的工具。八个工具：

| 工具 | 类型 | 权限 | 说明 |
| --- | --- | --- | --- |
| get_relation | 读 | 全部 | 查询关系 |
| get_report | 读 | 全部 | 查询计量报告 |
| list_alerts | 读 | 全部 | 查询预警 |
| get_data_quality | 读 | 全部 | 查询质量报告 |
| export_audit_package | 读 | 全部 | 导出审计包 |
| run_effectiveness_test | 写 | 会计、管理员 | 跑测试，需复核 |
| generate_entries | 写 | 会计、管理员 | 生成凭证草稿，需复核 |
| revalue | 写 | 会计、管理员 | 按行情重估，需复核 |

工具只返回结构化数据，不生成自然语言；写工具返回 `reviewRequired: true`，草稿必须人工复核。

## 净敞口

`GET /api/net-exposures` 把外汇敞口按币种和到期月归集，返回收入、支出、净额和笔数。

- 只归集外汇风险，符合准则对现金流量套期净敞口的限制
- 方向来自敞口导入的“方向”列，没填时按类型默认：负债为付，其余为收
- 标记为净敞口套期（`net_exposure: true`）的关系，无效部分记入“套期损益”科目，单独列报

## 导出与校验

| 出口 | 页面位置 | 格式 |
| --- | --- | --- |
| 备忘录 | 关系详情 → 文档与轨迹 → 导出 Word | DOCX |
| 凭证 | 关系详情 → 会计处理 → 导出凭证（复核后） | CSV |
| 储备台账 | 关系详情 → 会计处理 → 导出台账 | CSV |
| 档案 | 关系详情右上角 → 导出档案 | JSON |
| 会计包 | 关系详情右上角 → 导出会计包 | JSON |
| 披露数据 | 披露包 → 导出披露数据 | JSON |
| 质量报告 | 数据质量 → 导出报告 | JSON |
| 审计包 | 审计轨迹 → 导出审计包 | JSON |
| 审计链校验 | 审计轨迹 → 校验链 | 页面提示 |

Word 备忘录由 Python 标准库直接生成，不依赖 python-docx 或 pandoc。储备台账仅现金流量套期和境外净投资有数据。

## 数据质量

六项指标，按关系计数：

1. 估值覆盖
2. 测试覆盖
3. 文档复核
4. 凭证复核
5. 台账完整（公允价值套期视为不适用）
6. 敞口套保（按笔数）

报告包含指标、异常清单和行情时效。异常清单列出每个关系缺什么，可直接点进关系处理。质量报告不影响关账，只做提示。

## 估值导入

模板列：关系编号、估值日、工具公允价值变动、被套期项目现值变动、即期要素、估值来源。

- 导入的是本期变动额，不是期末绝对公允价值
- 同一关系同一日期允许多个来源并存，系统估值始终是主记录
- 导入只做比对，不覆盖系统估值
- 比对口径：导入值减去系统按当前行情算出的值，容差 0.01 元
- 差异只提示，不影响关账
- 系统没有可用定价模型时，可在估值比对表点“采用”，把外部估值设为计量主记录

## 合约导入

模板列：合约号、类型、名义金额、币种、起始日、到期日、对手方、信用评级、描述。

- 类型支持：远期、期权、互换、期货、非衍生工具
- 按合约号覆盖更新，不产生重复合约
- 校验名义金额大于零、起始日早于到期日、币种三位
- 整批校验通过才入库，失败返回行号与原因
- 目前只建台账，新建关系向导还不会选已有合约，后续接入

## 敞口导入

模板列：主体、单据号、描述、类型、风险、币种、金额、单位、标的、到期日、是否极可能。

- 类型支持：已确认资产、已确认负债、确定承诺、极可能发生的预期交易、境外经营净投资
- 风险支持：外汇风险、利率风险、商品价格风险、信用风险
- 单据号全局唯一；同一文件内重复直接报错
- 按单据号覆盖更新，不产生重复敞口
- 整批校验通过才入库，失败返回具体行号与原因
- 导入写审计日志

## 总账对账

模板列：期间、科目编码、科目名称、期初余额、本期借方、本期贷方、期末余额。

- 期初与期末按“借正贷负”填列，本期借方和贷方填正数
- 按科目编码匹配，编码为空时按科目名称匹配，并标记“编码为空”
- 预期期末 = 总账期初 + 系统本期净发生额（借方 − 贷方）
- 差异容差 0.01 元，超过即判为差异
- 对账结果作为关账第七项检查：未导入只提示，有差异则阻断

## 境外经营净投资

创建入参：`name`、`notional`、`currency`、`contractRate`、`inceptionSpot`，可选 `entityId`、`instrumentNotional`、`counterparty`。

- 被套期项目是境外子公司净资产份额，工具默认远期结汇
- 有效部分计入“其他综合收益——外币报表折算差额”
- 处置入参 `{"portion":0.5}`，按比例把储备转入损益
- 部分处置后净投资和工具名义金额同比例减少，关系继续
- 全部处置后状态变 `terminated`
- 页面上在关系详情 → 会计处理 → 摊销计划，可建计划、看逐期表

## 公允价值套期摊销

仅用于公允价值套期，且被套期项目按摊余成本计量。存货类项目不适用，销售时直接结转成本。

摊销参数可以写在合约条款里（`amort_rate`、`amort_months`），也可以在建立计划时手工填写年利率和月数。

- 以本期账面调整为起点，按期初余额乘月利率、年金法摊销
- 每期生成一张摊销凭证，借贷进损益和被套期项目
- 摊销行标记 `booked`，生成凭证时自动附带，重算不重复
- 一旦开始摊销，不能重建计划
- 页面上在关系详情 → 会计处理 → 摊销计划，可建计划、看逐期表

## 指定与期末闸门

- 审批前检查：签出期权、预期交易是否极可能、对手方评级、经济关系相关系数
- 比率偏离、缺签字版备忘录、估值为零只提示，不阻断审批
- 估值为零不能跑测试，也不能生成凭证
- 本期没有有效性测试不能生成凭证
- 审批提示写入审计日志

## 储备结转与终止判断

- 现金流量套期有储备余额时，会计处理页可以“结转储备”，选择转损益或转存货成本
- 终止时先选预期交易状态：仍很可能发生则保留储备，不再发生则转损益，不确定则阻断
- 后端同时校验：仍很可能却选转损益会拒绝，不再发生却选保留也会拒绝

## 修改关系

`POST /api/relations/{id}/edit` 入参：`hedgedNotional`、`instrumentNotional`、`counterparty`、`endDate`、`amortRate`、`amortMonths`、`reason`。

- 只允许未终止的关系
- 本期凭证已复核或已过账时拒绝，必须先终止再重新指定
- 修改后比率重算，版本加一，备忘录回到待复核
- 已关账期间拒绝
- 修改写审批和审计日志，记录修改前后的比率

## 再平衡与终止

再平衡入参 `{"side":"instrument|hedged","newNotional":800000,"reason":"..."}`：

- 调整工具或被套期项目的名义金额，重算比率
- 关系版本加一，备忘录回到待复核
- 调整前的无效部分记录在审计日志里，不重复入账

终止入参 `{"portion":0.5,"treatment":"retain|release","reason":"..."}`：

- `retain`：未来现金流量仍会发生，储备保留在权益
- `release`：预期不再发生，储备全额转损益，生成终止凭证
- `portion` 省略时为 1，表示整条终止；小于 1 时按比例释放储备、同比例缩减工具和项目，关系继续生效
- 比例按当前剩余规模计算，连续部分终止时每次以当时余额为基数
- 关系状态变 `terminated`（整条终止时），版本加一，备忘录待复核
- 已关账期间禁止再平衡和终止

## 期末关账

六项检查，前五项阻断，行情只提示：

1. 估值是否齐全、是否在本期
2. 有效性测试是否覆盖本期
3. 指定备忘录是否已复核
4. 凭证是否已生成并复核
5. 现金流量套期的储备台账是否存在
6. 行情是否更新到本期（仅提示）

存在阻断项时关账接口返回 400，并列出阻断项。关账后禁止再生成、重算、复核凭证和结转储备。

## 审批流程

新建关系后状态是 `pending`，文档状态 `待复核`：

- 待复核期间不生成分录，也不允许运行测试
- 复核人通过后状态变为 `active`，文档变为“已复核”
- 驳回则回到 `draft`
- 每次审批写入 `approval` 表与审计日志

## 数据流

```
seed_meta.json + cases/*.json
        ↓  server/db.py 灌库
   PostgreSQL / SQLite（26 张表）
        ↓  server/service.py 组装
 engine：measure / assess_effectiveness / build
        ↓  JSON
 原型（fetch /api/bootstrap）
```

估值、储备、无效部分、分录都不是数据库里的静态字段，而是每次请求现算的。数据库只存估值输入和关系档案，避免两套数字打架。

## 前端接入

- `prototype/api.js` 负责登录、token 存储、拉取 `/api/bootstrap`
- token 存 `localStorage`，401 时抛出 `authRequired`，前端弹出登录框
- 接口不可用时回退到 `data.js`，直接双击 `index.html` 仍可演示

## 表结构

见 [db/schema.sql](../db/schema.sql)（SQLite）和 [db/schema_pg.sql](../db/schema_pg.sql)（PostgreSQL），26 张表，覆盖用户、主体、关系、估值、测试、凭证、分录、台账、披露、审批、审计、预警、导入批次、附件、过账批次。

## 已知限制

- 单机 `ThreadingHTTPServer`，每请求一个连接；SQLite 适合演示，PostgreSQL 适合正式部署
- token 存在 `localStorage`，没有 CSRF 防护和刷新机制
- 密码策略只有演示级强度，生产要接统一身份认证
- 新建关系支持现金流量、公允价值和境外净投资三类
- SQLite 文件 `haa.db` 已在 `.gitignore` 里；PostgreSQL 用 `HAA_DATABASE_URL` 连接
