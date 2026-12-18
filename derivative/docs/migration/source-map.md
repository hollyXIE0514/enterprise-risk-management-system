# Derivative 项目迁移来源表

> 复制日期：2026-11-08。内嵌来源仓库：`00_共同资料/项目代码与文档`，分支 `team-handoff-2026-11-05`，提交 `c013fa588bf590b8d46df3d9dcd86baaf4a39c60`。风险诊断职责补充来自当前目录同名交接文件。

下列哈希对应迁入当时的原文快照；当时的 v2 `exposures[]` 生产者定义与职责补充存在冲突，复制不代表契约冻结。

2026-11-08 后续修订：上表哈希记录**迁入当时**的原文，不代表当前根目录文件仍与来源仓库逐字相同。当前草案已将上游 `exposure_inputs[]` 与下游 `exposures[]` 分开；跨负责人评审仍未完成，具体变更见[敞口职责对齐计划](../superpowers/plans/2026-11-08-exposure-ownership-alignment.md)。

| 新根目录路径 | 来源 SHA-256 |
| --- | --- |
| docs/d0/agent-bundles.v1.schema.json | 8c3bf92e7d6a54fa6951ef3be499c271638f08f4b6bbffd9698a7519c823be5b |
| docs/d0/agent-bundles.v2.schema.json | 877fd61f8c43130c90f3fb6c3d419fdd42f5e500766ec388c3d6c83f728fa162 |
| docs/d0/commodity-model-applicability.json | 8498458d77149467806ef2d0f0b8bb307b5904567a40d10fd1786ab52e82e26b |
| docs/d0/commodity-pricing-model-catalog.json | 2e8f51267c9b0440ae61564a8b43a47aa8860ba477cbf62725b151016ee992c4 |
| docs/d0/commodity-pricing-tools.md | d438b0b814abedc5f3a089a9cddf85870e9508269a8ea260acd4837a023b612e |
| docs/d0/commodity-product-matrix.json | 4da7ae8a4bbd386e6c9dd33887c66d2dea534c79056d270e66dcd1499b3a4d6d |
| docs/d0/commodity-product-readiness-matrix.md | caba4e16cd927c6f74315fee881c98b1df8647f325e9150865bc10a8deaa34e2 |
| docs/d0/commodity-term-event-spec.md | daa5ca68156c669c9088a13393e04ae614c136557df9715c80ae01e6febf8c1c |
| docs/d0/contracts.md | 77db98b08e102f591727f48136ad09437e33d3606e0485d709790901adebd29e |
| docs/d0/derivative-calculation-checks.md | f1cb53c33fc6eece9dd7e035191b99cc14f973483bade05db702721c7caaccc0 |
| docs/d0/derivative-contract-completeness.json | d6d2311ea425a3aed353dc06d4dad6ae8bd2d0763d077215cb9656078dc83e51 |
| docs/d0/derivative-contract-handoff.md | 9430748b4ddc1ad21aad51c41e89e0665fc7a0d3c834e587fbd478485a64a2bd |
| docs/d0/derivative-input-field-dictionary.md | c85fa14fa7ca4954a62e80cc3c66dd07e74fda8a1b6f656f60f48d395c275dfa |
| docs/superpowers/plans/2026-11-07-commodity-pricing-engines.md | 395c339ce821adab50d974ae388d3dc5da85b99a5f1096b640f033c97f0e85c2 |
| docs/superpowers/plans/2026-11-07-derivative-input-contract.md | ef091715ed80187e2ae122e9cbe26a74c73522b4afacb13cd45e4f9773a1d757 |
| docs/superpowers/plans/2026-11-07-derivative-selection-integration.md | 1db7fce50591ea887466290d3bd43c0a4ef0fef5b5f383eda92164400054ccfd |
| docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md | 86dfc4f8eb7fa74507a475985ea4e9868eb9bd10ae49944104a218968a9ea0d3 |
| docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md | d14d5965be04c7e493c449b4d89163322ff297a1669e66e41706032f54b802f3 |
| docs/superpowers/specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md | ef5d5d6b8909a5d478ff4f80ee49e60d020dbe7230b244d3fd4cdd84924f9c13 |
| docs/team/2026-11-07-RiskCase交付Derivative输入清单.md | 0af458a6d75f007ad139c18844a0b2e9adae7a1aa827ec6591e90b5e81916283 |
| docs/team/2026-11-07-RiskCase交付Derivative字段与口径.md | 23172902780aa9b09f9f610af68aef8d9567310565e076afb576872b95de54bc |
| GLOSSARY.md | f7d242d2d9bd877b277d90af7188debba0852670753ae349cff032446fd6ea76 |

除风险诊断职责补充外，来源路径均为内嵌仓库中的同名相对路径。旧交接目录继续保留，不在本次迁移中删除。

部分历史文档仍引用未迁入的系统资料或旧演示样例；这些链接是原始快照的历史引用，不是新项目的运行依赖。根目录 README 与 AGENT 只链接已迁入的权威文件。

