"""测试全局配置：禁用真实 LLM 调用（走确定性桩），并隔离 Redis 到独立 db。

- DEEPSEEK_API_KEY 置空 → 走确定性桩，测试快且可复现。
- REDIS_URL 强制指向 db=15 → 与运行时 worker（db=0）隔离，避免抢同一 Redis Stream。
- MONGO_DB 强制指向 derivreport_test → 测试数据不污染本地开发库（列表页不再出现测试任务）。
  必须在任何测试模块 import deriv_report.store.* 之前设置。
"""

import os

os.environ["DEEPSEEK_API_KEY"] = ""

_TEST_DB = "15"


def _force_test_db(url: str) -> str:
    base, _, db = url.rpartition("/")
    if not base:
        return url
    return f"{base}/{_TEST_DB}" if db != _TEST_DB else url


os.environ["REDIS_URL"] = _force_test_db(
    os.environ.get("REDIS_URL", "redis://localhost:6379/15")
)
os.environ["MONGO_DB"] = "derivreport_test"
