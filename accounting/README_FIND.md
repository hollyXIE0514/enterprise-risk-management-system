# 套期保值会计智能体（HAA）

面向企业财务的套期会计工作流系统：从敞口、指定、有效性测试、计量、凭证到披露和审计，形成可追溯的证据链。

## 一、运行环境

| 项 | 要求 |
| --- | --- |
| 操作系统 | Linux / macOS / Windows |
| Python | 3.10 及以上 |
| 第三方依赖 | SQLite 演示：无；PostgreSQL：`psycopg[binary]` |
| 数据库 | SQLite（演示）或 PostgreSQL 16（正式） |
| 端口 | 默认 8787 |

检查：

```bash
python3 --version
```

## 二、快速启动（SQLite，零依赖）

```bash
# 首次启动：默认宁波海辰演示场景
chmod +x start.sh
./start.sh
```

浏览器打开：

```
http://127.0.0.1:8787/
```

演示账号（密码均为 `demo1234`）：

| 账号 | 角色 |
| --- | --- |
| `chenke` | 会计 |
| `wangmin` | 复核 |
| `admin` | 管理员 |
| `auditor` | 审计 |

常用参数：

```bash
./start.sh --demo     # 六条关系的完整演示数据
./start.sh --lab      # 杭州云帆手动实验环境，无敞口、无关系
./start.sh --reset    # 清空并重建当前场景
```

## 三、PostgreSQL 正式部署

```bash
python3 -m pip install "psycopg[binary]"

export HAA_DATABASE_URL='postgresql://haa:haa@127.0.0.1:5432/haa'
export HAA_HOST=0.0.0.0
./start.sh
```

首次启动自动建表并灌入演示数据；以后重启不会清空。

## 四、Docker Compose 部署

```bash
docker compose up -d --build
```

- 应用 + PostgreSQL 16
- 数据存在 `pgdata` 卷
- 首次启动自动初始化

停止：

```bash
docker compose down
```

## 五、配置项

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `HAA_HOST` | 127.0.0.1 | 监听地址；对外用 `0.0.0.0` |
| `HAA_PORT` | 8787 | 端口 |
| `HAA_MODE` | standalone | `standalone` 不依赖外部；`connected` 允许上游和联网行情 |
| `HAA_DB` | server/haa.db | SQLite 路径 |
| `HAA_DATABASE_URL` | 空 | PostgreSQL 连接串，设置后优先于 `HAA_DB` |

也可以复制 `.env.example` 为 `.env`，`start.sh` 会自动读取。

## 六、示例输入

| 文件 | 用途 |
| --- | --- |
| `examples/manual-lab/01-敞口.csv` | 敞口导入 |
| `examples/manual-lab/02-估值.csv` | 估值导入 |
| `examples/manual-lab/03-总账.csv` | 总账导入 |
| `examples/manual-lab/04-签字备忘录-模板.pdf` | 文档上传 |
| `examples/import-templates-csv/空白模板/` | 四张空白 CSV 模板 |
| `examples/demo-dataset/manifest.json` | 可替换的演示数据集（3 个虚构案例） |
| `examples/upstream-package.synthetic.json` | 上游数据包示例（connected 模式） |

## 七、可替换数据集

演示数据：

```bash
python3 scripts/load_dataset.py --db server/demo.db --complete
```

真实数据替换：同一个命令，换 `manifest.json`，不要加 `--complete`。

详见 `examples/demo-dataset/README.md`。

## 八、健康检查

```bash
curl http://127.0.0.1:8787/api/health
```

返回：

```json
{"status":"ok","mode":"standalone","period":{...}}
```

## 九、测试

```bash
python3 -m unittest discover -s tests
```

当前 287 条通过（1 条 PostgreSQL 测试按环境跳过）。

## 十、目录

```
server/       HTTP 接口、业务层、数据库
engine/       规则、计量、分录计算内核
prototype/    前端页面
db/           SQLite/PostgreSQL schema
examples/     示例数据与导入模板
docs/         运行逻辑、部署手册、验收清单
tests/        回归测试
```

## 十一、已知边界

- 演示数据是虚构的，不能当真实业务数据
- 真实客户数据、总账接口、SSO 尚未接入
- PostgreSQL 为单机验证，未做高可用和并发压测
- Docker Desktop 未安装；Docker Compose 已用 Colima 引擎实测
- 系统默认演示密码 `demo1234`，正式使用必须修改

## 十二、主要文档

- `docs/套期保值会计智能体运行逻辑说明.md`
- `docs/界面操作与部署手册.md`
- `docs/技术验收清单.md`
- `docs/导师讲解与新手阅读手册.md`
