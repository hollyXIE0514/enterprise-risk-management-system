# RiskCase 套保风险案例问答引擎

RiskCase 回答一个问题：**这家企业的套保操作，能参照谁、不能参照谁、为什么。** 用户填一张结构化资料表或直接用自然语言提问，系统从案例库中找出风险最相似的企业，用可复算的相似度评分区分"可参照的操作"与"不可参照的操作（反面教材）"，每条结论带原文出处与数据缺口声明。

**四段能力（一段带过，详见 `../00_项目文档/RiskCase_项目简报_2026-12-03.md`）**：

- **分析流**（`analyze`）：企业自评——敞口方向判断 → 五维相似度实时评分 → 采纳矩阵分流输出可参照 / 不可参照（反面教材）/ 行业背景三份清单 → 基本建议；
- **问答流**（`ask` / REPL）：八步管线支撑的自然语言问答，回答带逐字核验过的原文出处与缺口声明；
- **相似度框架**：商品同链、方向同侧两道一票否决门槛 + 五维十五指标加权评分，独立判定红线状态（覆盖率过低 = 几乎无套保 / 过高 = 超配投机嫌疑），高相似且触红线判为反面教材置于首位；
- **可审计纪律**：相似度、覆盖率、红线判定全部由确定性代码完成，LLM（DeepSeek）只做解释不算分；回答中的每个数字必须能在检索资料中找到，引用原句必须逐字命中来源，资料没有的答"暂无数据"，禁止编造。

本仓库有两个可用入口：**Python CLI**（`src/lib/cli.py`，命令行分析与问答）与 **Web 应用**（`src/app/` Next.js 前端 + `src/lib/api.py` FastAPI sidecar，含登录与角色权限，快速启动见第 7 节）。

## 环境要求

| 项 | 要求 |
| --- | --- |
| 操作系统 | Windows / macOS（Linux 未实测，理论上可用） |
| Python | ≥ 3.10（本机验证环境 3.14.7，建议 3.12 或 3.14） |
| DeepSeek API key | 必需，`analyze` 与 `ask` 都要调 LLM（https://platform.deepseek.com 申请） |
| Ollama | 问答向量路需要（本地嵌入模型 bge-m3，约 1.2 GB） |
| 公告 PDF 语料 | 仅重建向量库时需要（团队内部数据，clone 不带） |

## 快速开始

以下命令均在 `riskcase-app/` 目录下执行。

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

验证（逐个 import，报 `ModuleNotFoundError` 见下方"常见坑"第 1 行）：

```bash
python -c "import openai, pydantic, yaml, tenacity, numpy, ollama, pdfplumber; print('deps ok')"
```

### 2. 配置 DeepSeek API key

复制 `.env.example` 为 `.env`（`.env` 已被 gitignore，不会被提交），填入真实 key：

```bash
cp .env.example .env    # macOS/Linux；Windows 用 copy 或直接资源管理器复制
```

然后编辑 `.env`：

```
DEEPSEEK_API_KEY=sk-你的真实密钥
```

也可以不用 `.env` 文件，直接设环境变量（引擎优先读环境变量，其次读本目录 `.env`）：

```bash
# Windows（setx 写入后需重开终端生效）
setx DEEPSEEK_API_KEY "sk-你的真实密钥"
# macOS/Linux
export DEEPSEEK_API_KEY="sk-你的真实密钥"
```

**换模型**（可选）：默认调用 DeepSeek。任何 OpenAI 兼容服务都可以，在 `.env` 里加两行即可，不改代码：

```
LLM_MODEL=glm-4-flash
LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4
```

生效的模型配置可用 `python check_env.py` 查看（【模型配置】信息项）。

验证：

```bash
python check_env.py
```

### 3. 安装 Ollama 并拉取嵌入模型

到 https://ollama.com 下载安装 Ollama 并启动（Windows 是常驻应用，任务栏有羊驼图标即服务在跑），然后拉取嵌入模型：

```bash
ollama pull bge-m3
```

说明：bge-m3 是**本地运行的嵌入模型**（1024 维），公告文本转向量用，数据不出本机；只有文本理解环节调 DeepSeek API。注意 `ask`/`ingest` 走的是 Ollama 的 **HTTP 服务**（http://127.0.0.1:11434），光装了 CLI 但应用没启动一样连不上。

