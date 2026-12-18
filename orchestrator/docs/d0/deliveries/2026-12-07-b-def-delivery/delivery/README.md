# Derivative B 联调交付

## 产物生成说明

本批处理从随包的 `A-bundle-reference.json` 原样取得 M1 `1.0` 信封和风险路径。版本化的 `fixtures.json` 冻结了合成数量、旧夹具出处及摘要，以及本轮合成合约和行情。旧 2030 年合成台账只用于复验数值来源和原批处理结果。本轮 2025-12-31 的合成行情由本轮夹具明确给定。全产品夹具保留已通过结构检查的 57 个产品结构，只有期货合成分支调用现有确定性盯市计算并完成独立数值核对。其他分支保持停估。停估夹具保留一条有七项条款的期货方案，模型运行列表为空。两包均标为 `SYNTHETIC_TEST_ONLY`。

## 服务启动

从解压后的 `for-B` 交付根目录运行以下命令。若目录位于 Derivative 仓库下，可省略 `--project-root`。

```powershell
python -B -X utf8 delivery/derivative_service.py --port 8766 --project-root 'D:/path/to/derivative-agent'
```

默认地址为 `127.0.0.1:8766`。输入文件须对服务进程可读，默认根目录为当前交付根中的 `for-B` 内容。部署时可用 `--input-root` 配置基座与 Derivative 共享的输入目录。服务及 CLI 发布文件于 `delivery/generated`，同一输入重试可复用相同文件。服务和 CLI 共享适配批处理，调用既有期货或停估批处理做合成结构复验，并复用既有引擎和文件发布函数。原有 `run_derivative.py` 仍可照常使用。

```powershell
$request = @{
  task_id = 'SYN_TASK_001'
  generation_id = 'SYN_COMPLETE_GENERATION_002'
  case_bundle_path = (Resolve-Path -LiteralPath 'A-bundle-reference.json').Path
}
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8766/derive' `
  -ContentType 'application/json' -Body ($request | ConvertTo-Json -Compress)
```

全产品正例使用随包的 `A-bundle-reference.json`。停估样例将 `case_bundle_path` 改为 `delivery/suspended-case/CaseAnalysisBundle.json`，旁置 `derive-profile.json` 选择停估分支。两份 A 包字节完全相同。A 原件的副本须随附 `derive-profile.json`，其 `profile` 取 `all-products` 或 `valuation-suspended`，基座应按用例隔离目录。成功消息给出 `derivatives_bundle_path`。无效请求或越界路径返回 HTTP 400，文件不存在返回 404，任务或代次冲突返回 409，输入验收失败返回 422，写入失败返回 500。

## CLI 与复验

```powershell
python -B -X utf8 delivery/derive_v1.py --case A-bundle-reference.json --profile all-products --project-root 'D:/path/to/derivative-agent'
python -B -X utf8 delivery/derive_v1.py --case delivery/suspended-case/CaseAnalysisBundle.json --project-root 'D:/path/to/derivative-agent'
python -B -X utf8 contract-check/check-def-b3.py delivery/generated/DerivativesBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002_all-products.json A-bundle-reference.json
python -B -X utf8 contract-check/check-def-b3.py delivery/generated/DerivativesBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002_valuation-suspended.json A-bundle-reference.json
python -B -X utf8 delivery/derive_v1.py --verify-only delivery/generated/DerivativesBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002_all-products.json
```

两份正向产物均应打印 `ALL GATES PASS`。`--verify-only` 另外检查内容哈希、数量勾稽和合同七字段，可对停估文件执行同样命令。运行完整服务测试时将交付根放在该仓库下，再运行 `python -B -X utf8 -m unittest discover -s delivery -p 'test_def_b.py' -v`。本版 40 吨的 `contract_terms.notional` 是实物数量，单位为 `tonne`。这是本次冻结 1.0 联调口径。套期会计 2.0 独立接口里的同名字段仍按其原接口定义处理。

两个 N0 负例在 `delivery/negative-fixtures`。RV-11 使用缺 `SCN-` 记录的 `STRESS_TEST` 请求。RV-12 提供故意注入方向冲突的 B 包和预置 `SUCCESS` 的报告侧测试条件。RV-12 已经基座随附的跨包检查器拦截，报告侧运行状态见 [交付回执](receipt.md)。

压缩包的 `MANIFEST.sha256` 相对解压根目录。若直接从原始任务目录复验，则从 `for-B` 根目录读取 `delivery/MANIFEST.sha256`。本地服务不需 API 凭据。
