# 套期会计 DerivativesBundle 实施计划

> **For agentic workers:** Execute in this session using superpowers:executing-plans and superpowers:test-driven-development.

**目标**　保留 V1 的 DerivReport 产物，给套期会计增加一份同代次的合成期货交付包。

**设计**　[系统联调交付设计](../specs/2026-12-04-derivatives-bundle-integration-design.md)。按最新确认，新的联调入口交给 D，C 继续消费 V1 通道的产物。

## 期货成功样例和交付入口

- [x] 在 `仿真数据/test_hedge_accounting_bundle.py` 通过实际 CLI 验证独立文件、两侧估值、90／20／70 吨数量勾稽、10 吨已有保护、40 吨指定量和重试一致性。用错代次、缺估值、同目录冲突验证阻断。先运行测试并观察缺少入口导致的失败。
- [x] 新增 `仿真数据/hedge_accounting_fixture.json` 保存合成 A 包、指定记录、模拟成交与估值检查点及独立答案。复用原有 `单企业业务基线.json`，给基座提供可传入的案例与 A 包参数。
- [x] 新增 `backend/app/derivative/hedge_accounting_bundle.py` 组装 v2 信封、D 所需字段和核验记录，使用现有敞口、期货盯市和独立误差检查逻辑。
- [x] 新增 `仿真数据/run_hedge_accounting_bundle.py` 校验案例、运行期货样例、原子发布 `DerivativesBundle.json`，向基座返回文件 SHA-256 和包编号，同目录同内容可重试。
- [x] 跑定向用例及现有验证。对照 V1 验证原有报告样例和运行输出，记录任何波动字段和实际下游验证边界。

## 验证记录

- 后端 390 项和仿真 154 项通过。套期会计的 13 项定向用例包含在仿真测试内。
- V1 与当前工作区使用同一输入字节重跑纯仿真及混合仿真。两种模式的 `计算结果.json`、`选品说明.md` 和 `输入快照.json` 逐字节一致，`运行记录.json` 结构一致。现有基座合成链语义检查通过，并拒绝了旧代次输入。
- 本地环境缺少 `jsonschema`，基座的完整测试文件未能导入。D 的实际消费验收需要 D 的联调入口。
