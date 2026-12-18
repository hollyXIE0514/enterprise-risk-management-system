# RiskCase 风险案例问答应用（riskcase-app）

## 项目概述

套保风险案例的存储与问询系统。面向企业用户：选一家企业提问，系统检索案例数据、给出带来源引用的回答，并对同类案例给出量化匹配结论（相似度分档 + 红线状态 + 采纳建议）。

核心纪律是可审计：分数由确定性代码计算，LLM 只做解释；每个回答可溯源到数据出处。

## 技术栈

- 前端：Next.js 15 + Tailwind CSS + shadcn/ui
- 后端：Python 引擎（src/lib/，无框架依赖）+ Next.js API Routes 桥接（桥接方式实现时定：API 路由直调 Python 进程，或 Python 起 FastAPI 服务）
- LLM：DeepSeek `deepseek-chat`（OpenAI 兼容协议，api.deepseek.com）
- 检索：两路并行——结构化问题（指标/覆盖率/行情/相似度）走规则检索（关键词 + 表定位）；文本问题（公告/制度原文）走向量召回。向量只决定哪些文本块进上下文，不进任何评分
- 嵌入：Ollama bge-m3:latest，1024 维，本地运行（数据不出网；2026-12-01 由负责人指定换用，原定 qwen3-embedding）；向量库 ChromaDB 本地持久化
- 分块：512 tokens、50 tokens 重叠；每块带 company_id、公告文件名、页码区间
- 存储：data/ 下 JSON 文件，暂不使用数据库；对接基座时换 MongoDB
- 测试：pytest

## 目录结构

- src/app/        Next.js 前端页面（App Router）
- src/components/ 可复用 UI 组件
- src/lib/        Python 引擎：data_store / retrieval / llm / qa / verify / similarity / ingest（公告入库）
- src/tests/      pytest 测试，test_*.py 命名
- data/           项目数据（团队提供，格式以实际文件为准，不纳入 Git）
- vector_store/   ChromaDB 持久化目录（不纳入 Git，可由 ingest 重建）
- docs/superpowers/
  - specs/        brainstorming 产出的设计文档
  - plans/        writing-plans 产出的实施计划
- logs/           运行台账 llm_calls.jsonl（不纳入 Git）

## 运行命令

- 引擎测试：python -m pytest src/tests/
- CLI 问答：python -m src.lib.cli
- 前端开发：npm run dev（前端阶段补全依赖后可用）

## 开发规范

### Commit Message

格式：<type>: <description>
类型：feat / fix / refactor / docs / test / chore
示例：feat: 移植相似度五维评分框架

### 分支策略

- main：稳定版本
- dev：日常开发
- feat/<name>：功能分支，完成后合并到 dev

### 测试

- 每个新功能必须有对应测试
- 相似度公式验收：相等 → 1，差一个尺度参数 d → ≈0.37，缺失 → 跳过并降 coverage
- 核验正反例：引文在来源中命中 → 通过；改动一字 → 拒绝
- 数据自洽：C1/C2 覆盖率必须能从附注与财务表重算复现
- 运行测试：python -m pytest

## Skill 使用指引

- 新功能开发：先 /brainstorming 完成设计 → /writing-plans 生成计划 → /subagent-driven-development 逐任务执行
- Bug 修复：/systematic-debugging 定位根因后修复
- 完成声明：/verification-before-completion 要求先跑验证再声明完成
- 代码审查：/requesting-code-review 按 git diff 审查变更
- brainstorming 与 writing-plans 的产出分别存入 docs/superpowers/specs/ 与 plans/

## 可审计红线（最重要的一节）

1. LLM 只解释、不算分。相似度评分、覆盖率、红线判定全部由 src/lib/similarity.py 与 verify.py 的确定性代码完成；LLM 的输入是算好的结构化明细，输出不得增删改任何数字。
2. 数字一致性校验：LLM 回答中出现的每个数字，必须能在检索结果或预计算明细中找到，找不到的标注"未核验"。
3. 引文逐字核验：回答引用的原文片段，归一化（去空白与全半角标点差异）后必须在来源中命中。
4. 缺口声明：资料没有的数据答"暂无数据"并写入 data_gaps，禁止编造、禁止填 0、禁止插补。
5. temperature 一律为 0；每次 LLM 调用记录 prompt 与输出的哈希到 logs/llm_calls.jsonl。
6. API key 走环境变量 DEEPSEEK_API_KEY（2026-12-01 起：缺失时读本机 `.env` 兜底，.env 已 gitignore），不进代码、不进 Git、不进任何文档。

## 数据规范

- 数据文件统一 JSON 放 data/（不纳入 Git；例外：data/demo_form.yaml 为演示入口，入版本库）；data_store.py 按团队提供数据的实际格式适配，不预设字段名
- 仿真或假设数据必须标注 source_type = DEMO_ASSUMPTION，与已核实数据严格区分，回答中需向用户声明
- 表间勾稽自洽：衍生品附注与财务表必须能重算出覆盖率，自洽测试不过的数据不许进问答
- 公告/制度文本入库链路：pdfplumber 抽文本 → 分块（512/50）→ Ollama 嵌入 → ChromaDB；扫描版 PDF（抽不出文本）记入 data_gaps，不走 OCR 硬猜
- 向量召回仅用于公告/制度自由文本；结构化数据（财务/附注/行情/match_results）强制走规则检索；向量分数不进任何评分与终审（对齐方案 §4.11）
- 相似度框架参数（任何改动须登记版本并同步方案文档）：
  - 维度权重：A 价格暴露 0.32 / B 业务结构 0.20 / C 套保行为 0.28 / D 财务韧性 0.10 / E 情景状态 0.10
  - 分档：S ≥ 0.75 高相似 / 0.55–0.75 中相似 / 0.35–0.55 低相似（仅作行业背景）/ S < 0.35 出局
  - 红线：C1 < 1% 或 C2 < 2% 为低配，C1 > 150% 或 C2 > 300% 为超配，任一命中则 red_line_status = hit
  - coverage < 0.6 → 相似度结果标 INSUFFICIENT_DATA，不出案例记录
  - 硬门槛：G1 商品同链、G2 方向同侧，不过直接出局，不进打分
- 公式与完整流程见 ../00_项目文档/RiskCase_输入输出与相似度量化方案_2026-11-20.md（只读参照，冲突时以方案文档为准）

## 与母项目的关系

- 本应用是 Week13 RiskCase 项目的应用层，母项目根目录为上级目录
- ../RiskCase/01_原始资料/ 中的原始资料只读，任何脚本不得修改
- 将来的三个替换点（都不改 src/lib 引擎逻辑）：data_store 换 MongoDB 实现（接口不变）；qa 输出补信封字段对接 check_chain 契约；新增 worker 壳读任务信封