### 4.（可选，问答向量路需要）重建向量库

`vector_store/` 不随仓库分发（gitignore）。**没有它，`ask` 的公告原文向量路为空**——程序会打印"问答仅走结构化检索"的提示并退回结构化单路，不会崩；但凡是问公告/制度原文的问题都只能答"暂无数据"，请如实预期，程序不会凭空补全文检索。

重建需要两样东西：第 3 步的 Ollama bge-m3，以及**公告 PDF 语料**（团队内部数据，位于母项目 `RiskCase/01_原始资料/公司公告`，clone 者没有——需要向团队索取或自备同格式语料）。有语料后：

```bash
python -c "from src.lib.ingest import ingest_all; r = ingest_all({'301358.SZ': '../RiskCase/01_原始资料/公司公告', '688275.SH': '../RiskCase/01_原始资料/公司公告', '002709.SZ': '../RiskCase/01_原始资料/公司公告'}); print(r)"
```

入库幂等可重复跑；按文件名前缀认领公司（`301358_*.pdf` 归 301358.SZ）；扫描版 PDF（无文本层）记入 gaps 不走 OCR 硬猜。返回 `{'indexed': 块数, 'gaps': [...]}`。

### 5. 跑测试自检

```bash
python -m pytest src/tests -q
```

预期：**有数据全过**（本机基线 170 passed）；**无数据部分用例自动 skip 不报错**——依赖 `data/` 数据表的用例缺数据时 conftest 自动 skip 并给指引，纯逻辑用例任何环境都应全过。大量 skip 不是故障，按"数据文件说明"一节补数据即可消掉。

### 6. 运行

```bash
# 表单分析（demo 表单已入库，直接跑）
python -m src.lib.cli analyze data/demo_form.yaml

# 单次问答
python -m src.lib.cli ask "有哪些企业套保覆盖率不足？"

# 交互问答 REPL（无参数进入，exit / quit 退出）
python -m src.lib.cli
```

注意：`analyze` 和 `ask` 都要调 DeepSeek API（key 未配会报 `DEEPSEEK_API_KEY 未设置`）；两者同时要求 `data/companies.json` 存在（案例库为空会直接报错拒绝出报告，这是 fail-loud 设计，不会静默输出"匹配 0 家"）。

### 7. Web 界面快速启动

前端为 Next.js + 登录权限体系，配合 FastAPI sidecar 双进程运行：

```bash
npm install                    # 首次需要

# 终端 1：引擎 API（localhost:8000）
python -m uvicorn src.lib.api:app --port 8000
# 终端 2：前端（localhost:3000）
npm run dev
```

浏览器打开 http://localhost:3000，会先落到登录页（任何页面都有登录守卫）。内置账号由后端首次启动时自动种入 `data/users.json`：

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| `admin` | `rc-admin-2026` | 管理员 |
| `demo` | `rc-demo-2026` | 普通用户 |

页面一览：

| 页面 | 说明 | 权限 |
| --- | --- | --- |
| 风险分析 | 28 字段企业资料表（五组，关键参数带悬浮解释）+ 上传自家 PDF + 四层逻辑总览（画像→路径→需求→量化）+ 风险量化表 + 相似企业条形图 + 套保策略五维度学习建议 + 历史报告存档（打开回看 / 复用参数 / 删除）+ 报告 PDF 与 CaseAnalysisBundle JSON 导出 | 登录即可 |
| 案例库 | 15 家企业档案卡片（覆盖率 / 红线状态），点击进企业档案 Wiki（制度 / 流程 / 经验教训 / 策略画像 / 效果验证） | 登录即可 |
| 产品中心 | 期货品种介绍（碳酸锂 / 黄金：用途 / 规则 / 合约要素） | 登录即可 |
| 案例问答 | 自然语言提问，回答带原文出处；数据缺口行仅管理员可见 | 登录即可 |
| 设置 | DeepSeek API 密钥 / 模型 / 服务地址，写入 `.env` 即时生效；**推荐在这里配 key**，无需手改文件 | 登录可看，保存仅管理员 |
| 案例库扩充 | 上传公告 PDF 入库（重建向量库，需独占执行） | 仅管理员 |

