# RiskCase 引擎与命令行（M0—M2）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现 riskcase-app 的 Python 引擎（分析流 + 问答流）与 CLI 壳，命令行完整跑通"欣旺达资料输入 → 敞口判断 → 相似度匹配 → 可参照/不可参照 → 建议"与自由问答。

**Architecture:** `src/lib/` 纯函数引擎，无编排框架；数据为 `data/` 下 JSON（不入 Git，正确性由测试约束）；公告全文经 ingest 进 ChromaDB 本地向量库；DeepSeek 只做解释与起草，一切算分是确定性代码。Web 前端（M3）为独立后续计划，不在本计划内。

**Tech Stack:** Python 3.10+、openai SDK（指 api.deepseek.com）、ollama（qwen3-embedding:0.6b，1024 维）、chromadb、pdfplumber、pydantic、pytest

**Spec:** `riskcase-app/docs/superpowers/specs/2026-12-01-riskcase-app-design.md`（定稿）；公式依据 `00_项目文档/RiskCase_输入输出与相似度量化方案_2026-11-20.md` §4

## Global Constraints

- 所有命令在 `riskcase-app/` 目录下执行；测试命令 `python -m pytest src/tests -v`
- `temperature` 一律 `0.0`；每次 LLM 调用写台账 `logs/llm_calls.jsonl`（prompt/输出的 SHA-256，不存原文）
- 密钥来源：环境变量 `DEEPSEEK_API_KEY` 优先，缺失时读本机 `riskcase-app/.env`（已 gitignore；llm.py 内置五行解析，不引新依赖）——2026-12-01 变更登记：Windows 下 setx 对已运行进程不生效，.env 保证本会话可用；不进代码、不进 Git
- `data/`、`logs/`、`vector_store/` 已被 .gitignore 排除——数据文件只靠测试保证正确性，不进版本库；commit 只含 `src/` 代码
- 相似度参数（不得改动，改动须登记版本）：维度权重 A 0.32 / B 0.20 / C 0.28 / D 0.10 / E 0.10；指标 β：A3 0.6、A4 0.4；B1 0.5、B2 0.2、B3 0.3；C1 0.4、C2 0.3、C3 0.15、C4 0.15；D1/D2/D3 各 1/3；E1 0.4、E2 0.3、E3 0.3。尺度参数过渡值 `d`: C1 0.30、C2 0.50，其余数值型取案例库极差
- 分档：S ≥ 0.75 高相似；0.55 ≤ S < 0.75 中相似；0.35 ≤ S < 0.55 低相似；S < 0.35 出局。coverage < 0.6 → `INSUFFICIENT_DATA`
- 红线：C1 < 1% 或 C2 < 2%（低配）；C1 > 150% 或 C2 > 300%（超配）；严格不等式，比较前保留 4 位小数；逐年判定，任一年触线整体 hit；先判 unknown，再判 hit，余为 clear
- G2 v1 采用"主要腿"判定（负责人 2026-12-01 批准，登记版本变更）
- 虚拟/仿真数据标 `source_type: "DEMO_ASSUMPTION"`；**进入相似度算分与 coverage**；**不参与红线判定**
- 措辞红线：建议文本禁用断言词 `["将导致", "必然", "已造成", "实际亏损", "公司损失"]`（DIRECT_SOURCE 支撑的事实平叙除外）；条件推断必须"若……则……"
- 引文核验：归一化（去空白与全半角标点 `，。；：、""''()（）`）后逐字命中，一字之差即 FAIL
- 扫描版 PDF 不 OCR，记入 data_gaps
- commit message 格式 `<type>: <description>`（feat/fix/refactor/docs/test/chore），末尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`

## Review Focus

规格隐含、但单项任务测试不直接覆盖、最可能咬到使用者的五类输入：

1. **LLM 回答中出现上下文之外的数字**（幻觉）→ 使用者应看到该数字被标"未核验"。钉住它的测试：Task 6 `test_check_numbers_flags_fabricated`（Task 9、Task 10 复用）。
2. **引文一字之差被放行** → 引文核验必须 FAIL。钉住：Task 6 `test_verify_quote_rejects_one_char_diff`。
3. **仿真数据混入红线判定** → 传入 `source_type=DEMO_ASSUMPTION` 的年度记录时红线函数必须拒绝并记 `unknown`，而不是照算。钉住：Task 4 `test_red_line_rejects_simulated_source`。
4. **缺失被填零 / coverage 分母为零** → 缺失指标跳过并降 coverage，绝不做均值/零插补；分母为 0 时 coverage 记 0.0 而非抛异常。钉住：Task 3 `test_missing_indicator_reweights`、`test_zero_denominator_coverage_zero`。
5. **红线边界值归错侧** → C1 恰好 1%、150% 必须归 clear（严格不等式 + 4 位小数）。钉住：Task 4 `test_boundary_values_are_clear`。

---

### Task 1: llm.py — DeepSeek 封装与调用台账

**Files:**
- Create: `src/lib/__init__.py`（空）、`src/lib/llm.py`
- Test: `src/tests/test_llm.py`

**Interfaces:**
- Produces: `chat(messages: list[dict], *, temperature: float = 0.0, client: Any = None) -> str`（client 可注入测试替身）；`record_call(node: str, prompt: str, output: str, latency_ms: int, path: str = "logs/llm_calls.jsonl") -> None`。常量 `MODEL = "deepseek-chat"`、`BASE_URL = "https://api.deepseek.com"`。后续所有任务经 `from src.lib.llm import chat` 使用。

- [ ] **Step 1: 前置环境确认**

```bash
python -c "import os; assert os.environ.get('DEEPSEEK_API_KEY'), 'DEEPSEEK_API_KEY 未设置'"
```
失败则执行 `setx DEEPSEEK_API_KEY "sk-..."`（向负责人要 key）并重开终端；`pip install -r requirements.txt`。

- [ ] **Step 2: Write the failing test**

```python
# src/tests/test_llm.py
import json, hashlib
from src.lib.llm import chat, record_call