## 纯计算模块与测试

以下文件从同一来源提交逐项复制，未改动内容。

| 新根目录路径 | 来源 SHA-256 |
| --- | --- |
| backend/app/__init__.py | 1197857836c0042013ae5b2318bb464bdf937a669b1768bee372ecc0cdc0f244 |
| backend/app/derivative/__init__.py | acd039a29ca82648ab12aaf3dbceedaf83822fca69666ff6ddb374eac37377ce |
| backend/app/derivative/pricing_analytic.py | f3b2a33db92d05415baf0a77693998300a35d17d009503495a9231538d96c3e2 |
| backend/app/derivative/pricing_linear.py | a876a45c5797f633efffeabd93591a37eb4703243c2aa754944603a825a8f372 |
| backend/app/derivative/pricing_tree.py | e70ac3eba981c5a8f721c507a4b957007e7d4b16664af3374629a273a3b2cc68 |
| backend/app/derivative/pricing_combinations.py | 6c441d00b96211265d47245737877aa570118cc8f26637419e33ac01c490d194 |
| backend/app/derivative/pricing_strategies.py | fa7b6ebe57cb3c00d2ade1eb0b821e642e8f028f427ccf3db2ede07a8966a837 |
| backend/app/derivative/pricing_path.py | 713ff445af7d0e95d4d0a47b3089414f43f1ce0b41bbdf7ab07c65e72824dbe5 |
| backend/app/derivative/pricing_priority_path.py | 93620ca80dde24cfdacf37ba250efab7d971b78e58f3ebb4ac90a09101bb577a |
| backend/app/derivative/pricing_continuous_barrier.py | 196013db0511bd75e2a536f7590dffc7831cbf897a5424a8d63b0ee044843674 |
| backend/app/derivative/pricing_term_defined.py | 94ef04673b3a14a85cfeecdc363237231ba12f0f9f434bb89eafbacbc51246a7 |
| backend/app/derivative/pricing_multi.py | 88c1add30dc707f190aec375c7f89b197b57738ca5b70265d2130eed1169e9c1 |
| backend/tests/test_derivative_pricing_analytic.py | 19cc41f9858822e801ba162e6e8e997389912a9250b85216e822e392cf70ca9c |
| backend/tests/test_derivative_pricing_linear.py | c08e11aea6496bc6b17baecd857c13cf1513970db27bfb813e5a08b94491b39d |
| backend/tests/test_derivative_pricing_tree.py | 1139c6e5600d5736012e2683980281a222fcab0efa467d73dba22968140d67ff |
| backend/tests/test_derivative_pricing_combinations.py | 246425cc41ba725aa840119657d7ed248e512fb94a01b630fc7961d78cd769e7 |
| backend/tests/test_derivative_named_strategies.py | afff39b9c1f16f40eb79d5e5fbe21eee9ece92e31080eca7e8523aebaf62a94d |
| backend/tests/test_derivative_pricing_path.py | 8399356a53b093422923e2c9389e2f37c94cfa27772541a413f37317c71e0f9a |
| backend/tests/test_derivative_priority_path_tools.py | fe6daf1f66719d05b481ed3d9c682de02a2d20081718032e2fa5572ae16b9515 |
| backend/tests/test_derivative_continuous_barrier.py | b4c43abe65cf9d02c9b7cbe7f07dd416fa9596fdd47de1184521424c0cf219ca |
| backend/tests/test_derivative_term_defined_payoffs.py | 4b26513bee7b2783cad084d6e231386c605965f35c153f336291d89f662e76da |
| backend/tests/test_derivative_pricing_multi.py | 52a5a5549fa0efd609ff9e14e4a7b7dbbd42585bdf88e50ed853d1d800e55536 |

## 静态门槛模块与测试

以下文件从同一来源提交逐项复制，未改动内容。

| 新根目录路径 | 来源 SHA-256 |
| --- | --- |
| backend/app/derivative/gates.py | b97e4087e038cddd5fc2c321d915a98e7c9e2c89e3ae03f5446bfe3945623e2a |
| backend/app/derivative/route_conditions.py | e5e895a7c475b36986ab507ec9298d4e409cd84f7e0b9fbe79f7553be0bfb5a4 |
| backend/app/derivative/term_checks.py | b92238cc3be7a3cb81909717db25f88acba9cbc6bb0bb03cf3d19e3d1b4b2961 |
| backend/tests/test_derivative_gates.py | a652c9c97cac7c35966cdae310f119e0b521b2ac693db9fa3b831da8226904cd |
| backend/tests/test_derivative_route_conditions.py | 5c63741d09cb585914490f46eb2566c03b47b1d72bb750949bed6688ecc23483 |
| backend/tests/test_derivative_term_checks.py | 7ec3287721e3bdbec6043650f04974a036a10ddfddece8b22864c3b8b9c2c3d6 |
