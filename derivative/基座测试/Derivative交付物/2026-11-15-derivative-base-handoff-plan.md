# Derivative 基座交付可执行部分 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付当前无需企业或市场输入即可核验的 Derivative 锁价门槛、产品状态决定、期货独立现金流基准和如实列明依赖的交付说明。

**Architecture:** 不构造 RiskCase 包或市场观测；锁价计算是独立纯函数，只给未定价业务量上界，绝不称为净敞口。产品目录保持 `PLANNED`。已有期货结算纯函数的手算恒等式作为独立基准，不把数学测试升格为企业回测。正式 v2 包与模型运行待契约及输入完成后另行接线。

**Tech Stack:** Python 3.13、`unittest`、Markdown。

**Spec:** `docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md`；`基座测试/00_给三位负责人_确认与交付总说明.md`。

## Global Constraints

- 不删除文件；不更改工作区原有未提交文件。
- 不生成企业、行情、模拟 RiskCase 包或压力结果；只使用无身份、无市场观测的数学常量与纯结构规则。
- 未取得逐项来源权限、正式输入与独立验证前，不产生企业适用量化结论；所有产品/模型仍为 `PLANNED`。
- 本轮在现有 `derivative-foundation` 工作区新建文件；其他已有未提交代码保持原样。

## Review Focus

- 原始数量未知时不能得到零敞口。
- 已锁价数量超过总量时不能得到负的未定价量。
- 单位不一致时不能相减。
- 100 中锁价 60 得到的 40 只是未定价业务量，不是净敞口或套保量。
- 期货手算基准不能误写成真实市场回测。

---

### Task 1: 逐笔锁价数量门槛

**Files:**
- Create: `backend/app/derivative/exposure_quantity.py`
- Create: `backend/tests/test_derivative_exposure_quantity.py`

**Interfaces:**
- Consumes: 明确单位、原始业务数量及已锁价数量；各数量可为 `None` 表示未知。
- Produces: `partition_unfixed_quantity(total: float | None, locked: float | None, *, total_unit: str | None, locked_unit: str | None) -> QuantityPartition`。结果包含 `status`、`unfixed_quantity`、`unit`、`gap_codes`，且不含净敞口或推荐套保量。

- [x] 写测试：100/60 返回 40；缺数量返回 `INPUT_GAP` 且数值为 `None`；负值、锁价大于总量、单位不一致拒绝。
- [x] 运行单文件测试，确认因函数不存在而失败。
- [x] 实现最小纯函数及不可变结果。
- [x] 运行单文件与全套 Derivative 测试。

### Task 2: 可审阅的产品与期货基准记录

**Files:**
- Create: `基座测试/Derivative交付物/2026-11-15-Derivative产品决策与期货基准.md`

- [x] 从现有产品、模型与适用目录读取全部状态；记录任何 `SUPPORTED`/`ENABLED` 的实际结果，不能按假设填写。
- [x] 把 `test_derivative_pricing_futures.py` 的无量纲逐日现金流手算写成基准，注明测试输入、期望和限制。
- [x] 将回测所需输入字段与当前缺口单列，不造历史序列或企业事实。

### Task 3: 停估验收卡及交付说明

**Files:**
- Create: `基座测试/Derivative交付物/2026-11-15-Derivative停估验收卡.md`
- Create: `基座测试/Derivative交付物/DELIVERY.md`
- Modify: `基座测试/Derivative交付物/2026-11-15-Derivative致基座负责人_契约确认与交付依赖.md`

- [x] 用不含企业与市场值的字段状态写停估验收卡：数量、期限、定价、来源权限、方向冲突、模型路线分别列预期状态与补数定位。
- [x] 逐项对照基座 C 任务卡，在 `DELIVERY.md` 标注已交付、部分完成、无法完成的确切理由与 A/D/B 交接事项；区分已有数学工具和未实现的完整链路。
- [x] 核对文件引用、`git diff --check`、全套 Derivative 测试输出和未改动的工作区文件。

**执行记录：** 先运行新测试，观察到 `ModuleNotFoundError: app.derivative.exposure_quantity`；新增最小纯函数后，4 项新测试通过。复查时补充空白单位用例，先观察到错误抛出，再修订为 `INPUT_GAP`。最终 `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -q` 输出 `Ran 209 tests`、`OK`。`py_compile`、v2 JSON 解析、`git diff --check` 均退出 0。既有未提交文件未改动；本轮交付文档随后逐文件移入 `基座测试/Derivative交付物/`，新文件仍在工作区，未作为 M2 冻结版本发布。