class FakeCompletions:
    def create(self, **kw):
        self.kw = kw
        return type("R", (), {"choices": [type("C", (), {"message": type("M", (), {"content": "回复文本"})()})()]})()

class FakeClient:
    def __init__(self):
        self.chat = type("Chat", (), {"completions": FakeCompletions()})()

def test_chat_pins_temperature_and_model():
    fc = FakeClient()
    out = chat([{"role": "user", "content": "hi"}], client=fc)
    assert out == "回复文本"
    assert fc.chat.completions.kw["temperature"] == 0.0
    assert fc.chat.completions.kw["model"] == "deepseek-chat"

def test_record_call_writes_hashed_ledger(tmp_path):
    p = tmp_path / "ledger.jsonl"
    record_call("test_node", "prompt-x", "output-y", 123, path=str(p))
    line = json.loads(p.read_text(encoding="utf-8").splitlines()[-1])
    assert line["node"] == "test_node"
    assert line["prompt_sha256"] == hashlib.sha256("prompt-x".encode()).hexdigest()
    assert line["output_sha256"] == hashlib.sha256("output-y".encode()).hexdigest()
    assert line["latency_ms"] == 123 and "prompt" not in line
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m pytest src/tests/test_llm.py -v`
Expected: FAIL（`ModuleNotFoundError: src.lib.llm`）

- [ ] **Step 4: Implement `src/lib/llm.py`**

要点：`OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url=BASE_URL)` 惰性创建；外层 `tenacity` 重试 3 次指数退避；`chat()` 完成后调用 `record_call(node="chat", ...)`；台账一行一个 JSON，字段：`ts`（ISO 时间）、`node`、`model`、`prompt_sha256`、`output_sha256`、`latency_ms`。不存 prompt/output 原文。

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest src/tests/test_llm.py -v` → PASS

- [ ] **Step 6: Commit**

```bash
git add src/lib/__init__.py src/lib/llm.py src/tests/test_llm.py
git commit -m "feat: DeepSeek 封装与哈希调用台账"
```

---

### Task 2: data_store.py 与案例库结构化转录

**Files:**
- Create: `src/lib/data_store.py`、`src/tests/test_data_consistency.py`、`src/tests/conftest.py`
- Create（数据，不入 Git）: `data/financials.json`、`data/deriv_notes.json`、`data/announcements.json`
- Modify（数据）: `data/companies.json`（追加裕能、万润真实档案，德方仿真条目保留）

