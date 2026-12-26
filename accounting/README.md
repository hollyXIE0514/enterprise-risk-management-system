# 套期保值会计智能体（HAA）

面向企业财务部门的套期会计合规生产线，覆盖从敞口识别到附注披露的完整链路。

## ABCD 边界

D 是**套期保值会计智能体**，前端只承载会计职责：敞口、关系指定、估值、有效性、计量与分录、储备/套期成本、披露、关账、审计和恢复。

情景分析与集团情景属于上游风险管理、衍生品分析及集团管理层的职责，不在 D 的导航中显示。后端保留相关接口作为兼容能力，供编排器或其他模块调用。

## 交付物

| 文件 | 说明 |
| --- | --- |
| [docs/套期保值会计智能体产品需求文档.docx](docs/套期保值会计智能体产品需求文档.docx) | 可编辑的 Word 版 PRD，A4、宋体正文、1.5 倍行距、30 张表格 |
| [docs/套期保值会计智能体产品需求文档.md](docs/套期保值会计智能体产品需求文档.md) | Markdown 源文件，便于版本管理和协作评审 |
| [tools/build_docx.py](tools/build_docx.py) | 构建脚本：pandoc 负责结构，python-docx 负责中文排版 |
| [prototype/index.html](prototype/index.html) | 可点击原型：双击打开，覆盖敞口、指定、测试、分录、披露、审计与智能助手 |
| [prototype/README.md](prototype/README.md) | 原型演示路线与实现边界说明 |
| [engine/](engine/) | 计算内核：合格性校验、有效性、计量、分录、结转、曲线估值，纯标准库 |
| [engine/README.md](engine/README.md) | 计算口径、案例说明与已知限制 |
| [cases/](cases/) | 五个可复现案例：出口收汇、利率互换、铜存货、套期成本、比率失衡 |
| [tests/test_engine.py](tests/test_engine.py) | 22 条回归测试 |
| [db/schema.sql](db/schema.sql) | 26 张表的数据模型，SQLite 版 |
| [db/schema_pg.sql](db/schema_pg.sql) | PostgreSQL 16 版 schema |
| [server/](server/) | HTTP 接口与存储层，支持 PostgreSQL 16 和 SQLite |
| [server/README.md](server/README.md) | 接口清单、启动方式与已知限制 |
| [docs/套期保值会计智能体MVP汇报稿.docx](docs/套期保值会计智能体MVP汇报稿.docx) | 面向导师的汇报稿：讲稿、模块说明、演示动线与问答准备 |
| [docs/套期保值会计智能体项目实施计划书.docx](docs/套期保值会计智能体项目实施计划书.docx) | 从 MVP 到完整产品的 WBS、里程碑、资源与 30 天行动清单 |

## 文档结构

1. 文档说明
2. 背景与问题：八类痛点、现有方案为什么不够
3. 产品定位：一句话定位、目标用户、做与不做、成功指标
4. 用户与场景：九类角色、七步旅程、三个典型场景、十条用户故事
5. 业务规则与准则映射：三类套期、四道门槛、有效性、计量、再平衡与终止
6. 功能需求：F1 至 F14，逐项给出输入、处理、输出、优先级和验收要点
7. 输出物规范：档案、备忘录、测试底稿、会计处理包、披露包、预警单、审计轨迹的字段级定义
8. 数据需求：核心实体、数据来源、质量规则
9. 非功能需求：准确性、性能、权限、留存、人工复核矩阵
10. 交互与界面：信息架构、关键页面、状态机
11. 技术架构：分层、模型与计算的边界、工具清单、规则引擎
12. 风险、假设与依赖
13. 路线图与验收
14. 待决问题
附录 A 至 E：条款映射、示例走查、术语表、参考资料、输出物清单

## 验收

演示案例与主流程验收说明见 [docs/HAA验收清单.md](docs/HAA验收清单.md)。运行验收脚本：

```bash
python3 scripts/haa_acceptance.py
```

浏览器端到端验收：

```bash
node scripts/ui_smoke.mjs --book 'http://127.0.0.1:8790/#book/<报告时间戳>/'
```

## 运行计算内核

```bash
cd hedge-accounting-agent

python3 -m engine.cli cases/case_cf_export.json   # 跑一个案例
python3 -m engine.cli --all                       # 跑全部案例
python3 -m unittest discover -s tests -v          # 跑测试
```

内核只依赖 Python 标准库，金额全程用 Decimal，输出包含准则校验、有效性结论、计量结果和借贷平衡的分录。

## 启动接口与在线原型

```bash
cd hedge-accounting-agent
./start.sh          # 默认宁波海辰虚构场景；--demo 切回六条关系
```

PostgreSQL 正式部署：

```bash
python3 -m pip install "psycopg[binary]"
export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa'
./start.sh
```

或 Docker Compose：

```bash
docker compose up -d --build
```

打开 <http://127.0.0.1:8787/>，用演示账号登录（密码均为 `demo1234`）：`chenke` 会计、`wangmin` 复核、`auditor` 只读。右上角显示“独立运行”即表示数据来自接口；直接双击 `prototype/index.html` 仍然可用，会回退到离线数据。

## 刷新行情

```bash
python3 -m server.market_feed --dry-run   # 只看不落库
python3 -m server.market_feed             # 拉取并写入
```

外汇即期取 CFETS 人民币汇率中间价，失败时回退到 open.er-api.com；远期由即期加配置掉期点得到。商品和利率暂用配置文件。

## 重新生成 Word

需要 pandoc 和 python-docx：

```bash
cd hedge-accounting-agent
python3 tools/build_docx.py docs/套期保值会计智能体产品需求文档.md docs/套期保值会计智能体产品需求文档.docx
```

加 `--preview` 会把字体换成 Songti SC、Heiti SC、Kaiti SC，便于在 macOS 上用浏览器或预览工具检查版式。

## 字体说明

正文用宋体，标题用黑体，引文用楷体，西文用 Times New Roman。Windows 和 macOS 的 Word 都能正常映射；若在缺少这些字体的环境里打开，系统会回退到本机的中文字体。
