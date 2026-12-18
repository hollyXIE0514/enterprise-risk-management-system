# 第 7 批：数量及运营结构的隔离路径账本

本批的 7 个结构与 `docs/d0/commodity-product-matrix.json` 的 `0.1.0-draft` 对应：`ACCUMULATOR`、`DEACCUMULATOR`、`TARGET_REDEMPTION`、`SWING`、`FLEXIBLE_DELIVERY`、`STORAGE`、`TOLLING`。`operational_family_cases.py` 保存同一合成主体、同一业务基线引用和明确虚构的三期条款及价格路径。`operational_family_test.py` 独立写死逐期数量、现金流、折现和终值答案，不调用运行器生成预期值。

`operational_family_runner.py` 仅重放冻结路径与已锁定提名：数量结构先检查敲出，再确定不利价格倍数义务，再检查目标；摆动与弹性交付核对逐期及总量；储运核对注采速率、库存容量及终值；tolling 核对提名、原料库存、处理容量、产出率及终值。字段缺失、权限或来源不符、存续状态缺失、提名越界、期末约束不满足时返回 `INPUT_REJECTED`。结果始终标记 `SYNTHETIC_TEST_ONLY`，模型目录状态保持 `PLANNED`。

这些结果是给定事后路径上的现金流和折现金额，**不是交易时公允价格**。尚未完成从 `全产品输入/` 的 7 份结构样例到可运行条款的映射、动态提名最优策略、经独立验证的随机模型、真实市场输入、企业净损益或正式 `ModelRun` / `DerivativesBundle`。因此本批仅达到隔离路径账本的局部验证，不能判定 7 个结构已通过计划要求的完整仿真定价门槛，更不能提升生产支持状态。

运行：`python -m unittest discover -s 仿真数据 -p operational_family_test.py -v`。