**Interfaces:**
- Produces: `load_all(data_dir: str = "data") -> dict`，返回 `{"companies": list, "financials": list, "deriv_notes": list, "announcements": list, "match_results": list}`；conftest 提供 fixture `store`。
- 数据 schema（四个任务共用，单位一律**亿元**）：
  - `companies` 条目：`company_id, company_name, commodity, direction_code, main_business, period, source_type, indicators{A4, B1, B2, B3, C3, C4_years_disclosed, C4_years_required, D1, D2, D3, E1, E2, E3}`（德方条目已有此结构，E 维补仿真值；E1/E2 为行情分位、E3 基差率，案例库共用同一套行情实算——裕能 2025 取 0.186 / 0.176 / -0.04，见方案 §4.9）
  - `financials` 条目：`{company_id, year, revenue_100m, cost_total_100m, gross_margin, debt_ratio, ocf_to_revenue, source_ids: [...], source_type}`
  - `deriv_notes` 条目：`{company_id, year, notional_end_100m, notional_purchased_100m, futures_ratio, source_ids, source_type, zero_disclosed: bool, note}`
  - `announcements` 条目：`{company_id, year, title, filename, type, source_type}`（type ∈ 套保公告/制度/核查意见/年报/专项报告/进展公告）
- C1、C2 **永远现算**，不落库：`C1 = notional_end_100m / cost_total_100m`，`C2 = notional_purchased_100m / cost_total_100m`

- [ ] **Step 1: Write the failing test**

```python
# src/tests/test_data_consistency.py
import math

def test_schema_and_source_ids(store):
    for table in ("financials", "deriv_notes", "announcements"):
        for rec in store[table]:
            assert rec["company_id"] and rec["source_type"]
    for rec in store["financials"] + store["deriv_notes"]:
        assert rec.get("source_ids"), f"{rec['company_id']}{rec.get('year')} 缺 source_ids"

def test_yu_2025_anchor(store):
    # 选样文档 §7 真实值：裕能 2025 期末覆盖率 0.4%、换手覆盖率 4.2%
    cost = next(r for r in store["financials"] if r["company_id"] == "301358.SZ" and r["year"] == 2025)
    note = next(r for r in store["deriv_notes"] if r["company_id"] == "301358.SZ" and r["year"] == 2025)
    c1 = note["notional_end_100m"] / cost["cost_total_100m"]
    c2 = note["notional_purchased_100m"] / cost["cost_total_100m"]
    assert abs(c1 - 0.004) < 0.001 and abs(c2 - 0.042) < 0.005

def test_wanrun_2023_notes_not_applicable(store):
    recs = [r for r in store["deriv_notes"] if r["company_id"] == "688275.SH"]
    y2023 = [r for r in recs if r["year"] == 2023]
    assert y2023 and (y2023[0]["note"].find("不适用") >= 0 or y2023[0]["zero_disclosed"])
```

`src/tests/conftest.py`：fixture `store` 调 `load_all("data")`（session 级）。

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest src/tests/test_data_consistency.py -v` → FAIL（文件/模块缺失）

- [ ] **Step 3: 实现与转录**

`data_store.py`：`load_all` 逐文件 `json.load`，缺文件给空列表不报错。
转录（构建期允许 LLM 辅助 + 逐字引文核验，见设计 §10-3；每条数值必须带 `source_ids`（如 `["301358_2025证券与衍生品投资专项报告_2026-04-23.pdf#p3"]`）和 `source_quote`（原文逐字段摘抄 ≤200 字））：
- **裕能 301358.SZ**：2023—2025 三年。financials 三表数据取自 `定期报告/301358_*` xlsx；C1/C2 分子暂从 `证券与衍生品投资专项报告` PDF 转录（过渡来源，`data_gaps` 注明"正式年报附注待入"）。锚点：2025 年 C1≈0.004、C2≈0.042，转录结果必须落在此锚点附近，否则核对该年专项报告数字。
- **万润新能 688275.SH**：2023—2025。2024/2025 附注五项从 `定期报告/688275_*年度报告.pdf` 衍生品部分转录；2023 记一条 `note: "年报附注栏勾选不适用"`、`notional_*: null`。
- **companies.json** 追加裕能、万润条目（结构同德方条目，`source_type: "REAL"`；`direction_code` 按"主要腿"预填 `INPUT_COST`，M0 核验裕能 2026 公告后回填）。

- [ ] **Step 4: Run test to verify it passes** → PASS

- [ ] **Step 5: Commit**（只含代码与测试；数据文件被 .gitignore 排除属预期）

```bash
git add src/lib/data_store.py src/tests/test_data_consistency.py src/tests/conftest.py
git commit -m "feat: 数据装载与案例库结构化转录（裕能/万润）"
```

---

### Task 3: similarity.py — 门槛与归一化

**Files:**
- Create: `src/lib/similarity.py`
- Test: `src/tests/test_similarity.py`

**Interfaces:**
- Consumes: 无（纯函数）
- Produces:
  - `WEIGHTS`, `BETAS`, `D_SCALE`（常量，值见 Global Constraints；`D_SCALE = {"C1": 0.30, "C2": 0.50}`，其余数值型运行期取案例库极差，极差 0 时回退 `{"B1": 0.10, "B2": 1.0, "C3": 0.30, "C4": 0.10, "D1": 0.15, "D2": 0.05, "D3": 0.05, "E3": 0.05}`）
  - `gate(target: dict, case: dict) -> str`（`"PASS"` / `"G1_FAIL"` / `"G2_FAIL"`；G1 比 `commodity` 同链——v1 判等"碳酸锂"；G2 v1 主要腿判等 `direction_code`）
  - `norm_numeric(x_t, x_c, d) -> float`（`exp(-|x_t-x_c|/d)`；任一 None → None）
  - `norm_ordinal(level_t, level_c, k) -> float`（`1 - |差|/(k-1)`）
  - `norm_percentile(p_t, p_c) -> float`（`1 - |差|`）
  - `coverage_of(scores: dict[str, float|None], betas: dict[str, float]) -> float`（Σβ有值/Σβ全；分母 0 → 0.0）
  - `dim_score(scores, betas) -> float | None`（缺失跳过，`Σ(βi·si)/Σβi` 只对有值求和）

- [ ] **Step 1: Write the failing test**（锚点断言）

```python
# src/tests/test_similarity.py
import pytest
from src.lib.similarity import (gate, norm_numeric, norm_ordinal,
                                coverage_of, dim_score, WEIGHTS, BETAS)