会话保存在浏览器 localStorage，后端重启后需重新登录（登录守卫会把失效会话自动弹回登录页）。构建产物验证：`npm run build`。

## 常见坑速查表（负责人实测）

| 症状 | 原因 | 解法 |
| --- | --- | --- |
| `uvicorn` 命令未找到（启动 Web 界面时） | pip 安装的 Scripts 目录不在 PATH | 统一用 `python -m uvicorn src.lib.api:app --port 8000`（与快速启动第 7 节一致） |
| `ModuleNotFoundError: No module named 'yaml'` | 依赖装到了**另一个** Python 解释器上——最常见是 conda base 抢占了 `python` 指向（或 Windows Store 版），`pip` 和你运行的 `python` 不是同一个 | `python -c "import sys; print(sys.executable)"` 确认指向，用**同一个**解释器装依赖（`python -m pip install -r requirements.txt`）；或 `conda config --set auto_activate_base false` 后把目标解释器目录加进 PATH |
| `pip install` 报 `ERROR: No matching distribution found for ... from versions: none` | 解释器版本过旧（< 3.10 装不上新包）或镜像源未同步该版本 | 升级 Python ≥ 3.10，或换官方源 `pip install -r requirements.txt -i https://pypi.org/simple` |
| `ask` 报 Ollama 连接错误（`Connection refused` / `Max retries exceeded`，host 127.0.0.1:11434） | Ollama 应用没启动，或 `bge-m3` 模型没拉 | 启动 Ollama 应用（确认任务栏图标在跑）+ `ollama pull bge-m3` |
| `RuntimeError: DEEPSEEK_API_KEY 未设置（环境变量与 .env 均缺失）` | 密钥没配，或 `.env` 放错目录（必须在 `riskcase-app/` 下，与 `src/` 同级） | 按快速开始第 2 步配置；`python check_env.py` 可定位 |
| 测试大量 skip（约一半用例） | `data/` 数据文件未重建（gitignore，不随 clone 分发） | 按"数据文件说明"一节向团队索取数据放入 `data/`；skip 是设计行为不是报错 |

## 数据文件说明

以下内容**均不随仓库分发**（gitignore），clone 后需要另行获取：

| 路径 | 内容 | 获取方式 |
| --- | --- | --- |
| `data/*.json` | 案例库数据表：`companies.json`（15 家企业档案）、`financials.json`（五年财务序列）、`deriv_notes.json`（衍生品附注，真实 / 仿真口径分行）、`c_governance.json`（套保治理专表 C-G1~G5）、`announcements.json`（公告摘要）、`market_reference.json`（行情基准）、`market_history.json`（LC 结算价历史）、`scenario_presets.json`（三情景参数包）、`products.json`（产品中心）、`users.json`（账号，首启自动生成） | 团队内部数据，需向团队索取；放入 `data/` 即生效。缺个别表按空表处理不报错，唯独 `companies.json` 缺失（案例库为空）会让 `analyze`/`ask` 直接报错 |
| `data/company_notice_txt/` | WIND 公告转录 txt（133 份，问答向量路语料） | 随团队数据一并获取 |
| `data/analysis_history/` | 分析历史存档（运行期自动生成，无需获取） | 自动生成 |
| `data/demo_form.yaml` | 欣旺达演示表单——**唯一例外，已入 Git**，clone 即有，`analyze` 的演示入口 | 无需获取 |
| `vector_store/` | 本地向量库（公告语料分块嵌入落盘） | 可由第 4 步 ingest 重建，前提是有公告 PDF 语料 |
| `../RiskCase/01_原始资料/` | 公告 PDF 等原始语料（238 份，巨潮通道下载） | 团队内部数据，仓库外留存 |

进 Git 的代码与文档：`src/`（引擎与测试）、`data/demo_form.yaml`、`CLAUDE.md`（项目宪法，含数据规范与可审计红线）、`docs/superpowers/`（设计文档与实施计划）、`requirements.txt`、`.env.example`、`check_env.py`。

## 环境自检

任何时候怀疑环境有问题，跑一遍：

```bash
python check_env.py
```

逐项检查 Python 版本、依赖 import、API key、Ollama 服务、bge-m3 模型、数据文件与向量库，全过退出码 0。Ollama 两项只影响问答向量路，标 WARN 不算失败。
