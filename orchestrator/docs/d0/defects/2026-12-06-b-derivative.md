# Defect 单：Derivative（B）——交付形态与服务壳

> 提出方：D｜基座集成，2026-12-06（四 agent 拼装·收货核验）。
> 收件方：B｜Derivative 负责人。
> 依据：M1-FROZEN.md；包 `四个agent/derivative agent/`（收货核验记录：v2.0.1 补丁实现完整、402 项回归对得上交付记录——**技术质量核验通过**，本单不含代码缺陷）。
> 性质：**不阻塞联调**。基座第一版走你的批脚本产物（`仿真数据/run_hedge_accounting_bundle.py`）+ 基座读取适配；本单列的是联调稳定运行所需的引擎侧项，由 B 排期。

## DEF-B1：交付形态为交互批脚本，无常驻服务接口

**现状**：主入口 `run_derivative.py` 为交互菜单（选项 2"真实数据尚未接通"）；Web 面为 `frontend/serve.py`（:8765，仅驱动同一 v2.3 仿真）。产物落 `runtime/` 目录。

**影响**：基座 worker 无法以服务方式触发 Derivative 计算，只能以 subprocess 调批脚本并扫描产物目录——脆弱（目录约定、超时、失败信号都没有契约化）。

**修复要求（联调稳定版）**：提供最小 HTTP 服务壳（或 CLI 单命令非交互模式），满足：
1. `POST /derive`：入参 `{task_id, generation_id, case_bundle_path}` → 同步或任务化执行 → 返回 `{derivatives_bundle_path}`；
2. 失败返回结构化错误（非 0 退出码 + stderr 摘要即可，第一版不要求 JSON）；
3. 产物文件名带 `task_id` + `generation_id`（现 `HEDGE_ACCOUNTING_{identity}` 命名保留，附映射即可）；
4. **引擎逻辑零改动**——壳只做编排与产物定位，与 RiskCase 的"三替换点"同一纪律。

**验收**：基座以两组合成输入（全产品正例 / 停估样例）调用，产物过 `m1_contract.validate_m1_bundle`。

## DEF-B2：`.env` 含有效凭据随包流转（纪律提醒，用户已裁定不轮换）

**现状**：包内 `.env` 含真实 DeepSeek key（明文）。该包经微信/移动介质多次流转。

**处置**：基座集成负责人 12-06 裁定**轮换撤销、key 维持使用**——记录在案，风险自担范围以包流转范围为界。联调纪律（D 侧执行）：key 一律环境变量注入、不进任何仓库/交付物/聊天；B 侧后续出包请沿用 `.gitignore` 行为并增加出包前 `.env` 剔除自检。

## DEF-B3：DerivativesBundle 需 schema 1.0 版产物（全链一致版本贯通前置，2026-12-07 追加）

**背景**：A 的 agent 完整包（`SYN_TASK_001` / `SYN_COMPLETE_GENERATION_002`，schema 1.0，已验收全绿）需要配对的 DerivativesBundle 才能走 assembly 配对流水线；现产物 `HEDGE_ACCOUNTING_*` 为 schema 2.0（v2 链 + 会计适配用），代次也不同（001）。

**要求**：出一份 schema 1.0 的 DerivativesBundle（冻结契约信封：exposures 含 locked/open 拆分与 `unreconciled_quantity=0`、proposals 带 contract_terms 七字段、model_runs CHECKED + instrument_fv/hedged_pv），`task_id=SYN_TASK_001`、`generation_id=SYN_COMPLETE_GENERATION_002`、`case_bundle_id` 指向 A 包 `bundle_id`、`as_of=2025-12-31`（资料基准日）。

**验收**：与 A 包一起过 assembly 五道门禁（`BUNDLE_GENERATION_MISMATCH`/`BUNDLE_TASK_MISMATCH`/`BUNDLE_SCHEMA_VERSION`/`CONTRACT_VIOLATIONS` 全零）。

## DEF-B4：行情快照文件按 `market_snapshot_id` 导出（2026-12-07 追加，DerivReport DEF-C3 前置）

**背景**：C 修完 DEF-C2/C1 后发现 v1 信封只有 `market_snapshot_id` 引用、无快照对象，报告 S08–S10（建模/定价/Greeks）无数字输入。裁定：方案 A——按快照 ID 索引的独立文件，数据归属 B。

**要求**：导出 `market-snapshot_SYN_HEDGE_ACCOUNTING_MARKET_END_V1.json`：`snapshot_id`、`as_of`、spot/期货价、隐含波动率、价格序列（≥21 点，源自你夹具现成行情数据）、`classification: SYNTHETIC_TEST_ONLY`。若夹具未算 Greeks，可顺带补一个 Greeks ModelRun（否则 S10 允许 GAP，owner=Derivative）。附 SHA-256。

**验收**：C 在 DEF-C3 中按 ID 读取成功，S08/S09 出正文章节。

## DEF-B5：DEF-B3 产物的 QUANTIFIED ModelRun 缺 `instrument_fv`/`hedged_pv` 命名字段（2026-12-07 追加）

**现象**：真实配对导入会计后，审批通过，但有效性测试/生成凭证被 fail-closed 正确拒绝——会计要求 `model_runs[].results` 含 **`instrument_fv`**（工具现值，你的 `variation_present_value`=400,000 CNY 可映射）与 **`hedged_pv`**（被套期项目现值变动，按对冲方向取反或独立计算），现产物只有 `variation_present_value` 一个键。

**要求**：QUANTIFIED 分支挂载的 ModelRun `results` 增补这两个命名键（值可由盯市现值推导，推导规则写进产物说明）；units=CNY。

**验收**：重出产物 → 会计重导 → 审批 → 有效性测试 200 → 凭证生成 201 → 凭证复核 200（D 侧代跑回执）。

## DEF-B4 修订（2026-12-15，DerivReport 对 ID 对齐的 fail-closed 判断正确）

原快照文件 `snapshot_id = SYN_HEDGE_ACCOUNTING_MARKET_END_V1`（v2 体系命名）与 v1 配对包内 `model_runs[].market_snapshot_id`（`SYNTHETIC-MARKET-SNAPSHOT-1` / `DEF-B3-SYNTHETIC-MARKS-001`）不一致。**修订要求**：快照文件按 v1 配对包（`DerivativesBundle_…_002_all-products.json`）内实际引用的 `market_snapshot_id` 对齐索引（允许一个文件含多个按 ID 索引的快照条目），内容不变。**DerivReport 侧已裁定：ID 对齐前快照不并入 S08–S10 取值（fail-closed 正确）**。修订件随 MANIFEST 交付，D 即转发 C。

## 附：收货核验正面记录

- v2.0.1 补丁五项语义（情景判定绑定、汇总腿 UNKNOWN、行情锚定、conflict_details、content_hash）代码与测试齐备，`validate_m1_bundle` 入口可用；
- `run_hedge_accounting_bundle.py` 产物（exposures 90/20/70/10/指定 40 吨 + QUANTIFIED + CHECKED ModelRun）与基座会计阶段消费格式对得上；
- 数据三级标注（REAL / DEMO_ASSUMPTION / SYNTHETIC_TEST_ONLY）清晰；
- 行情数据冲突（`reference_spot=100,000` vs 报告方 `156,900/161,740`）已由 A《数据归一说明》登记，联调数据对齐按归一包分轨，不重复开单。