def test_norm_numeric_anchors():
    assert norm_numeric(0.5, 0.5, 0.3) == 1.0
    assert norm_numeric(0.5, 0.8, 0.3) == pytest.approx(math.exp(-1), abs=1e-4)  # 差一个 d ≈ 0.368

def test_norm_ordinal_3level():
    assert norm_ordinal(1, 1, 3) == 1.0
    assert norm_ordinal(1, 2, 3) == 0.5
    assert norm_ordinal(1, 3, 3) == 0.0

def test_gate_rules():
    t = {"commodity": "碳酸锂", "direction_code": "INPUT_COST"}
    assert gate(t, {"commodity": "碳酸锂", "direction_code": "INPUT_COST"}) == "PASS"
    assert gate(t, {"commodity": "铜", "direction_code": "INPUT_COST"}) == "G1_FAIL"
    assert gate(t, {"commodity": "碳酸锂", "direction_code": "OUTPUT_REVENUE"}) == "G2_FAIL"

def test_missing_indicator_reweights():
    # C 维：C1 缺失，C2=0.5(β0.3)、C3=1.0(β0.15)、C4=1.0(β0.15)
    # → (0.3×0.5 + 0.15×1.0 + 0.15×1.0)/(0.3+0.15+0.15) = 0.45/0.6 = 0.75（2026-12-01 修正：原 0.5 系计划算术错误）
    s = dim_score({"C1": None, "C2": 0.5, "C3": 1.0, "C4": 1.0}, BETAS["C"])
    assert s == pytest.approx(0.75)

def test_zero_denominator_coverage_zero():
    assert coverage_of({"C1": None}, BETAS["C"]) == 0.0

def test_weights_pinned():
    assert WEIGHTS == {"A": 0.32, "B": 0.20, "C": 0.28, "D": 0.10, "E": 0.10}
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（文件头注释注明参数来源与"改动须登记版本"）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 相似度门槛与归一化公式"`

---

### Task 4: similarity.py — 红线状态与采纳矩阵

**Files:**
- Modify: `src/lib/similarity.py`（追加）
- Test: `src/tests/test_similarity.py`（追加）

**Interfaces:**
- Produces:
  - `red_line_status(yearly: list[dict]) -> str`（`"hit"/"clear"/"unknown"`；条目结构 `{year, c1: float|None, c2: float|None, zero_disclosed: bool, source_type: str}`；真实零 `zero_disclosed=True` → 该年 c1=0 计；任一年 hit → 整体 hit；全可算且四线未触 → clear；否则 unknown）
  - `adoption_action(band: str, red_line: str) -> str`（高/中相似 × hit → `"反面教材，进 case_records 首位"`；高/中 × clear → `"正面参考，进 case_records"`；高/中 × unknown → `"进 case_records，transfer_boundary 注明质量未定级"`；低相似 → `"行业背景参考"`）
  - `RED_LINES = {"c1_low": 0.01, "c2_low": 0.02, "c1_high": 1.50, "c2_high": 3.00}`

- [ ] **Step 1: Write the failing test**

