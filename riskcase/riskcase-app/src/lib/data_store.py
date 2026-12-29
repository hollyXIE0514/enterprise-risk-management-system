"""案例库数据装载。

load_all() 是引擎读数的唯一入口：逐文件 json.load data/ 下五个表，
缺文件给空列表不报错；唯一例外 companies——装载后为空即 fail-loud 抛
RuntimeError（空库静默产出"匹配 0 家"报告比报错危害大，终审 2026-12-03
裁定）。相对 data_dir 一律锚定项目根（PROJECT_ROOT = riskcase-app/，与
llm.py .env 解析同口径）解析，不随进程 CWD 漂移；显式绝对路径（测试
tmp_path 等）原样生效。数据文件不进 Git（.gitignore **/data/**；演示
入口 demo_form.yaml 显式放行、进版本库），
其正确性由 src/tests/test_data_consistency.py 保证。

单位纪律：金额一律亿元（*_100m 字段）；C1/C2 覆盖率永远现算
（C1 = notional_end_100m / cost_total_100m，C2 = notional_purchased_100m /
cost_total_100m），不落库。每条数值记录必须带 source_ids（文件名#页码）
与 source_quote（原文逐字摘抄），见 test_data_consistency.py。
"""
import json
from pathlib import Path

TABLES = ("companies", "financials", "deriv_notes", "announcements",
          "match_results", "market_reference", "products", "market_history",
          "c_governance")

# 项目根 = riskcase-app/（本文件 src/lib/ 上溯两级）。相对路径锚此解析：
# 从仓库根或任意 CWD 启动不再静默读到空库（终审 2026-12-03 修 1）
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_all(data_dir: str = "data") -> dict:
    """逐文件装载案例库；缺文件给空列表，不报错（companies 空除外，见模块头）。

    两种文件形态（Task 9 修复轮，控制器裁定 1）：行表（companies 等）带同名
    包裹键，取键下列表；单例表（market_reference）是平面对象，整体入 store。
    """
    base = Path(data_dir)
    if not base.is_absolute():
        base = PROJECT_ROOT / base
    store: dict = {}
    for table in TABLES:
        path = base / f"{table}.json"
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and table in payload:
                store[table] = payload[table]
            else:
                store[table] = payload
        else:
            store[table] = []
    if not store["companies"]:
        raise RuntimeError(
            "案例库为空：请确认在 riskcase-app/ 下运行，且 data/companies.json 存在")
    return store