```python
def test_red_line_rejects_simulated_source():
    yearly = [{"year": 2025, "c1": 0.5, "c2": 1.0, "zero_disclosed": False,
               "source_type": "DEMO_ASSUMPTION"}]
    assert red_line_status(yearly) == "unknown"   # 仿真数据不进红线判定

def test_yu_2025_hit():
    yearly = [{"year": 2025, "c1": 0.004, "c2": 0.042, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "hit"       # C1 0.4% < 1%

def test_wanrun_any_year_hit():
    yearly = [
        {"year": 2023, "c1": None, "c2": None, "zero_disclosed": True,  "source_type": "REAL"},
        {"year": 2024, "c1": 0.14, "c2": 0.60, "zero_disclosed": False, "source_type": "REAL"},
    ]
    assert red_line_status(yearly) == "hit"       # 2023 真实零 → 任一年触线整体 hit

def test_boundary_values_are_clear():
    yearly = [{"year": 2025, "c1": 0.01, "c2": 0.02, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "clear"     # 严格不等式，等于红线值归 clear

def test_all_unknown():
    yearly = [{"year": 2025, "c1": None, "c2": None, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "unknown"

def test_adoption_matrix():
    assert adoption_action("高相似", "hit") == "反面教材，进 case_records 首位"
    assert adoption_action("中相似", "clear") == "正面参考，进 case_records"
    assert adoption_action("高相似", "unknown") == "进 case_records，transfer_boundary 注明质量未定级"
    assert adoption_action("低相似", "clear") == "行业背景参考"
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（比较前 `round(v, 4)`；先 unknown 后 hit 余 clear）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 红线状态与采纳矩阵"`

---

### Task 5: score_match — 单配对编排与排序

**Files:**
- Modify: `src/lib/similarity.py`（追加）
- Test: `src/tests/test_similarity.py`（追加）

**Interfaces:**
- Consumes: Task 2 的 store 结构、Task 3/4 全部函数
- Produces:
  - `score_match(target: dict, case_company: dict, store: dict) -> dict`，返回 `{match_id, gate_result, total_score, band, coverage, indicator_values: {code: {target, case, s, source_ids}}, dimension_scores: {A..E}, red_line_status, action}`；`match_id = f"M-{target_id}-REF-{case_id}-{period}"`。指标缺失两侧任一为 None → `s: None`，`coverage` 全局算。target 的指标从其 `indicators`（companies 条目或表单）取，案例侧 financials/deriv_notes 现算 C1/C2、其余从 companies.indicators 取
  - `rank_matches(matches: list[dict]) -> list[dict]`：剔除 `coverage < 0.6` 的（标 `insufficient: True` 保留在列表尾部）；其余按 反面教材 > 正面参考/未定级 > 行业背景 排序，同级按 total_score 降序
  - `band_of(s: float) -> str`（高相似/中相似/低相似/出局）

- [ ] **Step 1: Write the failing test**

```python
def _target():
    return {"company_id": "300207.SZ", "commodity": "碳酸锂",
            "direction_code": "INPUT_COST", "period": "2025",
            "indicators": {"A4": "主原料", "B1": 0.35, "B2": 130.0, "B3": "混合",
                           "C3": 0.85, "C4_years_disclosed": 3, "C4_years_required": 3,
                           "D1": 0.58, "D2": 0.10, "D3": 0.05,
                           "E1": 0.40, "E2": 0.54, "E3": -0.05}}

def test_score_match_demo_path(store):
    case = next(c for c in store["companies"] if c["company_id"] == "301358.SZ")
    m = score_match(_target(), case, store)
    assert m["gate_result"] == "PASS"
    assert m["coverage"] == pytest.approx(0.88, abs=0.01)  # A3 缺失：4.4/5.0
    assert m["red_line_status"] == "hit"                    # 裕能 C1 0.4%
    assert m["action"] == "反面教材，进 case_records 首位"
    assert m["indicator_values"]["C1"]["source_ids"]        # 每指标带出处

def test_rank_matches_order():
    m_bad  = {"action": "正面参考，进 case_records",       "band": "中相似", "total_score": 0.70, "coverage": 0.9}
    m_worse = {"action": "反面教材，进 case_records 首位",  "band": "高相似", "total_score": 0.80, "coverage": 0.9}
    m_thin = {"action": "正面参考，进 case_records",       "band": "高相似", "total_score": 0.80, "coverage": 0.5}
    ranked = rank_matches([m_bad, m_thin, m_worse])
    assert ranked[0]["action"].startswith("反面教材")       # 反面教材置首
    assert ranked[-1] is m_thin and ranked[-1]["insufficient"] is True  # coverage 不足尾置
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（E 维：`store` 中若有 `market` 表则算 E1/E2 分位与 E3 基差，v1 允许全 None——coverage 已按缺失降级）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 相似度配对编排与采纳排序"`

---

### Task 6: verify.py — 引文核验与数字一致性

**Files:**
- Create: `src/lib/verify.py`
- Test: `src/tests/test_verify.py`

**Interfaces:**
- Produces: `normalize(text: str) -> str`；`verify_quote(quote: str, sources: list[str]) -> bool`；`check_numbers(text: str, allowed: set[str]) -> list[str]`（返回未核验数字列表；`allowed` 是上下文中出现过的数字字符串集合）；`NUMBER_PATTERN`（`\d[\d,，.]*\s*(?:亿|万|元|吨|％|%|手)`）

- [ ] **Step 1: Write the failing test**

```python
def test_verify_quote_rejects_one_char_diff():
    src = ["任一交易日持有的最高合约价值不超过人民币15亿元"]
    assert verify_quote("任一交易日持有的最高合约价值不超过人民币16亿元", src) is False

def test_verify_quote_normalizes_punctuation():
    src = ["额度：不超过15亿元；场所限于境内"]
    assert verify_quote("额度:不超过15亿元;场所限于境内", src) is True

def test_check_numbers_flags_fabricated():
    allowed = {"15", "0.4%", "118"}
    flagged = check_numbers("覆盖率约0.4%，额度15亿元，年营收118亿，另外浮亏2.38亿元", allowed)
    assert "2.38" in flagged and "0.4" not in flagged and "15" not in flagged
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（normalize 只删空白与全半角标点 `，。；：、""''()（）:;`，不做模糊匹配）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 引文逐字核验与数字一致性校验"`

---

### Task 7: ingest.py — 公告语料向量化入库

**Files:**
- Create: `src/lib/ingest.py`
- Test: `src/tests/test_ingest.py`

**Interfaces:**
- Produces: `pdf_to_chunks(path: str, chunk_chars: int = 600, overlap_chars: int = 70) -> tuple[list[dict], list[dict]]`（块列表 + 缺口列表；块 `{text, page_start, page_end, chunk_id}`；缺口 `{type: "scanned_pdf", file}`）。常量注释注明：600/70 字符为 512/50 token 的工程近似（中文 ≈1.2 字/token）。`ingest_all(pdf_dir_by_company: dict[str, str]) -> dict`（ChromaDB 持久目录 `vector_store/`，collection `announcements`，metadata：company_id/filename/pages/chunk_id，id = `sha1(company_id+filename+chunk_id 前12位)`；返回 `{indexed: n, gaps: [...]}`）

- [ ] **Step 1: 前置环境**

```bash
ollama list                 # 应见 bge-m3:latest（负责人 2026-12-01 指定，已安装）
pip install chromadb        # requirements.txt 已含
```

- [ ] **Step 2: Write the failing test**（分块纯函数 + 扫描件缺口；嵌入测试 `skipif` ollama 不可用）

```python
def test_chunks_overlap():
    text = "字" * 1500
    chunks, gaps = pdf_to_chunks_text(text, "f.pdf")   # 纯文本入口便于测试
    assert len(chunks) >= 3
    assert chunks[1]["text"][:70] == chunks[0]["text"][-70:]  # 相邻块重叠 70 字

def test_scanned_pdf_becomes_gap(monkeypatch):
    monkeypatch.setattr("src.lib.ingest._extract_text", lambda p: "")
    chunks, gaps = pdf_to_chunks("dummy.pdf")
    assert chunks == [] and gaps[0]["type"] == "scanned_pdf"
```

- [ ] **Step 3: Run** → FAIL
- [ ] **Step 4: Implement**（`_extract_text` 用 pdfplumber 逐页拼接；嵌入用 `ollama.Client().embeddings(model="bge-m3:latest", prompt=text)`，断言返回维度 1024；ollama.exe 在 `%LOCALAPPDATA%\Programs\Ollama\`，Git Bash PATH 不含，必要时全路径调用）
- [ ] **Step 5: Run** → PASS
- [ ] **Step 6: 真实语料入库（手动步骤，结果可查）**

```bash
python -c "from src.lib.ingest import ingest_all; r = ingest_all({'301358.SZ': '../RiskCase/01_原始资料/公司公告', '688275.SH': '../RiskCase/01_原始资料/公司公告'}); print(r)"
```
Expected: `indexed ≥ 50`（两公司公告 PDF），`gaps` 列出扫描件；`python -c` 查询"碳酸锂 套保额度"能返回带 metadata 的块。

- [ ] **Step 7: Commit** — `git commit -m "feat: 公告语料分块嵌入与向量库入库"`

---

### Task 8: retrieval.py — 路由与两路检索

**Files:**
- Create: `src/lib/retrieval.py`
- Test: `src/tests/test_retrieval.py`

**Interfaces:**
- Consumes: Task 2 `store`、Task 7 的 ChromaDB collection（可注入测试替身）
- Produces:
  - `route_question(q: str) -> str`，关键词表：`相似|可比|参照|像不像 → "similarity"`；`行情|价格|涨|跌 → "market"`；`覆盖率|套保|期货|名义|额度 → "hedge"`；`主营|全称|证券代码|档案 → "profile"`；其余 `"general"`
  - `retrieve(question: str, store: dict, collection=None, k: int = 5) -> list[dict]`，hit 结构 `{text, source_id, source_type}`；`source_id` 形如 `financials:688275.SH:2025`、`announcements:688275.SH:文件名#chunk3`；两路合并按 source_id 去重，总量上限 8；`collection=None` 时仅结构化路

- [ ] **Step 1: Write the failing test**

```python
def test_route_classes():
    assert route_question("万润和裕能像不像") == "similarity"
    assert route_question("碳酸锂价格涨了怎么办") == "market"
    assert route_question("万润的期末覆盖率是多少") == "hedge"
    assert route_question("德方纳米的主营是什么") == "profile"
    assert route_question("帮我看看这个案例") == "general"

def test_structured_retrieve_hits_company(store):
    hits = retrieve("万润的期末覆盖率是多少", store)
    assert any("688275" in h["source_id"] for h in hits)
    assert any(("覆盖率" in h["text"]) or ("名义" in h["text"]) for h in hits)

def test_vector_path_passthrough(store):
    class FakeCol:
        def query(self, **kw):
            return {"documents": [["块文本"]],
                    "metadatas": [[{"company_id": "301358.SZ", "filename": "a.pdf", "chunk_id": "c1"}]],
                    "ids": [["announcements:301358.SZ:a.pdf#chunk1"]]}
    hits = retrieve("套保额度", store, collection=FakeCol())
    assert any(h["source_id"].startswith("announcements:") for h in hits)
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（结构化路：问题中识别公司名/代码 → 命中该公司的 companies/financials/deriv_notes 记录渲染成一行文本；未识别公司 → 空 + 缺口提示）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 规则路由与两路检索"`

---

### Task 9: analyze.py — 表单分析流

**Files:**
- Create: `src/lib/analyze.py`
- Test: `src/tests/test_analyze.py`

**Interfaces:**
- Consumes: Task 5 `score_match`/`rank_matches`、Task 6 `check_numbers`、Task 1 `chat`
- Produces:
  - `class CompanyForm(BaseModel)`：`company_id: str, company_name: str, main_business: str, direction: Literal["买入","卖出"], lithium_dependence: Literal["主原料","辅料之一","边缘"], lithium_cost_ratio: float, revenue_100m: float, cost_total_100m: float, procurement_mode: Literal["长协为主","混合","散单为主"], notional_end_100m: float | None, notional_purchased_100m: float | None, futures_ratio: float | None, hedge_years_disclosed: int | None, hedge_years_required: int = 3, debt_ratio: float, gross_margin: float, ocf_to_revenue: float, as_of: str`
  - `judge_exposure(form) -> dict`：`direction_code`（买入→`INPUT_COST`）、目标自身 `red_line_status`（真实/自报数据可算则判，否则 unknown——设计 §10-1）
  - `build_advice_prompt(analysis: dict) -> str`（纯函数，测试钉内容）
  - `run_analysis(form: CompanyForm, store: dict, llm=chat) -> dict`：`{exposure, matches, referenceable, not_referenceable, advice, data_gaps}`；advice 经 `check_numbers` 校验，未核验数字在 advice 尾部标注

- [ ] **Step 1: Write the failing test**

```python
def test_form_rejects_bad_direction():
    with pytest.raises(ValidationError):
        CompanyForm(**{**base_form(), "direction": "套利"})

def test_judge_exposure_direction_and_redline():
    exp = judge_exposure(CompanyForm(**base_form()))
    assert exp["direction_code"] == "INPUT_COST"

def test_advice_prompt_carries_rules_and_details(store):
    analysis = {"exposure": {"direction_code": "INPUT_COST"},
                "matches": [score_match(_target(),
                            next(c for c in store["companies"] if c["company_id"] == "301358.SZ"),
                            store)]}
    prompt = build_advice_prompt(analysis)
    assert "若" in prompt and "则" in prompt        # 条件句式要求
    assert "DEMO_ASSUMPTION" in prompt               # 虚拟数据提及要求
    assert "indicator_values" in prompt              # 结构化明细随 prompt 传入

def test_run_analysis_flags_fabricated_number(store):
    fake_llm = lambda messages, **kw: "建议参照裕能的披露形式，额外可考虑融资 500 亿元"  # 500 不在明细
    result = run_analysis(CompanyForm(**base_form()), store, llm=fake_llm)
    assert result["advice"].find("未核验") >= 0      # 数字一致性拦截生效
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**（advice 的 `allowed` 数字集合 = 表单数值 + 全部 match indicator_values 数值的字符串形式）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 表单分析流与建议生成"`

---

### Task 10: qa.py — 八步问答流

**Files:**
- Create: `src/lib/qa.py`
- Test: `src/tests/test_qa.py`

**Interfaces:**
- Consumes: Task 8 `retrieve`/`route_question`、Task 6 `verify_quote`/`check_numbers`、Task 1 `chat`
- Produces: `answer(question: str, store: dict, collection=None, llm=chat) -> dict` → `{answer, sources: [source_id...], data_gaps: [...]}`。八步：路由 → 检索 → 上下文（每段 `[来源: source_id]` 前缀，截断至 6 段）→ LLM（system 四铁律：只依据资料/引用逐字/缺答"暂无数据"/声明仿真）→ 引文核验（回答中引号内片段对 hits 逐字命中，不命中剔除并在 gaps 记"未核验引文"）→ 数字一致性 → 缺口 → 台账（`record_call(node="qa")`）

- [ ] **Step 1: Write the failing test**

```python
def test_answer_structure_and_sources(store):
    fake = lambda m, **kw: "万润新能2025年附注显示有衍生品名义金额。\"引文测试\""
    r = answer("万润的套保情况", store, llm=fake)
    assert set(r) == {"answer", "sources", "data_gaps"}
    # FakeLLM 的引文不在资料里 → 被剔除并记缺口
    assert any("未核验引文" in g for g in r["data_gaps"])

def test_no_company_matched_yields_gap(store):
    r = answer("今天天气如何", store, llm=lambda m, **kw: "暂无数据")
    assert any("暂无" in g or "识别" in g for g in r["data_gaps"])
```

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: Commit** — `git commit -m "feat: 八步问答流"`

---

### Task 11: cli.py 与欣旺达端到端演示

**Files:**
- Create: `src/lib/cli.py`、`data/demo_form.yaml`
- Test: `src/tests/test_cli.py`

**Interfaces:**
- Consumes: Task 9 `run_analysis`/`CompanyForm`、Task 10 `answer`、Task 2 `load_all`
- Produces: `main(argv: list[str] | None = None)`；子命令 `analyze <form.yaml>`（打印：敞口判断 → 可参照/不可参照清单（含反面教材理由）→ 建议 → 缺口声明）、`ask "<问题>"`、无参数进入 REPL（`问> ` 提示，`exit` 退出）

- [ ] **Step 1: Write the failing test**（`main(["analyze", "data/demo_form.yaml"])` 用 `capsys` 断言输出含"INPUT_COST"、"反面教材"或"正面参考"、"缺口"；`main(["ask", "万润和裕能像不像"])` 断言输出非空且含"来源"）

- [ ] **Step 2: Run** → FAIL
- [ ] **Step 3: Implement `cli.py` 与 `data/demo_form.yaml`**（欣旺达档案：真实字段来自电池厂核验文档，缺失字段标 `demo_assumption: true` 并注明；YAML 顶层 `user_provided: true`）
- [ ] **Step 4: Run** → PASS
- [ ] **Step 5: 端到端人工验证**

```bash
python -m src.lib.cli analyze data/demo_form.yaml
python -m src.lib.cli ask "万润和裕能的风险像不像？能参照谁？"
```
Expected: 分析报告完整四段；问答带来源与缺口声明；`logs/llm_calls.jsonl` 有新行。

- [ ] **Step 6: Commit** — `git commit -m "feat: CLI 壳与欣旺达端到端演示路径"`

---

## 后续计划（不在本计划内）

- **Plan B（M3 Web 前端）**：Next.js 15 + Tailwind + shadcn/ui 三页（资料表单、分析报告、问答），桥接方式依本计划产出的引擎接口在 Plan B 开工时定
- M4 演示打磨（欣旺达演示脚本、反面教材措辞）随 Plan B 收尾
